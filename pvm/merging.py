"""One-source merge review, explicit file decisions, and protected completion/cancellation."""
import re
import tempfile
import uuid
from pathlib import Path

from . import branches, core, coverage, restoration

TERMINAL = ("completed", "cancelled")
STATES = ("preparing", "review", "resolving", "cancelling", "completing", *TERMINAL)
CONFLICTS = ("content", "binary/large", "delete/modify", "mode")


def receipt(root):
    return root / ".git/pvm/merge.json"


def candidate_ref(operation):
    return "refs/pvm/merge-candidates/" + operation["operation"]


def entry_value(entry):
    return list(entry) if entry else None


def read(root):
    if not receipt(root).exists():
        return None
    return validate_work_source(root, validate_operation(core.read_json(receipt(root))))


def validate_operation(value):
    """Pure receipt schema and internal phase/context relationships; no live observations."""
    try:
        fields = {"format", "operation", "state", "branch", "receiving", "source_branch", "source", "ancestor",
                  "candidate", "conflicts", "resolved", "work", "completion", "recoveries", "result", "reused", "index_before"}
        if isinstance(value, dict) and value.get("format") == 2:
            fields |= {"coverage", "candidate_coverage"}
            coverage.validate(value["coverage"])
            coverage.validate(value["candidate_coverage"])
        if not isinstance(value, dict) or set(value) != fields or type(value["format"]) is not int or value["format"] not in (1, 2) or value["state"] not in STATES:
            raise ValueError("unknown receipt")
        if not re.fullmatch(r"[0-9a-f]{32}", value["operation"]):
            raise ValueError("invalid operation identity")
        for name in ("branch", "source_branch"):
            branches.display(value[name])
        for name in ("receiving", "source", "ancestor", "candidate"):
            core.oid(value[name])
        if value["branch"] == value["source_branch"]:
            raise ValueError("identical branches")
        if value["index_before"] is not None and not re.fullmatch(r"[0-9a-f]{64}", value["index_before"]):
            raise ValueError("invalid index identity")
        if not isinstance(value["conflicts"], dict) or not isinstance(value["resolved"], dict):
            raise ValueError("invalid decisions")
        for path, kind in value["conflicts"].items():
            if core.normalize_paths([path]) != [path] or kind not in CONFLICTS:
                raise ValueError("invalid conflict")
        for path, entry in value["resolved"].items():
            if path not in value["conflicts"]:
                raise ValueError("unknown accepted decision")
            if entry is not None:
                if not isinstance(entry, list) or len(entry) != 2 or entry[0] not in ("100644", "100755"):
                    raise ValueError("invalid accepted contents")
                core.oid(entry[1])
        if not isinstance(value["recoveries"], list) or not isinstance(value["reused"], bool):
            raise ValueError("invalid retention/result information")
        for identity in value["recoveries"]:
            core.oid(identity)
        work = value["work"]
        if work is not None:
            if not isinstance(work, dict) or set(work) != {"capture", "tree", "accept"}:
                raise ValueError("invalid working request")
            restoration.validate_operation(work["capture"])
            core.oid(work["tree"])
            if not isinstance(work["accept"], list) or any(p not in value["conflicts"] for p in work["accept"]):
                raise ValueError("unknown decisions")
            capture = work["capture"]
            if (capture.get("branch") != value["branch"] or capture.get("switch_to") is not None
                    or capture["base"] != value["receiving"] or capture["index_before"] != value["index_before"]
                    or capture["state"] != "active" or capture["source"] not in (value["source"], value["receiving"])
                    or capture.get("coverage") != value.get("coverage")):
                raise ValueError("working request context differs")
            if value["state"] == "preparing":
                if work["tree"] != value["candidate"] or capture["source"] != value["source"] or capture["paths"] is not None or work["accept"]:
                    raise ValueError("preparation request differs")
            else:
                if value["state"] == "resolving" and (not capture["paths"] or work["accept"] != capture["paths"]):
                    raise ValueError("resolution scope differs")
                if value["state"] == "cancelling" and (capture["source"] != value["receiving"] or capture["paths"] is not None or work["accept"]):
                    raise ValueError("cancellation request differs")
        if (value["state"] in ("preparing", "resolving", "cancelling")) != (work is not None):
            raise ValueError("inconsistent working phase")
        completion = value["completion"]
        if completion is not None:
            core.validate_prepared_record(completion)
            if set(completion) != {"new", "old", "seal", "index_before", "branch"}:
                raise ValueError("invalid completion")
            if completion["old"] != value["receiving"] or completion["branch"] != value["branch"] or completion["index_before"] != value["index_before"]:
                raise ValueError("completion context differs")
        if (value["state"] in ("completing", "completed")) != (completion is not None):
            raise ValueError("inconsistent completion phase")
        if value["result"] is not None:
            core.oid(value["result"])
        if value["state"] == "completed" and value["result"] != completion["new"]:
            raise ValueError("inconsistent completed result")
    except (KeyError, TypeError, ValueError) as exc:
        raise core.Error("Merge information is unreadable; no automatic changes or cleanup.") from exc
    return value


