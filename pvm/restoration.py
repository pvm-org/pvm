"""Protected working writes, with one fixed restoration receipt and explicit retry/stop."""
import os
import re
import shutil
import uuid

from . import core, coverage

# Historical measurement drivers use this name; ownership and all product callers are in core.
verify_payloads = core.verify_payloads


def receipt_path(root):
    return root / ".git/pvm/restore.json"


def read_operation(root):
    path = receipt_path(root)
    if not path.exists():
        return None
    return validate_operation(core.read_json(path))


def validate_operation(value):
    try:
        fields = {"format", "operation", "state", "source", "paths", "base", "index_before", "protection", "recoveries"}
        if isinstance(value, dict) and value.get("format") in (2, 3):
            from . import branches
            fields |= {"branch", "switch_to"}
            branches.display(value["branch"])
            if value["switch_to"]:
                branches.display(value["switch_to"])
                if value["paths"] is not None or value["branch"] == value["switch_to"]:
                    raise ValueError("invalid switch scope")
            if value["format"] == 3:
                fields.add("coverage")
                coverage.validate(value["coverage"])
        if (not isinstance(value, dict) or set(value) != fields
                or type(value["format"]) is not int or value["format"] not in (1, 2, 3) or value["state"] not in ("active", "applied", "completed", "stopped")
                or not re.fullmatch(r"[0-9a-f]{32}", value["operation"])):
            raise ValueError("unrecognized receipt")
        if value["state"] == "applied" and not value.get("switch_to"):
            raise ValueError("only a switch has a context handoff")
        for name in ("source", "protection"):
            core.oid(value[name])
        if value["base"] is not None:
            core.oid(value["base"])
        if value["index_before"] is not None and not re.fullmatch(r"[0-9a-f]{64}", value["index_before"]):
            raise ValueError("invalid index identity")
        if core.normalize_paths(value["paths"]) != value["paths"] or not isinstance(value["recoveries"], list):
            raise ValueError("invalid scope or recovery list")
        for identity in value["recoveries"]:
            core.oid(identity)
    except (ValueError, TypeError, KeyError) as exc:
        raise core.Error("Restoration information is unreadable; no automatic working changes or cleanup.") from exc
    return value


def new_operation(root, identity, paths, base, switch_to=None):
    from . import branches
    operation = {"format": 1, "operation": uuid.uuid4().hex, "state": "active", "source": identity,
                 "paths": paths, "base": base, "index_before": core.index_digest(root),
                 "protection": base, "recoveries": []}
    if branches.enabled(root):
        operation.update(format=2, branch=branches.current(root), switch_to=switch_to)
    elif switch_to:
        raise core.Error("Switching requires a branch-enabled project.")
    if coverage.enabled(root):
        operation.update(format=3, coverage=coverage.current(root))
    return operation


def command_name(operation):
    return "switch" if operation.get("switch_to") else "restore"


def pending_message(operation):
    if operation["state"] == "applied":
        return "Switch handoff is pending. Use switch --continue; working files will not be reapplied."
    command = command_name(operation)
    return "Working operation is pending. Use %s --continue, or %s --stop to leave current files in place (not rollback)." % (command, command)


def check_branch(root, operation):
    from . import branches
    coverage.check_fixed(root, operation)
    if branches.current(root) != operation.get("branch", core.MAIN):
        raise core.Error("Working operation belongs to a different branch; no automatic reconciliation.")
    if operation.get("switch_to") and core.reference(root, operation["switch_to"]) != operation["source"]:
        raise core.Error("Destination branch moved; the fixed switch will not silently retarget.")


def guard_bytes(operation):
    return ("PVM restoration " + operation["operation"] + "\n").encode()


def acquire_guard(root, operation):
    path = root / ".git/index.lock"
    expected = guard_bytes(operation)
    if os.path.lexists(path):
        if path.is_symlink() or core.file_bytes(path)[0] != expected:
            raise core.Error("Git's index lock belongs to another operation; restoration remains pending.")
        return
    # Publish a complete token exclusively, never a partially written index.lock.
    temporary = root / ".git/pvm" / ("restore-guard-" + operation["operation"])
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(expected)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(temporary, path)
    temporary.unlink()


def stage_path(root, operation):
    return root / ".git/pvm" / ("restore-stage-" + operation["operation"])


def clean_stage(root, operation):
    path = stage_path(root, operation)
    if os.path.lexists(path):
        if path.is_symlink() or not path.is_dir():
            raise core.Error("Restoration staging was changed outside PVM; no automatic cleanup.")
        shutil.rmtree(path)


def cleanup(root, operation):
    # Only a terminal receipt authorizes releasing our own Git writer guard.
    if operation["state"] in ("active", "applied"):
        raise core.Error("Cannot clean up an unfinished restoration.")
    clean_stage(root, operation)
    temporary = root / ".git/pvm" / ("restore-guard-" + operation["operation"])
    if os.path.lexists(temporary):
        if temporary.is_symlink() or not temporary.is_file():
            raise core.Error("Restoration guard staging changed outside PVM; no automatic cleanup.")
        temporary.unlink()
    path = root / ".git/index.lock"
    if os.path.lexists(path):
        if path.is_symlink() or core.file_bytes(path)[0] != guard_bytes(operation):
            raise core.Error("Restoration ended, but a different Git index lock exists; it was left intact.")
        path.unlink()


