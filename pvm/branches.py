"""Named development contexts and protected entry into existing branches."""
from contextlib import nullcontext
import unicodedata
import uuid

from . import core, coverage, restoration

PREFIX = "refs/heads/pvm/"
ACTIVE = "refs/pvm/active"
REMOVED = "refs/pvm/removed-branches/"


def spelling(name):
    if not isinstance(name, str) or any(not c.isprintable() for c in name):
        raise core.Error("Names must use printable characters.")
    value = unicodedata.normalize("NFC", name).strip(" ")
    value = " ".join(part for part in value.split(" ") if part)
    if not value or len(value.encode("utf-8")) > 100:
        raise core.Error("Use a nonempty name of at most 100 UTF-8 bytes.")
    return value


def key(name):
    return unicodedata.normalize("NFC", spelling(name).casefold())


def ref_for(name):
    return core.MAIN if key(name) == "main" else PREFIX + spelling(name).encode("utf-8").hex()


def display(ref):
    if ref == core.MAIN:
        return "main"
    try:
        name = bytes.fromhex(ref[len(PREFIX):]).decode("utf-8") if ref.startswith(PREFIX) else ""
        if ref_for(name) != ref:
            raise ValueError("noncanonical branch reference")
        return name
    except (ValueError, UnicodeError, AttributeError) as exc:
        raise core.Error("Unrecognized branch reference; outside Git context was left intact.") from exc


def symbolic(root, ref):
    return core.text(core.git(root, "symbolic-ref", "-q", ref, check=False)) or None


def enabled(root):
    return coverage.enabled(root) or core.read_json(root / ".git/pvm/project.json") in (core.BRANCH_FORMAT, core.NAMED_FORMAT)


def current(root):
    actual = symbolic(root, "HEAD")
    selected = symbolic(root, ACTIVE)
    if not selected:
        # The single initial context, including an interrupted promotion before creation.
        if core.reference(root, ACTIVE) or core.git(root, "for-each-ref", "--format=%(refname)", PREFIX).stdout:
            raise core.Error("Current branch context is missing; no context inferred.")
        selected = core.MAIN
    elif not enabled(root):
        raise core.Error("Branch references disagree with the project format.")
    display(selected)
    if actual != selected:
        raise core.Error("Git's selected branch changed outside PVM; no automatic context adoption.")
    return selected


def listing(root):
    from . import names
    names.inventory(root)  # Refuse ambiguous shared names, including outside Git changes.
    selected = current(root)
    refs = core.text(core.git(root, "for-each-ref", "--format=%(refname)", "refs/heads/")).splitlines()
    if core.MAIN not in refs and core.reference(root, core.CURRENT) is None:
        refs.append(core.MAIN)
    if selected not in refs:
        raise core.Error("The selected branch has lost its reference; no position inferred.")
    seen, result = set(), []
    for ref in refs:
        name = display(ref)
        if key(name) in seen or symbolic(root, ref):
            raise core.Error("Ambiguous or symbolic branch references; no automatic interpretation.")
        seen.add(key(name))
        identity = core.reference(root, ref)
        if identity:
            if not core.reference(root, core.VERSIONS + identity):
                raise core.Error("Branch does not identify retained development: " + name)
            core.snapshot(root, identity)
        elif ref != core.MAIN:
            raise core.Error("A branch has lost its recorded position: " + name)
        result.append((name, ref, identity, ref == selected))
    return sorted(result, key=lambda item: key(item[0]))


def resolve(root, name):
    for label, ref, identity, _ in listing(root):
        if key(label) == key(name):
            return ref, identity
    raise core.Error("No such branch. Use branch to list existing branches.")


def ready(root):
    restoration.before_record(root)
    if (root / ".git/pvm/record.json").exists():
        raise core.Error("Recording is pending; finish that recording before changing branches.")


def transaction(root, lines):
    return core.git(root, "update-ref", "--no-deref", "--stdin",
                    data=("start\n" + "\n".join(lines) + "\nprepare\ncommit\n").encode())


