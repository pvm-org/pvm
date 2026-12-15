"""Specific commitment lifetimes and conservative, resumable protection release."""
import hashlib
import json
import re
import uuid
from contextlib import nullcontext

from . import branches, core, coverage

PREFIX = "refs/pvm/commitments/"
READY = "refs/pvm/retention-ready"


def enabled(root):
    return core.read_json(root / ".git/pvm/project.json").get("format") == 5


def blob(root, value):
    return core.text(core.git(root, "hash-object", "-w", "--stdin", data=(json.dumps(value, sort_keys=True) + "\n").encode()))


def ref_for(identity):
    if not isinstance(identity, str) or not re.fullmatch(r"(?:recovery|removed):(?:[0-9a-f]{32}|[0-9a-f]{64})", identity):
        raise core.Error("Select one complete recovery or removed commitment reference from retention; branch/name assignments use their own commands.")
    return PREFIX + identity.replace(":", "/")


def ready(root):
    target = core.reference(root, READY)
    if target is None:
        return False
    try:
        value = core.decode_json(core.read_blob(root, target))
        if not isinstance(value, dict) or set(value) != {"format", "initial"} or value["format"] != 1 or not isinstance(value["initial"], list) or value["initial"] != sorted(set(value["initial"])):
            raise ValueError("unknown manifest")
        for identity in value["initial"]:
            ref = ref_for(identity)
            if core.reference(root, ref) is None:
                return False
        return True
    except (core.Error, ValueError, TypeError, UnicodeError) as exc:
        raise core.Error("Unknown retention initialization information; no protection changed.") from exc