def before_record(root):
    from . import merging
    merging.require_idle(root)
    operation = read_operation(root)
    if operation:
        if operation["state"] in ("active", "applied"):
            raise core.Error(pending_message(operation))
        cleanup(root, operation)


def capture_recovery(root, current, operation, continuation=False, purpose=None):
    coverage.check_fixed(root, operation)
    captured = core.scan(root, store=True)
    if captured != current or core.scan(root) != current:
        raise core.Error("Working contents changed during protection; no working writes started. Pause editing and retry.")
    tree = core.make_tree(root, captured)
    purpose = purpose or ("before-continue" if continuation else "before-switch" if operation.get("switch_to") else "before-restore")
    message = "Working contents %s %s\nOperation %s\n" % (purpose, operation["source"], operation["operation"])
    metadata = coverage.metadata(root, "recovery", tree)
    metadata.update(source=operation["source"], base=operation["base"], paths=operation["paths"],
                    operation=operation["operation"], purpose=purpose)
    identity = core.text(core.git(root, "commit-tree", tree, data=coverage.message(message.rstrip("\n"), metadata)))
    coverage.check_fixed(root, operation)
    if "branch" in operation:
        metadata["branch"] = operation["branch"]
    if operation.get("switch_to"):
        metadata["switch_to"] = operation["switch_to"]
    existing = core.reference(root, core.RECOVERIES + identity)
    if not existing:
        seal = core.make_seal(root, identity, metadata)
        from . import branches, release
        if release.enabled(root):
            commands = ["create %s %s" % (core.RECOVERIES + identity, seal)]
            commands += release.birth_commands(root, "recovery", core.RECOVERIES + identity, seal, identity, "Recovery capture", {identity})
            branches.transaction(root, commands)
        else:
            core.git(root, "update-ref", core.RECOVERIES + identity, seal, core.ZERO)
    entries, _, stored_metadata = core.capture(root, identity)
    if entries != captured or stored_metadata != metadata:
        raise core.Error("Recovery interpretation did not match the captured state; no working writes started.")
    core.verify_payloads(root, entries)
    return identity


def expect(root, path, entry):
    target = root / path
    for parent in target.parents:
        if parent == root:
            break
        if parent.is_symlink() or not parent.is_dir():
            raise core.Error("A working parent changed or became a link; restoration remains pending: %r" % path)
    if entry is None:
        matches = not os.path.lexists(target)
    elif entry[0] == "040000":
        matches = not target.is_symlink() and target.is_dir()
    else:
        data, mode = core.file_bytes(target)
        matches = (mode, core.blob_id(data)) == entry
    if not matches:
        raise core.Error("Working contents changed before a write; restoration remains pending: %r" % path)


def apply_contents(root, current, desired, operation):
    """Stage all required bytes first; replace files atomically; never recursively delete work."""
    coverage.check_fixed(root, operation)
    coverage.check_obstructions(root, current, desired)
    clean_stage(root, operation)
    staging = stage_path(root, operation)
    staging.mkdir()
    changed = core.changes(current, desired)
    prepared = {}
    for number, (path, _) in enumerate(changed):
        entry = desired.get(path)
        if entry and entry[0] != "040000":
            temporary = staging / str(number)
            with temporary.open("xb") as stream:
                stream.write(core.read_blob(root, entry[1]))
                stream.flush()
                os.fchmod(stream.fileno(), 0o755 if entry[0] == "100755" else 0o644)
                os.fsync(stream.fileno())
            prepared[path] = temporary
    if core.scan(root) != current:
        raise core.Error("Working contents changed during preparation; no working writes started in this attempt.")
    coverage.check_fixed(root, operation)
    state = dict(current)
    for path in sorted(current, key=lambda p: (p.count("/"), p), reverse=True):
        before, after = current[path], desired.get(path)
        if after is None or (before[0] == "040000") != (after[0] == "040000"):
            expect(root, path, before)
            if before[0] == "040000":
                (root / path).rmdir()  # Refuse an unexpected child; never rmtree a working directory.
            else:
                (root / path).unlink()
            state.pop(path)
    for path in sorted(desired, key=lambda p: (p.count("/"), p)):
        entry = desired[path]
        if state.get(path) == entry:
            continue
        expect(root, path, state.get(path))
        if entry[0] == "040000":
            (root / path).mkdir()
        else:
            os.replace(prepared[path], root / path)
        state[path] = entry
    if core.scan(root) != desired:
        raise core.Error("Restoration result is not verified; operation remains pending with protection retained.")