def validate_work_source(root, value):
    """Check the immutable source-tree binding after pure receipt validation.

    This is not the live branch/policy/guard validation required before a write.
    """
    work = value["work"]
    if work is not None and value["state"] != "preparing":
        if work["tree"] != core.commit_info(root, work["capture"]["source"])[0]:
            raise core.Error("Merge information is unreadable; no automatic changes or cleanup.")
    return value


def require_idle(root):
    operation = read(root)
    if operation:
        if operation["state"] not in TERMINAL:
            if operation["state"] == "completing":
                raise core.Error("Merge completion is pending. Repeat merge --complete without a description to finish the fixed capture.")
            if operation["state"] == "review":
                raise core.Error("A merge awaits review. Use status to inspect decisions before merge --complete, or merge --cancel for protected cancellation.")
            raise core.Error("Merge working changes are pending. Use merge --continue for the fixed request, or merge --cancel for protected cancellation.")
        lock = root / ".git/index.lock"
        owned_guard = lock.is_file() and not lock.is_symlink() and core.file_bytes(lock)[0] == restoration.guard_bytes(operation)
        if core.reference(root, candidate_ref(operation)) or owned_guard:
            action = "--complete" if operation["state"] == "completed" else "--cancel"
            raise core.Error("Merge cleanup remains; repeat merge " + action + ".")


def check_context(root, operation, completing=False):
    coverage.check_fixed(root, operation)
    core.check_context(root, index_lock=restoration.guard_bytes(operation))
    if branches.current(root) != operation["branch"] or core.reference(root, operation["source_branch"]) != operation["source"]:
        raise core.Error("Merge branch context changed; fixed inputs will not be retargeted.")
    allowed = {operation["receiving"]}
    if completing and operation["completion"]:
        allowed.add(operation["completion"]["new"])
    current = core.reference(root, core.CURRENT)
    if current not in allowed or core.reference(root, operation["branch"]) != current:
        raise core.Error("Receiving development changed during the merge; no automatic reconciliation.")
    if not completing:
        core.baseline(root, index_lock=restoration.guard_bytes(operation))
        if core.index_digest(root) != operation["index_before"]:
            raise core.Error("Git staging changed during merge review; index left intact.")
    if core.reference(root, candidate_ref(operation)) != operation["candidate"]:
        raise core.Error("The retained merge candidate is missing or changed.")
    for identity in {operation["receiving"], operation["source"], *operation["recoveries"]}:
        core.verify_payloads(root, core.snapshot(root, identity)[0])


def ancestor(root, older, newer):
    result = core.git(root, "merge-base", "--is-ancestor", older, newer, check=False)
    if result.returncode not in (0, 1):
        raise core.Error("Git could not establish merge ancestry.")
    return result.returncode == 0


def scalar(base, receiving, source):
    if receiving == source or source == base:
        return receiving, False
    if receiving == base:
        return source, False
    return receiving, True


