"""Fixed recorded-version names, using retained capture seals and Git ref transactions."""
from contextlib import nullcontext

from . import branches, core, coverage

PREFIX = "refs/pvm/names/"


def ref_for(name):
    return PREFIX + branches.spelling(name).encode("utf-8").hex()


def display(ref):
    try:
        name = bytes.fromhex(ref[len(PREFIX):]).decode("utf-8")
        if not ref.startswith(PREFIX) or ref_for(name) != ref:
            raise ValueError("noncanonical name")
        return name
    except (ValueError, UnicodeError) as exc:
        raise core.Error("Unrecognized version-name reference; no names changed.") from exc


def inventory(root):
    """Inspect the shared namespace without requiring every version's availability."""
    rows = core.git(root, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)",
                    "refs/heads/", PREFIX).stdout.decode("utf-8").splitlines()
    named, branch_refs, seen = [], [], set()
    for row in rows:
        ref, target, symbolic = row.split("\0")
        is_name = ref.startswith(PREFIX)
        label = display(ref) if is_name else branches.display(ref)
        key = branches.key(label)
        if symbolic or key in seen:
            raise core.Error("Ambiguous or symbolic references in the shared naming scope; no name inferred or changed.")
        seen.add(key)
        (named if is_name else branch_refs).append((label, ref, core.oid(target)))
    if not any(ref == core.MAIN for _, ref, _ in branch_refs):
        if branches.key("main") in seen:
            raise core.Error("The name main is reserved for the initial branch.")
        branch_refs.append(("main", core.MAIN, None))
    if named and not coverage.enabled(root) and core.read_json(root / ".git/pvm/project.json") != core.NAMED_FORMAT:
        raise core.Error("Version names disagree with the project format; no automatic adoption.")
    return sorted(named, key=lambda row: branches.key(row[0])), branch_refs


def retained(root, identity):
    entries, _, metadata = core.capture(root, identity)
    core.verify_payloads(root, entries)
    ref = (core.RECOVERIES if metadata["kind"] == "recovery" else core.VERSIONS) + identity
    return ref, core.reference(root, ref)


def target(root, seal, reader=None):
    raw = reader.read(seal, "tag") if reader is not None else core.git(root, "cat-file", "tag", seal).stdout
    first = raw.split(b"\n", 1)[0].decode("ascii")
    if not first.startswith("object "):
        raise core.Error("Named capture metadata is unreadable; no target inferred.")
    return core.oid(first[7:])


def checked(root, item):
    _, _, seal = item
    identity = target(root, seal)
    retained_ref, retained_seal = retained(root, identity)
    if retained_seal != seal:
        raise core.Error("The version name and retained capture description disagree; no automatic change.")
    return identity, retained_ref, seal


def listing(root):
    result = []
    for item in inventory(root)[0]:
        identity = None
        try:
            identity = target(root, item[2])
            checked(root, item)
            problem = None
        except (core.Error, UnicodeError, OSError) as exc:
            problem = str(exc)
        result.append((item[0], identity, problem))
    return result


def find(root, name, inventory_rows=None):
    named, branch_refs = inventory(root) if inventory_rows is None else inventory_rows
    key = branches.key(name)
    for item in named:
        if branches.key(item[0]) == key:
            identity, retention, seal = checked(root, item)
            return identity, [(item[1], seal), (retention, seal)]
    for label, ref, identity in branch_refs:
        if branches.key(label) == key:
            if not identity:
                raise core.Error("That branch has no recorded version. Record saved contents first; naming never records them.")
            retention, seal = retained(root, identity)
            return identity, [(ref, identity), (retention, seal)]
    raise core.Error("No such version or branch name. Use name or branch to list them.")


def resolve(root, name):
    return find(root, name)[0]


def mutate(root, action, label, identity=None, source=None, to=None, preview=False):
    """One ref transaction; previews never promote, reserve names, or create locks."""
    label = branches.spelling(label)
    with nullcontext() if preview else core.locked(root):
        named, branch_refs = inventory(root)
        existing = next((row for row in named if branches.key(row[0]) == branches.key(label)), None)
        if action == "assign":
            if (identity is None) == (source is None):
                raise core.Error("Assign a name to exactly one --id or --from source.")
            if source is not None:
                identity, checks = find(root, source)
            else:
                identity = core.oid(identity)
                retention, seal = retained(root, identity)
                checks = [(retention, seal)]
            retention, seal = retained(root, identity)
            if any(branches.key(row[0]) == branches.key(label) for row in branch_refs):
                raise core.Error("That name already identifies a branch; no version name assigned.")
            if existing:
                old_identity, _, _ = checked(root, existing)
                if old_identity != identity:
                    raise core.Error("That name already identifies another version; names never silently retarget.")
                return {"action": "unchanged", "name": existing[0], "identity": identity, "preview": preview}
            commands = ["create %s %s" % (ref_for(label), seal)]
        elif action in ("rename", "remove"):
            if not existing:
                raise core.Error("No such version name. Use name to inspect the current assignments.")
            identity, retention, seal = checked(root, existing)
            checks = [(retention, seal)]
            if action == "rename":
                to = branches.spelling(to)
                if to == existing[0]:
                    return {"action": "unchanged", "name": to, "identity": identity, "preview": preview}
                if any(branches.key(row[0]) == branches.key(to) for row in named + branch_refs if row != existing):
                    raise core.Error("The new name is already in use; original assignment remains.")
                commands = ["create %s %s" % (ref_for(to), seal), "delete %s %s" % (existing[1], seal)]
            else:
                commands = ["delete %s %s" % (existing[1], seal)]
        else:
            raise core.Error("Unknown naming action.")
        if not preview:
            # Older branch writers do not know the shared scope. Gate before publishing names.
            if not coverage.enabled(root) and core.read_json(root / ".git/pvm/project.json") != core.NAMED_FORMAT:
                core.write_json(root / ".git/pvm/project.json", core.NAMED_FORMAT)
            checks = list(dict.fromkeys(checks))
            branches.transaction(root, ["verify %s %s" % pair for pair in checks] + commands)
        return {"action": action, "name": to if action == "rename" else label,
                "identity": identity, "preview": preview}