def finish(root, operation, current, desired):
    acquire_guard(root, operation)
    check_branch(root, operation)
    base, _ = core.baseline(root, index_lock=guard_bytes(operation))
    if base != operation["base"] or core.index_digest(root) != operation["index_before"]:
        raise core.Error("Development or Git staging changed after restoration preparation; no working writes started in this attempt.")
    # All original/additional protection must remain readable before renewed displacement.
    for identity in {operation["protection"], *operation["recoveries"]}:
        core.verify_payloads(root, core.snapshot(root, identity)[0])
    if current != desired:
        apply_contents(root, current, desired, operation)
    elif core.scan(root) != current:
        raise core.Error("Working contents changed during verification; restoration remains pending.")
    guard = root / ".git/index.lock"
    if guard.is_symlink() or core.file_bytes(guard)[0] != guard_bytes(operation):
        raise core.Error("The restoration guard changed outside PVM; completion is not established.")
    base, _ = core.baseline(root, index_lock=guard_bytes(operation))
    if base != operation["base"] or core.index_digest(root) != operation["index_before"]:
        raise core.Error("Git context changed during restoration; completion is not established.")
    check_branch(root, operation)
    if operation.get("switch_to"):
        from . import branches
        operation["state"] = "applied"
        core.write_json(receipt_path(root), operation)
        return branches.handoff(root, operation)
    operation["state"] = "completed"
    core.write_json(receipt_path(root), operation)
    cleanup(root, operation)
    return operation


def restore(root, identity, paths=None, preview=False):
    from . import merging
    merging.require_idle(root)
    identity = core.oid(identity)
    paths = core.normalize_paths(paths)

    def prepare():
        previous = read_operation(root)
        if previous and previous["state"] in ("active", "applied"):
            raise core.Error(pending_message(previous))
        if (root / ".git/pvm/record.json").exists():
            raise core.Error("An interrupted recording is pending; reconcile it with record before restoring.")
        base, baseline = core.baseline(root)
        current = core.scan(root)
        source, _ = core.snapshot(root, identity)
        desired = coverage.desired(root, current, source, paths, baseline, coverage.recorded(root, identity))
        core.verify_payloads(root, core.view(source, paths))
        needs_recovery = base is None or core.view(current, paths) != core.view(coverage.project(baseline, coverage.current(root)), paths)
        if not needs_recovery:
            core.verify_payloads(root, core.view(baseline, paths))
        return base, current, desired, needs_recovery

    if preview:
        base, current, desired, needs_recovery = prepare()
        return {"changes": core.changes(current, desired), "new_recovery": needs_recovery, "protection": base}
    with core.locked(root):
        previous = read_operation(root)
        if previous and previous["state"] not in ("active", "applied"):
            cleanup(root, previous)
        base, current, desired, needs_recovery = prepare()
        if current == desired:
            return None
        operation = new_operation(root, identity, paths, base)
        if needs_recovery:
            recovery = capture_recovery(root, current, operation)
            operation["protection"] = recovery
            operation["recoveries"].append(recovery)
        core.write_json(receipt_path(root), operation)
        return finish(root, operation, current, desired)


def continue_restore(root, switching=False):
    from . import merging
    merging.require_idle(root)
    with core.locked(root):
        operation = read_operation(root)
        if not operation:
            raise core.Error("No restoration to continue.")
        if bool(operation.get("switch_to")) != switching:
            raise core.Error("Use %s --continue for the saved operation." % command_name(operation))
        if operation["state"] == "applied":
            from . import branches
            return branches.handoff(root, operation), False
        if operation["state"] != "active":
            cleanup(root, operation)
            return operation, True
        acquire_guard(root, operation)
        check_branch(root, operation)
        base, baseline = core.baseline(root, index_lock=guard_bytes(operation))
        if base != operation["base"] or core.index_digest(root) != operation["index_before"]:
            raise core.Error("Development or Git staging changed. Inspect current work; use restore --stop to leave it in place.")
        current = core.scan(root)
        source, _ = core.snapshot(root, operation["source"])
        original, _ = core.snapshot(root, operation["protection"])
        desired = coverage.desired(root, current, source, operation["paths"], {**baseline, **original},
                                   coverage.recorded(root, operation["source"]))
        core.verify_payloads(root, core.view(source, operation["paths"]))
        if current != desired and core.view(current, operation["paths"]) != core.view(coverage.project(original, coverage.current(root)), operation["paths"]):
            # A continuation is deliberate. Protect its actual input, including later edits,
            # without relabeling a partly applied result as the original before-state.
            recovery = capture_recovery(root, current, operation, continuation=True)
            if recovery not in operation["recoveries"]:
                operation["recoveries"].append(recovery)
            core.write_json(receipt_path(root), operation)
        return finish(root, operation, current, desired), False


def stop_restore(root, switching=False):
    from . import merging
    merging.require_idle(root)
    with core.locked(root):
        operation = read_operation(root)
        if not operation:
            raise core.Error("No restoration to stop.")
        if bool(operation.get("switch_to")) != switching:
            raise core.Error("Use %s --stop for the saved operation." % command_name(operation))
        if operation["state"] == "applied":
            raise core.Error("Switch contents were applied; use switch --continue to finish only the index/context handoff. Working files will not be reapplied.")
        if operation["state"] == "active":
            operation["state"] = "stopped"
            core.write_json(receipt_path(root), operation)
        cleanup(root, operation)
        return operation