def text_merge(root, base, receiving, source):
    contents = [core.read_blob(root, entry[1]) if entry else b"" for entry in (receiving, base, source)]
    try:
        for data in contents:
            if b"\0" in data or len(data) > 512 * 1024:
                return None, "binary/large"
            data.decode("utf-8")
    except UnicodeError:
        return None, "binary/large"
    with tempfile.TemporaryDirectory(prefix="pvm-merge-text-") as temporary:
        paths = [Path(temporary) / name for name in ("receiving", "base", "source")]
        for path, data in zip(paths, contents):
            path.write_bytes(data)
        result = core.git(root, "merge-file", "--stdout", *map(str, paths), check=False)
    if result.returncode == 0:
        identity = core.text(core.git(root, "hash-object", "-w", "--no-filters", "--stdin", data=result.stdout))
        if identity != core.blob_id(result.stdout):
            raise core.Error("Merged file bytes failed identity verification.")
        return identity, None
    if 1 <= result.returncode <= 127:
        return None, "content"  # Never write Git's marker output into the project.
    raise core.Error("Git's file merger could not produce a candidate; nothing applied.")


def combine(root, base, receiving, source):
    result, conflicts = {}, {}
    for path in sorted(base.keys() | receiving.keys() | source.keys()):
        b, r, s = base.get(path), receiving.get(path), source.get(path)
        chosen, conflict = scalar(b, r, s)
        if conflict:
            if any(entry and entry[0] == "040000" for entry in (b, r, s)):
                raise core.Error("Structural merge conflict requires a wider decision; this increment will not guess: %r" % path)
            kind = "delete/modify"
            if r and s:
                mode, mode_conflict = scalar(b[0] if b else None, r[0], s[0])
                blob, blob_conflict = scalar(b[1] if b else None, r[1], s[1])
                kind = "mode" if mode_conflict else None
                if blob_conflict:
                    blob, text_conflict = text_merge(root, b, r, s)
                    kind = kind or text_conflict
                if not kind:
                    chosen = (mode, blob)
            if kind:
                conflicts[path] = kind
                chosen = r
        if chosen:
            result[path] = chosen
    # Empty directories remain explicit. Missing parents and aliases need structural decisions.
    try:
        core.desired_contents({}, result, None, {})
    except core.Error as exc:
        raise core.Error("Structural merge result is unsupported; no working contents changed. " + str(exc)) from exc
    return result, conflicts


def plan_work(root, operation, current, tree, paths, phase, source, accept=()):
    capture = restoration.new_operation(root, source, paths, operation["receiving"])
    original, _ = core.snapshot(root, operation["receiving"])
    target_scope = operation.get("candidate_coverage", {}) if phase == "preparing" else coverage.recorded(root, source)
    coverage.desired(root, current, core.tree_entries(root, tree), paths,
                     original.keys() | operation["conflicts"].keys(), target_scope)
    if core.view(current, paths) != core.view(coverage.project(original, coverage.current(root)), paths):
        purpose = {"preparing": "before-merge", "resolving": "before-resolve", "cancelling": "before-cancel"}[phase]
        identity = restoration.capture_recovery(root, current, capture, purpose=purpose)
        capture["protection"] = identity
        capture["recoveries"].append(identity)
        operation["recoveries"].append(identity)
    operation["work"] = {"capture": capture, "tree": tree, "accept": list(accept)}
    operation["state"] = phase
    core.write_json(receipt(root), operation)


def run_work(root, operation):
    restoration.acquire_guard(root, operation)
    check_context(root, operation)
    work = operation["work"]
    capture = work["capture"]
    current = core.scan(root)
    target = core.tree_entries(root, work["tree"])
    original, _ = core.snapshot(root, capture["protection"])
    target_scope = operation.get("candidate_coverage", {}) if operation["state"] == "preparing" else coverage.recorded(root, capture["source"])
    desired = coverage.desired(root, current, target, capture["paths"], original.keys() | operation["conflicts"].keys(), target_scope)
    core.verify_payloads(root, core.view(target, capture["paths"]))
    if current != desired and core.view(current, capture["paths"]) != core.view(coverage.project(original, coverage.current(root)), capture["paths"]):
        identity = restoration.capture_recovery(root, current, capture, continuation=True)
        if identity not in operation["recoveries"]:
            operation["recoveries"].append(identity)
            capture["recoveries"].append(identity)
        core.write_json(receipt(root), operation)
    if current != desired:
        restoration.apply_contents(root, current, desired, operation)
    elif core.scan(root) != current:
        raise core.Error("Working contents changed during verification; merge remains pending.")
    check_context(root, operation)
    for path in work["accept"]:
        operation["resolved"][path] = entry_value(desired.get(path))
    operation["state"] = "cancelled" if operation["state"] == "cancelling" else "review"
    operation["work"] = None
    core.write_json(receipt(root), operation)
    if operation["state"] == "cancelled":
        cleanup(root, operation)
    else:
        restoration.clean_stage(root, operation)
    return operation