def lineage(root, identity):
    """Validate retained development, including intermediate states, before a promise changes."""
    from . import objects
    checks = []
    identities = core.text(core.git(root, "rev-list", core.oid(identity))).splitlines()
    with objects.Reader(root) as reader:
        for version in identities:
            ref = core.VERSIONS + core.oid(version)
            seal = core.reference(root, ref)  # Fresh assignment, never part of the immutable cache.
            if not seal:
                if core.reference(root, core.RECOVERIES + version):
                    raise core.Error("A branch must start from recorded development, not a recovery version. Restore recovery contents deliberately and record them first.")
                raise core.Error("No retained PVM capture description for this version; unknown scope is not empty scope.")
            tree, _, metadata = core.sealed_capture(root, version, seal, reader=reader)
            entries = core.capture_entries(root, tree, metadata, reader=reader)
            reader.verify_payloads(entries)
            checks.append((ref, seal))
    return checks


def vacant(root, name, except_ref=None):
    from . import names
    named, branch_refs = names.inventory(root)
    # main remains reserved for branch use by preceding implementations.
    for label, ref, _ in named + branch_refs:
        if ref != except_ref and key(label) == key(name) and not (ref == core.MAIN and not core.reference(root, ref)):
            raise core.Error("That name is already in use by a branch or recorded version; nothing replaced.")


def create(root, name, stay=False, identity=None, source=None, leave_work=False, preview=False):
    from . import names
    name = spelling(name)
    if identity is not None and source is not None:
        raise core.Error("Choose exactly one --id or --from source.")
    explicit = identity is not None or source is not None
    if leave_work and (stay or not explicit):
        raise core.Error("--leave-work needs an explicit different source and cannot accompany --stay.")
    with nullcontext() if preview else core.locked(root):
        coverage.idle(root)
        base, baseline = core.baseline(root)
        old_branch = current(root)
        listing(root)
        vacant(root, name)
        checks = []
        if source is not None:
            identity, checks = names.find(root, source)
        identity = core.oid(identity) if identity is not None else base
        if not base or not identity:
            raise core.Error("Record a starting version before creating an alternative branch; nothing recorded automatically.")
        checks += lineage(root, identity)
        entering = not stay and identity != base
        if leave_work and not entering:
            raise core.Error("This source is the current recorded position; creation keeps working contents. Omit --leave-work.")
        contents, desired, dirty = {}, {}, False
        if entering:
            contents = core.scan(root)
            target = core.snapshot(root, identity)[0]
            desired = coverage.desired(root, contents, target, None, baseline, coverage.recorded(root, identity))
            dirty = contents != coverage.project(baseline, coverage.current(root))
        result = {"name": name, "identity": identity, "stay": stay, "entry": entering,
                  "dirty": dirty, "blocked": dirty and not leave_work, "preview": preview,
                  "changes": core.changes(contents, desired), "operation": None}
        if preview:
            return result
        if result["blocked"]:
            raise core.Error("Unrecorded work: record first, create with --stay, or use --leave-work to protect it before entry. No branch created.")
        ready(root)
        new_branch = ref_for(name)
        core.git(root, "update-ref", "--no-deref", "--stdin",
                 data=("start\nsymref-verify HEAD " + old_branch + "\nabort\n").encode())
        if not enabled(root):
            core.write_json(root / ".git/pvm/project.json", core.BRANCH_FORMAT)
        operation = None
        if entering:
            operation = restoration.new_operation(root, identity, None, base, switch_to=new_branch)
            if dirty:
                recovery = restoration.capture_recovery(root, contents, operation)
                operation["protection"] = recovery
                operation["recoveries"].append(recovery)
        selected = old_branch if stay or entering else new_branch
        commands = ["create %s %s" % (new_branch, identity), "verify %s %s" % (core.CURRENT, base)]
        checks = list(dict.fromkeys(checks))
        checking_current = any(ref == old_branch for ref, _ in checks)
        commands += ["verify %s %s" % pair for pair in checks if selected == old_branch or pair[0] != old_branch]
        if selected == old_branch:
            if not checking_current:
                commands.append("symref-verify HEAD " + old_branch)
        else:
            # Git rejects HEAD plus a separate verification of its referent.
            # The oid precondition verifies that source position while moving HEAD.
            commands.append("symref-update HEAD %s oid %s" % (new_branch, base))
        commands += (["symref-update %s %s ref %s" % (ACTIVE, selected, old_branch)] if symbolic(root, ACTIVE)
                     else ["symref-create %s %s" % (ACTIVE, selected)])
        transaction(root, commands)
        if current(root) != selected or core.reference(root, new_branch) != identity:
            raise core.Error("Branch creation completion is not verified; inspect branch before retrying.")
        if entering:
            # Creation is published first. A failure before this receipt leaves an
            # inactive branch and unchanged working files; switch can enter it later.
            core.write_json(restoration.receipt_path(root), operation)
            result["operation"] = restoration.finish(root, operation, contents, desired)
        return result