def read_record(root, ref, target):
    try:
        value = core.decode_json(core.read_blob(root, target))
        fields = {"format", "id", "kind", "state", "source", "seal", "tip", "label", "scope"}
        if value["state"] in ("ending", "ended"):
            fields |= {"released", "evidence", "unavailable"}
        if value["state"] == "ending":
            fields.add("expected")
        if set(value) != fields or value["format"] != 1 or value["state"] not in ("active", "ending", "ended"):
            raise ValueError("unknown record")
        if ref_for(value["id"]) != ref or value["kind"] != value["id"].split(":")[0]:
            raise ValueError("different commitment identity")
        core.oid(value["tip"])
        core.oid(value["seal"])
        scope = value["scope"]
        if not isinstance(scope, list) or scope != sorted(set(scope)) or value["tip"] not in scope:
            raise ValueError("unknown preserved scope")
        for version in scope:
            core.oid(version)
        if value["kind"] == "recovery":
            if scope != [value["tip"]] or value["source"] != core.RECOVERIES + value["tip"] or value["label"] != "Recovery capture":
                raise ValueError("different recovery scope")
        elif (branches.spelling(value["label"]) != value["label"] or
              value["source"] != branches.REMOVED + value["label"].encode().hex() + "/" + value["tip"]):
            raise ValueError("different removal origin")
        if value["state"] in ("ending", "ended"):
            for field in ("released", "unavailable"):
                if not isinstance(value[field], list) or value[field] != sorted(set(value[field])) or not set(value[field]) <= set(scope):
                    raise ValueError("unknown release outcome")
            if set(value["evidence"]) != set(value["released"]):
                raise ValueError("missing released capture interpretation")
            for version, raw in value["evidence"].items():
                if not isinstance(raw, str) or not raw.startswith("object " + version + "\ntype commit\ntag pvm-version\n"):
                    raise ValueError("different capture interpretation")
                metadata = core.decode_json(raw.partition("\n\n")[2])
                if not isinstance(metadata, dict) or metadata.get("kind") != ("recovery" if value["kind"] == "recovery" else "development"):
                    raise ValueError("unknown released interpretation")
        if value["state"] == "ending":
            if not isinstance(value["expected"], dict) or ref in value["expected"]:
                raise ValueError("unknown release preconditions")
            for expected_ref, pair in value["expected"].items():
                if core.git(root, "check-ref-format", expected_ref, check=False).returncode or not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("invalid release precondition")
                core.oid(pair[0])
                if not isinstance(pair[1], str):
                    raise ValueError("invalid symbolic precondition")
            if value["expected"].get(value["source"]) != [value["seal"], ""]:
                raise ValueError("missing original protection precondition")
            for version, raw in value["evidence"].items():
                data = raw.encode("utf-8")
                seal = hashlib.sha1(b"tag " + str(len(data)).encode() + b"\0" + data).hexdigest()
                anchor = (core.RECOVERIES if value["kind"] == "recovery" else core.VERSIONS) + version
                if value["expected"].get(anchor) != [seal, ""]:
                    raise ValueError("released evidence disagrees with the authorized protection")
        return value
    except (core.Error, ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise core.Error("Commitment evidence is unreadable or inconsistent: " + ref) from exc


def catalog(root):
    result = {}
    rows = core.git(root, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)", PREFIX)
    if rows.stderr:
        raise core.Error("Commitment references may be incomplete; no protection changed.")
    for line in rows.stdout.decode().splitlines():
        ref, target, symbolic = line.split("\0")
        if symbolic:
            raise core.Error("Unexpected symbolic commitment reference; no protection changed.")
        value = read_record(root, ref, target)
        result[value["id"]] = (ref, target, value)
    return result


def require_writable(root):
    if enabled(root):
        if not ready(root):
            raise core.Error("Retention initialization is pending or its evidence is incomplete. Repeat release --reason REFERENCE; ordinary writes are paused.")
        if any(r["state"] == "ending" for _, _, r in catalog(root).values()):
            raise core.Error("A retention release is pending. Inspect retention and repeat release with that exact reason; other writes are paused.")


def active_record(reason):
    return {"format": 1, "id": reason["id"], "kind": reason["kind"], "state": "active",
            "source": reason["ref"], "seal": reason["target"], "tip": reason["version"],
            "label": reason["label"], "scope": sorted(reason["scope"])}


def birth_commands(root, kind, source, seal, tip, label, scope):
    """Publish a new lifetime alongside its existing capture/marker protection."""
    if not enabled(root):
        return []
    if not ready(root):
        raise core.Error("Retention initialization is pending; repeat release before writing.")
    records = catalog(root)
    active = [r for _, _, r in records.values() if r["state"] == "active" and r["source"] == source]
    if active:
        if len(active) != 1 or active[0]["seal"] != seal or active[0]["scope"] != sorted(scope):
            raise core.Error("Existing commitment disagrees with the preserved state.")
        ref, target, _ = records[active[0]["id"]]
        return ["verify %s %s" % (ref, target)]
    identity = kind + ":" + uuid.uuid4().hex
    value = {"format": 1, "id": identity, "kind": kind, "state": "active", "source": source,
             "seal": seal, "tip": tip, "label": label, "scope": sorted(scope)}
    return ["create %s %s" % (ref_for(identity), blob(root, value))]


def require_idle(root):
    from . import merging, restoration
    merging.require_idle(root)
    operation = restoration.read_operation(root)
    if ((root / ".git/pvm/record.json").exists() or branches.rename_pending(root) or
            (operation and operation["state"] in ("active", "applied"))):
        raise core.Error("Finish or stop the pending operation before release; its required protection remains intact.")
    core.check_context(root)  # Outside locks, shallow history, and detached contexts are not release inputs.
    if core.reference(root, core.CURRENT) != core.reference(root, branches.current(root)):
        raise core.Error("Current recorded context disagrees with its branch; no protection changed.")


def plan(root, identity):
    from . import retention
    ref_for(identity)
    require_idle(root)
    observed = retention.Inventory(root)
    reason = next((r for r in observed.reasons if r["id"] == identity), None)
    if reason is None or reason["kind"] not in ("recovery", "removed"):
        raise core.Error("No such active commitment; inspect retention. No current/latest reason is inferred.")
    if observed.issues or any(r["issues"] for r in observed.reasons):
        raise core.Error("Retention relationships are incomplete or inconsistent; inspect retention before release.")
    # Ended records need not remain available. Every current anchor, however, needs
    # a known interpretation and complete immutable ancestry before accounting.
    for version in observed.anchors:
        value = observed.versions[version]
        if value["metadata"] is None or len(value["anchors"]) != 1:
            raise core.Error("Capture interpretation or protection is uncertain: " + version)
        primary = core.reference(root, value["anchors"][0])
        core.sealed_capture(root, version, primary, value["metadata"]["kind"])
        if observed.lineage(version)[1]:
            raise core.Error("Required ancestry is incomplete: " + version)
    for item in observed.reasons:
        for version in item["scope"]:
            if version not in observed.anchors:
                raise core.Error("A continuing or selected commitment lacks capture protection: " + version)
        if item["kind"] == "name":
            value = observed.versions[item["version"]]
            if observed.refs[value["anchors"][0]][0] != item["target"]:
                raise core.Error("A name and capture interpretation disagree; no protection changed.")
    allowed = (core.VERSIONS, core.RECOVERIES, branches.REMOVED, "refs/pvm/names/", PREFIX)
    if any(ref.startswith("refs/pvm/") and ref not in (core.CURRENT, branches.ACTIVE, READY) and not ref.startswith(allowed)
           for ref in observed.refs):
        raise core.Error("Unrecognized PVM protection references; no release accounting inferred.")
    scope = reason["scope"]
    remaining = [r for r in observed.reasons if r["id"] != identity]
    logical = set().union(*(r["scope"] for r in remaining)) if remaining else set()
    roots = (set(observed.anchors) - scope) | logical
    protected = set()
    for version in roots:
        lineage, issues = observed.lineage(version)
        if issues:
            raise core.Error("Continuing Git dependencies are uncertain; no protection changed.")
        protected.update(lineage)
    dropping = scope - protected
    evidence = {}
    for version in dropping:
        seal = observed.refs[observed.anchors[version][0]][0]
        evidence[version] = core.git(root, "cat-file", "tag", seal).stdout.decode("utf-8")
    observed.check()
    return {"observed": observed, "reason": reason, "remaining": remaining, "logical": logical,
            "protected": protected, "dropping": dropping, "evidence": evidence}


def verify_commands(observed, changed):
    return ["verify %s %s" % (ref, target) for ref, (target, symbolic) in observed.refs.items()
            if not symbolic and ref not in changed]


def initialize(root, planned):
    """Older writers are gated before refs change; all capture protection stays up."""
    observed = planned["observed"]
    records = [active_record(r) for r in observed.reasons if r["kind"] in ("recovery", "removed")]
    existing = catalog(root)
    expected = {r["id"]: r for r in records}
    if any(identity not in expected or row[2] != expected[identity] for identity, row in existing.items()):
        raise core.Error("Existing commitment records disagree with initialization; no automatic adoption.")
    commands = ["create %s %s" % (ref_for(r["id"]), blob(root, r)) for r in records if r["id"] not in existing]
    manifest = {"format": 1, "initial": sorted(expected)}
    existing_ready = core.reference(root, READY)
    if existing_ready:
        if core.decode_json(core.read_blob(root, existing_ready)) != manifest:
            raise core.Error("Incomplete initialization manifest disagrees with existing protection.")
    else:
        commands.append("create %s %s" % (READY, blob(root, manifest)))
    observed.check()
    core.write_json(root / ".git/pvm/project.json", {"format": 5, "coverage": "path-rules", "rules": coverage.current(root)})
    # A crash here leaves format 5 with no readiness ref: readers can inspect,
    # other writers pause, and repeating release safely recomputes initialization.
    branches.transaction(root, commands + verify_commands(observed, set()))


def finish(root, ref, target, value):
    """A durable ending record precedes deletions; interruption never loses intent."""
    from . import retention
    snapshot = retention.observation(root)
    code, rows, warnings, _ = snapshot
    if code or warnings:
        raise core.Error("Reference evidence is incomplete during release; no further protection removed.")
    actual = {}
    for row in rows.decode().splitlines():
        name, oid, symbolic = row.split("\0")
        actual[name] = [oid, symbolic]
    if actual.pop(ref, None) != [target, ""]:
        raise core.Error("The pending commitment changed; no further protection removed.")
    expected = value["expected"]
    removing = {(core.RECOVERIES if value["kind"] == "recovery" else core.VERSIONS) + v for v in value["released"]}
    if value["kind"] == "removed":
        removing.add(value["source"])
    if any(name not in expected or pair != expected[name] for name, pair in actual.items()) or any(name not in actual and name not in removing for name in expected):
        raise core.Error("Protection or assignments changed during interrupted release; no further protection removed. Inspect retention.")
    commands = ["delete %s %s" % (name, actual[name][0]) for name in sorted(removing) if name in actual]
    commands += ["verify %s %s" % (name, pair[0]) for name, pair in actual.items() if name not in removing and not pair[1]]
    commands.append("verify %s %s" % (ref, target))
    branches.transaction(root, commands)
    # Only after all planned removals are observed can the lifetime become ended.
    if any(core.reference(root, name) is not None for name in removing):
        raise core.Error("Release is still pending; repeat the same reason. No completion claimed.")
    ended = {key: item for key, item in value.items() if key != "expected"}
    ended["state"] = "ended"
    after = blob(root, ended)
    checks = ["verify %s %s" % (name, pair[0]) for name, pair in actual.items() if name not in removing and not pair[1]]
    branches.transaction(root, ["update %s %s %s" % (ref, after, target)] + checks)
    return ended


def perform(root, identity, preview=False):
    ref_for(identity)
    with nullcontext() if preview else core.locked(root, retention_initialization=True):
        if enabled(root) and ready(root):
            records = catalog(root)
            previous = records.get(identity)
            if previous and previous[2]["state"] == "ended":
                return {"ended": previous[2], "repeated": True, "preview": preview}
            pending = [r for r in records.values() if r[2]["state"] == "ending"]
            if pending:
                if len(pending) != 1 or pending[0][2]["id"] != identity:
                    raise core.Error("A different release is pending; inspect retention and repeat its exact reference.")
                if preview:
                    return {"pending": pending[0][2], "preview": True, "repeated": False}
                require_idle(root)
                ended = finish(root, *pending[0])
                return {"ended": ended, "resumed": True, "repeated": False, "preview": False}
        planned = plan(root, identity)
        if preview:
            return {**planned, "preview": True, "repeated": False}
        if not enabled(root) or not ready(root):
            initialize(root, planned)
            planned = plan(root, identity)
        observed, reason = planned["observed"], planned["reason"]
        ref, before, value = catalog(root)[identity]
        ending = {**value, "state": "ending", "released": sorted(planned["dropping"]), "evidence": planned["evidence"],
                  "unavailable": sorted(v for v in reason["scope"] if observed.versions[v]["availability"] != "available"),
                  "expected": {name: list(pair) for name, pair in observed.refs.items() if name != ref}}
        target = blob(root, ending)
        observed.check()
        branches.transaction(root, ["update %s %s %s" % (ref, target, before)] + verify_commands(observed, {ref}))
        ended = finish(root, ref, target, ending)
        return {**planned, "ended": ended, "preview": False, "repeated": False}