def cleanup(root, operation):
    if operation["state"] not in TERMINAL:
        raise core.Error("Cannot clean up a pending merge.")
    restoration.cleanup(root, operation)
    reference = candidate_ref(operation)
    existing = core.reference(root, reference)
    if existing:
        if existing != operation["candidate"]:
            raise core.Error("Merge candidate retention changed outside PVM; left intact.")
        core.git(root, "update-ref", "-d", reference, existing)


def prepare(root, name, leave_work=False):
    with core.locked(root):
        branches.ready(root)
        receiving, ours = core.baseline(root)
        source_branch, source = branches.resolve(root, name)
        if not receiving or not source:
            raise core.Error("Merging requires recorded versions on both branches.")
        if ancestor(root, source, receiving):
            return None
        current = core.scan(root)
        if current != coverage.project(ours, coverage.current(root)) and not leave_work:
            raise core.Error("Unrecorded work: record it, postpone merging, or use merge NAME --leave-work. No merge is pending.")
        bases = core.text(core.git(root, "merge-base", "--all", receiving, source, check=False)).splitlines()
        if len(bases) != 1:
            raise core.Error("This increment requires one shared merge base; unrelated or multiple-base histories are deferred.")
        base = core.oid(bases[0])
        base_entries, _ = core.snapshot(root, base)
        theirs, _ = core.snapshot(root, source)
        scope = coverage.merge_scope(root, (base, receiving, source))
        for entries in (base_entries, ours, theirs):
            core.verify_payloads(root, entries)
        candidate, conflicts = combine(root, base_entries, ours, theirs)
        coverage.desired(root, current, candidate, None, ours, scope)
        tree = core.make_tree(root, candidate)
        operation = {"format": 1, "operation": uuid.uuid4().hex, "state": "preparing", "branch": branches.current(root),
                     "receiving": receiving, "source_branch": source_branch, "source": source, "ancestor": base,
                     "candidate": tree, "conflicts": conflicts, "resolved": {}, "work": None, "completion": None,
                     "recoveries": [], "result": None, "reused": False, "index_before": core.index_digest(root)}
        if coverage.enabled(root):
            operation.update(format=2, coverage=coverage.current(root), candidate_coverage=scope)
        core.git(root, "update-ref", candidate_ref(operation), tree, core.ZERO)
        try:
            plan_work(root, operation, current, tree, None, "preparing", source)
        except (core.Error, OSError):
            try:
                saved = read(root)
                if not saved or saved["operation"] != operation["operation"]:
                    core.git(root, "update-ref", "-d", candidate_ref(operation), tree)
            except (core.Error, OSError):
                pass  # Uncertain receipt publication keeps the candidate reachable.
            raise
        return run_work(root, operation)


def unresolved(operation, current):
    return {path: kind for path, kind in operation["conflicts"].items()
            if path not in operation["resolved"] or operation["resolved"][path] != entry_value(current.get(path))}


def resolve(root, paths, use=None):
    with core.locked(root):
        operation = read(root)
        if not operation or operation["state"] != "review":
            raise core.Error("Resolve needs a merge ready for review; use status or merge --continue.")
        restoration.acquire_guard(root, operation)
        check_context(root, operation)
        paths = core.normalize_paths(paths)
        if paths is None or any(p not in operation["conflicts"] for p in paths):
            raise core.Error("Select explicit conflicted files; unknown paths or whole folders do not resolve decisions.")
        current = core.scan(root)
        if any(current.get(p, (None,))[0] == "040000" for p in paths):
            raise core.Error("A conflicted file became a folder; linked structural resolution is deferred.")
        if use:
            identity = operation["source"] if use == "source" else operation["receiving"]
            entries, _ = core.snapshot(root, identity)
            core.desired_contents(current, entries, paths, current.keys() | operation["conflicts"].keys())
            core.verify_payloads(root, core.view(entries, paths))
            tree = core.commit_info(root, identity)[0]
            plan_work(root, operation, current, tree, paths, "resolving", identity, paths)
            return run_work(root, operation)
        for path in paths:
            operation["resolved"][path] = entry_value(current.get(path))
        core.write_json(receipt(root), operation)
        return operation