def rename_pending(root):
    path = root / ".git/pvm/branch-rename.json"
    if not path.exists():
        return None
    return validate_rename(core.read_json(path))


def validate_rename(value):
    """Pure fixed rename intent; does not authorize publication or cleanup."""
    try:
        if (not isinstance(value, dict) or set(value) != {"format", "operation", "state", "old", "new", "tip", "index_before"}
                or type(value["format"]) is not int or value["format"] != 1 or value["state"] not in ("active", "completed")
                or len(value["operation"]) != 32 or uuid.UUID(hex=value["operation"]).hex != value["operation"]):
            raise ValueError("invalid receipt")
        display(value["old"])
        display(value["new"])
        core.oid(value["tip"])
        digest = value["index_before"]
        if digest is not None and (not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
            raise ValueError("invalid index identity")
        if value["old"] == value["new"]:
            raise ValueError("same assignment")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise core.Error("Branch rename information is unreadable; no automatic cleanup or context changes.") from exc
    return value


def finish_rename(root, operation):
    """Protect continuity across Git's HEAD/old-referent transaction restriction."""
    path = root / ".git/pvm/branch-rename.json"
    if operation["state"] == "active":
        restoration.acquire_guard(root, operation)
        base, _ = core.baseline(root, index_lock=restoration.guard_bytes(operation))
        old, new, tip = operation["old"], operation["new"], operation["tip"]
        if base != tip or core.index_digest(root) != operation["index_before"] or current(root) not in (old, new):
            raise core.Error("Rename context changed; fixed rename remains pending.")
        lineage(root, tip)
        if current(root) == old:
            vacant(root, display(new), except_ref=old)
            if core.reference(root, new):
                raise core.Error("Rename destination already exists; original branch remains.")
            commands = ["create %s %s" % (new, tip), "verify %s %s" % (core.CURRENT, tip),
                        "symref-update HEAD %s oid %s" % (new, tip)]
            commands += (["symref-update %s %s ref %s" % (ACTIVE, new, old)] if symbolic(root, ACTIVE)
                         else ["symref-create %s %s" % (ACTIVE, new)])
            transaction(root, commands)
        if core.reference(root, new) != tip or current(root) != new:
            raise core.Error("Renamed context is not verified; original reference has not been removed.")
        if core.reference(root, old):
            transaction(root, ["delete %s %s" % (old, tip), "symref-verify HEAD " + new])
        operation["state"] = "completed"
        core.write_json(path, operation)
    restoration.cleanup(root, operation)
    path.unlink()


def mutate(root, action, name, to=None, preview=False):
    with nullcontext() if preview else core.locked(root):
        pending = rename_pending(root)
        if pending:
            if action != "rename" or spelling(name) != display(pending["old"]) or spelling(to) != display(pending["new"]) or preview:
                raise core.Error("A fixed branch rename is pending. Repeat branch --rename OLD --to NEW with its original spellings; inspect branch for details.")
            finish_rename(root, pending)
            return {"action": "rename", "name": display(pending["old"]), "to": display(pending["new"]),
                    "identity": pending["tip"], "preview": False, "retained": False}
        coverage.idle(root)
        base, _ = core.baseline(root)
        selected = current(root)
        rows = listing(root)
        ref, identity = resolve(root, name)
        label = display(ref)
        if not identity:
            raise core.Error("Record the initial version before renaming the initial branch; no version created automatically.")
        checks = lineage(root, identity)
        result = {"action": action, "name": label, "identity": identity, "preview": preview, "retained": False}
        if action == "rename":
            to = spelling(to)
            vacant(root, to, except_ref=ref)
            result["to"] = to
            if ref_for(to) == ref:
                result["action"] = "unchanged"
                result["to"] = label
                return result
            new = ref_for(to)
            commands = ["create %s %s" % (new, identity), "delete %s %s" % (ref, identity)]
        elif action == "remove":
            if ref == selected:
                raise core.Error("Cannot remove the current branch. Switch explicitly to another branch first; working contents are unchanged.")
            commands = ["delete %s %s" % (ref, identity)]
            others = [(other, tip) for _, other, tip, _ in rows if other != ref and tip]
            integrated = next(((other, tip) for other, tip in others
                               if core.git(root, "merge-base", "--is-ancestor", identity, tip, check=False).returncode == 0), None)
            if integrated:
                checks.append(integrated)
                result["included_by"] = display(integrated[0])
            else:
                marker = REMOVED + label.encode("utf-8").hex() + "/" + identity
                seal = core.reference(root, core.VERSIONS + identity)
                existing = core.reference(root, marker)
                if existing and existing != seal:
                    raise core.Error("Existing branch-removal context disagrees with retained development; branch left intact.")
                commands.append(("verify" if existing else "create") + " %s %s" % (marker, seal))
                result["retained"] = True
        else:
            raise core.Error("Unknown branch action.")
        if not preview:
            ready(root)
            if action == "remove" and result["retained"]:
                from . import release
                scope = {r[len(core.VERSIONS):] for r, _ in checks if r.startswith(core.VERSIONS)}
                commands += release.birth_commands(root, "removed", marker, seal, identity, label, scope)
            if not enabled(root):
                core.write_json(root / ".git/pvm/project.json", core.BRANCH_FORMAT)
            if action == "rename" and selected == ref:
                operation = {"format": 1, "operation": uuid.uuid4().hex, "state": "active", "old": ref,
                             "new": ref_for(to), "tip": identity, "index_before": core.index_digest(root)}
                core.write_json(root / ".git/pvm/branch-rename.json", operation)
                finish_rename(root, operation)
            else:
                # Verifying HEAD and its referent together is rejected by Git.
                if not any(checked_ref == selected for checked_ref, _ in checks):
                    commands.append("symref-verify HEAD " + selected)
                commands += ["verify %s %s" % pair for pair in dict.fromkeys(checks)]
                transaction(root, commands)
        return result


def removed(root):
    """Historical removal context; names here are never active aliases."""
    from . import names
    rows = core.text(core.git(root, "for-each-ref", "--format=%(refname) %(objectname) %(symref)", REMOVED)).splitlines()
    result = []
    for row in rows:
        parts = row.split()
        if len(parts) != 2:
            raise core.Error("Unreadable branch-removal reference; no history inferred.")
        ref, seal = parts
        encoded, identity = ref[len(REMOVED):].split("/")
        label = bytes.fromhex(encoded).decode("utf-8")
        if spelling(label).encode("utf-8").hex() != encoded or names.target(root, seal) != core.oid(identity):
            raise core.Error("Branch-removal context disagrees with its fixed version.")
        if names.retained(root, identity)[1] != seal:
            raise core.Error("Branch-removal context has lost its retained capture description.")
        result.append((label, identity))
    return result


def switch(root, name, leave_work=False, preview=False):
    def prepare():
        from . import merging
        merging.require_idle(root)
        operation = restoration.read_operation(root)
        if operation and operation["state"] in ("active", "applied"):
            raise core.Error(restoration.pending_message(operation))
        if (root / ".git/pvm/record.json").exists():
            raise core.Error("Recording is pending; finish it before switching.")
        base, baseline = core.baseline(root)
        branch = current(root)
        target, identity = resolve(root, name)
        contents = core.scan(root)
        if branch == target:
            return branch, target, base, identity, contents, contents, False
        if not identity or not base:
            raise core.Error("Switching requires recorded branch positions.")
        source, _ = core.snapshot(root, identity)
        desired = coverage.desired(root, contents, source, None, baseline, coverage.recorded(root, identity))
        core.verify_payloads(root, source)
        core.verify_payloads(root, baseline)
        return branch, target, base, identity, contents, desired, contents != coverage.project(baseline, coverage.current(root))

    def result(values):
        branch, target, base, identity, contents, desired, dirty = values
        return {"branch": branch, "switch_to": target, "source": identity, "changes": core.changes(contents, desired),
                "dirty": dirty, "blocked": dirty and not leave_work, "noop": branch == target}

    if preview:
        return result(prepare())
    with core.locked(root):
        ready(root)
        values = prepare()
        branch, target, base, identity, contents, desired, dirty = values
        if branch == target:
            return None
        if dirty and not leave_work:
            raise core.Error("Unrecorded work: stay here, record it then retry, or use switch NAME --leave-work to retain it for recovery. Nothing changed; no switch is pending.")
        operation = restoration.new_operation(root, identity, None, base, switch_to=target)
        if dirty:
            recovery = restoration.capture_recovery(root, contents, operation)
            operation["protection"] = recovery
            operation["recoveries"].append(recovery)
        core.write_json(restoration.receipt_path(root), operation)
        return restoration.finish(root, operation, contents, desired)


def handoff(root, operation):
    """Finish only index/context after verified contents; never replay working writes."""
    coverage.check_fixed(root, operation)
    restoration.acquire_guard(root, operation)
    core.check_context(root, index_lock=restoration.guard_bytes(operation))
    old, new = operation["branch"], operation["switch_to"]
    if core.reference(root, old) != operation["base"] or core.reference(root, new) != operation["source"]:
        raise core.Error("A switch branch moved outside PVM; context handoff is paused.")
    selected = current(root)
    position = core.reference(root, core.CURRENT)
    if (selected, position) not in ((old, operation["base"]), (new, operation["source"])):
        raise core.Error("Switch context is inconsistent; no automatic reconciliation.")
    entries, _ = core.snapshot(root, operation["source"])
    core.verify_payloads(root, entries)
    for identity in {operation["protection"], *operation["recoveries"]}:
        core.verify_payloads(root, core.snapshot(root, identity)[0])
    expected = core.files_only(entries)
    core.reconcile_index(root, core.commit_info(root, operation["source"])[0], operation["index_before"], operation)
    if selected == old:
        core.check_context(root, index_lock=restoration.guard_bytes(operation))
        transaction(root, ["symref-update HEAD %s ref %s" % (new, old),
                           "symref-update %s %s ref %s" % (ACTIVE, new, old),
                           "verify %s %s" % (new, operation["source"]),
                           "update %s %s %s" % (core.CURRENT, operation["source"], operation["base"])])
    if current(root) != new or core.reference(root, core.CURRENT) != operation["source"] or core.index_entries(root) != expected:
        raise core.Error("Switch context completion is not verified.")
    core.check_context(root, index_lock=restoration.guard_bytes(operation))
    operation["state"] = "completed"
    core.write_json(restoration.receipt_path(root), operation)
    restoration.cleanup(root, operation)
    return operation