def complete(root, description=""):
    with core.locked(root):
        operation = read(root)
        if not operation:
            raise core.Error("No merge to complete.")
        if operation["state"] == "completed":
            cleanup(root, operation)
            return operation
        if operation["state"] not in ("review", "completing"):
            raise core.Error("Merge is not ready for completion; inspect status.")
        restoration.acquire_guard(root, operation)
        check_context(root, operation, completing=operation["state"] == "completing")
        if operation["state"] == "review":
            observed = core.scan(root)
            if unresolved(operation, observed):
                raise core.Error("Unresolved or changed conflict decisions remain. Inspect status and explicitly resolve their current contents.")
            captured = core.scan(root, store=True)
            if captured != observed or core.scan(root) != captured:
                raise core.Error("Candidate changed during capture; nothing completed. Pause editing and retry.")
            theirs, _ = core.snapshot(root, operation["source"])
            scope = coverage.compact(coverage.current(root))
            reuse = operation["ancestor"] == operation["receiving"] and captured == theirs and coverage.recorded(root, operation["source"]) == scope
            if reuse and description:
                raise core.Error("This result reuses the existing descendant; no new version can receive a description. Merge remains pending; retry without --description.")
            if reuse:
                identity = operation["source"]
            else:
                tree = core.make_tree(root, captured)
                metadata = coverage.metadata(root, "development", tree, scope)
                message = coverage.message(description or "Merge " + branches.display(operation["source_branch"]), metadata)
                identity = core.text(core.git(root, "commit-tree", tree, "-p", operation["receiving"], "-p", operation["source"], data=message))
            seal = core.reference(root, core.VERSIONS + identity)
            if seal:
                core.validate_seal(root, identity, seal)
            else:
                tree = core.commit_info(root, identity)[0]
                seal = core.make_seal(root, identity, coverage.metadata(root, "development", tree, scope))
            coverage.check_fixed(root, operation)
            operation["completion"] = {"new": identity, "old": operation["receiving"], "seal": seal,
                                       "index_before": operation["index_before"], "branch": operation["branch"]}
            operation["reused"] = reuse
            operation["state"] = "completing"
            core.write_json(receipt(root), operation)
        elif description:
            raise core.Error("Interrupted completion has a fixed capture/description; retry merge --complete without --description.")
        operation["result"] = core.finish_record(root, operation["completion"], operation)
        operation["state"] = "completed"
        core.write_json(receipt(root), operation)
        cleanup(root, operation)
        return operation


def cancel(root):
    with core.locked(root):
        operation = read(root)
        if not operation:
            raise core.Error("No merge to cancel.")
        if operation["state"] == "cancelled":
            cleanup(root, operation)
            return operation
        if operation["state"] in ("completing", "completed"):
            raise core.Error("Completion has begun or finished; finish it with merge --complete. Later changes use restoration, not cancellation.")
        restoration.acquire_guard(root, operation)
        check_context(root, operation)
        if operation["state"] != "cancelling":
            current = core.scan(root)
            tree = core.commit_info(root, operation["receiving"])[0]
            plan_work(root, operation, current, tree, None, "cancelling", operation["receiving"])
        return run_work(root, operation)


def continue_merge(root):
    with core.locked(root):
        operation = read(root)
        if not operation:
            raise core.Error("No merge to continue.")
        if operation["state"] in ("preparing", "resolving", "cancelling"):
            return run_work(root, operation)
        if operation["state"] == "review":
            return operation
        if operation["state"] in TERMINAL:
            cleanup(root, operation)
            return operation
        raise core.Error("Completion has a fixed capture; use merge --complete to finish it without recapturing later edits.")
