"""Git-backed capture, inspection, and retention primitives."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import unicodedata


class Error(Exception):
    """An explained refusal or incomplete operation."""


MAIN = "refs/heads/main"
CURRENT = "refs/pvm/current"
VERSIONS = "refs/pvm/versions/"
RECOVERIES = "refs/pvm/recoveries/"
ZERO = "0" * 40
STORAGE_FORMAT_VERSION = 5  # Coverage-aware projects support capture formats 1 and 2.
CAPTURE_FORMAT_VERSION = 1
FORMAT = {"format": 1, "coverage": "all-ordinary", "branch": "main"}
BRANCH_FORMAT = {"format": 2, "coverage": "all-ordinary"}
NAMED_FORMAT = {"format": 3, "coverage": "all-ordinary"}


def git_command(root, *args, index_file=None):
    """One isolated Git invocation contract for short commands and batch readers."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ATTR_NOSYSTEM="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_AUTHOR_NAME="PVM", GIT_AUTHOR_EMAIL="local@pvm.invalid",
               GIT_COMMITTER_NAME="PVM", GIT_COMMITTER_EMAIL="local@pvm.invalid")
    if index_file is not None:
        env["GIT_INDEX_FILE"] = str(index_file)
    cmd = ["git", "--no-pager", "--git-dir=" + str(root / ".git"),
           "--work-tree=" + str(root), "-c", "core.hooksPath=" + os.devnull,
           "-c", "core.fsmonitor=false", "-c", "gc.auto=0",
           "-c", "maintenance.auto=false", *args]
    return cmd, env


def git(root, *args, data=None, check=True, index_file=None):
    cmd, env = git_command(root, *args, index_file=index_file)
    result = subprocess.run(cmd, cwd=root, env=env, input=data,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and result.returncode:
        raise Error("Git could not complete %s: %s" %
                    (args[0], result.stderr.decode("utf-8", "replace").strip()))
    return result


def oid(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise Error("Use a complete version identifier from pvm history (40 lowercase hex characters).")
    return value


def text(result):
    return result.stdout.decode("utf-8").strip()


def decode_json(data):
    """Decode persisted evidence without silently choosing between duplicate fields."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate persisted JSON field: " + key)
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def read_json(path):
    try:
        return decode_json(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise Error("Missing or unreadable PVM information: %s" % path) from exc


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def find_root(start):
    start = Path(start).resolve()
    for root in (start, *start.parents):
        if os.path.lexists(root / ".git"):
            if (root / ".git").is_symlink() or not (root / ".git").is_dir():
                raise Error("Linked Git directories/worktrees are not supported by this increment.")
            marker = root / ".git" / "pvm" / "project.json"
            if not marker.exists():
                raise Error("A Git repository or incomplete initialization was found; PVM will not adopt or overwrite it.")
            from . import coverage
            coverage.current(root)
            return root
    raise Error("No PVM project found. Use pvm init in an ordinary folder first.")


def init(location):
    root = Path(location).resolve()
    if not root.is_dir():
        raise Error("Initialization requires an existing folder.")
    for parent in (root, *root.parents):
        if os.path.lexists(parent / ".git"):
            return find_root(root), False
    for directory, dirs, files in os.walk(root, onerror=lambda e: (_ for _ in ()).throw(e)):
        if any(n.casefold() == ".git" for n in dirs + files):
            raise Error("The folder contains Git management state; nested/adopted projects are not supported.")
    git(root, "init", "--quiet", "--initial-branch=main", "--object-format=sha1", "--template=")
    management = root / ".git" / "pvm"
    management.mkdir()
    write_json(management / "project.json", FORMAT)
    return root, True


def valid_name(name):
    if name in ("", ".", "..") or "/" in name or "\0" in name or name.casefold() == ".git":
        raise Error("Unsupported path component: %r" % name)
    try:
        name.encode("utf-8")
    except UnicodeError as exc:
        raise Error("PVM requires file names that can be represented in UTF-8.") from exc


def check_names(names):
    seen = set()
    for name in names:
        valid_name(name)
        key = unicodedata.normalize("NFC", name).casefold()
        if key in seen:
            raise Error("Case/Unicode-equivalent sibling names are not supported: %r" % name)
        seen.add(key)


def blob_id(data):
    digest = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0")
    digest.update(data)
    return digest.hexdigest()


def file_bytes(path):
    # O_NOFOLLOW prevents following a link substituted for the final file.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise Error("Only ordinary files are supported: %s" % path)
        data = stream.read()
        after = os.fstat(stream.fileno())
    signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode)
    if signature(before) != signature(after):
        raise Error("A file changed while being read; save and pause editing before retrying: %s" % path)
    return data, "100755" if before.st_mode & 0o111 else "100644"


def scan(root, store=False, paths=None):
    """Map covered contents; never read excluded bytes or traverse excluded subtrees."""
    from . import coverage
    rules = coverage.current(root)
    entries = {}

    def visit(folder, prefix):
        with os.scandir(folder) as iterator:
            children = sorted(iterator, key=lambda c: c.name)
        children = [c for c in children if not (not prefix and c.name == ".git")]
        check_names([c.name for c in children])
        for child in children:
            relative = prefix + child.name
            coverage.check_spelling(relative, rules)
            if not coverage.needed(relative, rules):
                continue
            if child.is_symlink():
                raise Error("Symbolic links are not supported; nothing was omitted silently: %r" % relative)
            if child.is_dir(follow_symlinks=False):
                entries[relative] = ("040000", "")
                visit(Path(child.path), relative + "/")
            elif child.is_file(follow_symlinks=False):
                if not coverage.included(relative, rules):
                    raise Error("An included exception is obstructed by an excluded file: %r" % relative)
                data, mode = file_bytes(child.path)
                identity = blob_id(data)
                if store and (paths is None or any(relative == p or relative.startswith(p + "/") for p in paths)):
                    stored = text(git(root, "hash-object", "-w", "--no-filters", "--stdin", data=data))
                    if stored != identity:
                        raise Error("Stored bytes did not match the captured file.")
                entries[relative] = (mode, identity)
            else:
                raise Error("Unsupported filesystem object: %r" % relative)

    visit(root, "")
    return entries


def make_tree(root, entries):
    children = {"": []}
    built = {}  # Reuse only this call's successfully stored identical subtrees.
    for path, (mode, identity) in entries.items():
        parent, _, name = path.rpartition("/")
        children.setdefault(parent, []).append((name, path, mode, identity))
        if mode == "040000":
            children.setdefault(path, [])

    def build(parent):
        records = []
        for name, path, mode, identity in children[parent]:
            kind = "tree" if mode == "040000" else "blob"
            if kind == "tree":
                identity = build(path)
            records.append((mode + " " + kind + " " + identity + "\t" + name).encode("utf-8") + b"\0")
        data = b"".join(records)
        if data not in built:
            built[data] = text(git(root, "mktree", "-z", data=data))
        return built[data]

    return build("")


def tree_entries(root, tree, reader=None):
    if reader is None:
        from .objects import Reader
        with Reader(root) as scoped:
            return tree_entries(root, tree, reader=scoped)
    entries = {}

    def visit(identity, prefix):
        children = reader.tree(identity)
        check_names([c[0] for c in children])
        for name, mode, kind, child in children:
            path = prefix + name
            if mode == "040000" and kind == "tree":
                entries[path] = (mode, "")
                visit(child, path + "/")
            elif mode in ("100644", "100755") and kind == "blob":
                entries[path] = (mode, oid(child))
            else:
                raise Error("Unsupported recorded entry: %r (%s)" % (path, mode))

    visit(tree, "")
    return entries


def reference(root, name):
    result = git(root, "show-ref", "--verify", "--quiet", name, check=False)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise Error("Cannot inspect Git reference: " + name)
    return oid(text(git(root, "show-ref", "--verify", "--hash", name)))


def commit_info(root, identity, reader=None):
    raw = reader.read(identity, "commit") if reader is not None else git(root, "cat-file", "commit", oid(identity)).stdout
    try:
        headers, message = raw.split(b"\n\n", 1)
        first = headers.splitlines()[0].decode("ascii")
        if not first.startswith("tree "):
            raise ValueError("missing tree")
        tree = first[5:]
    except (ValueError, IndexError, UnicodeError) as exc:
        raise Error("Recorded commit information is malformed; no contents inferred.") from exc
    return oid(tree), message.decode("utf-8", "replace").rstrip("\n")


def normalize_paths(paths):
    if paths is None:
        return None
    if not isinstance(paths, list) or not paths or any(not isinstance(p, str) for p in paths):
        raise Error("Choose --all or one or more literal --only paths.")
    normalized = []
    for path in paths:
        if path == ".":
            normalized.append(path)
            continue
        path = path.rstrip("/")
        for name in path.split("/"):
            valid_name(name)
        normalized.append(path)
    if "." in normalized:
        return None
    return [p for p in sorted(set(normalized))
            if not any(p.startswith(parent + "/") for parent in normalized if parent != p)]


def sealed_capture(root, identity, seal, kind="development", reader=None):
    raw = reader.read(seal, "tag") if reader is not None else git(root, "cat-file", "tag", oid(seal)).stdout
    return parse_capture(root, identity, raw, kind, reader=reader)


def parse_capture(root, identity, raw, kind="development", reader=None):
    """Validate capture evidence, including detached text kept after logical release."""
    tree, description = commit_info(root, identity, reader=reader)
    return interpret_capture(identity, raw, tree, description, kind)


def interpret_capture(identity, raw, tree, description, kind="development"):
    """Pure binding of supplied tag evidence to a commit's tree/message and fixed scope."""
    try:
        headers, message = raw.split(b"\n\n", 1)
        lines = headers.decode("utf-8").splitlines()
        metadata = decode_json(message)
        if not isinstance(metadata, dict) or type(metadata.get("format")) is not int or kind not in ("development", "recovery"):
            raise ValueError("invalid capture description")
        expected = {"format": CAPTURE_FORMAT_VERSION, "kind": kind, "scope": "whole", "tree": tree}
        if metadata.get("format") == 2:
            from . import coverage
            rules = coverage.validate(metadata["coverage"])
            if coverage.compact(rules) != rules or not description.endswith(coverage.trailer(rules)):
                raise ValueError("unbound coverage interpretation")
            description = description[:-len(coverage.trailer(rules))]
            expected.update(format=2, scope="covered", coverage=rules)
        if kind == "recovery":
            operation = metadata["operation"]
            if not isinstance(operation, str) or not re.fullmatch(r"[0-9a-f]{32}", operation):
                raise ValueError("invalid operation")
            expected.update(source=oid(metadata["source"]), base=oid(metadata["base"]) if metadata["base"] else None,
                            paths=normalize_paths(metadata["paths"]), operation=operation)
            if metadata["purpose"] not in ("before-restore", "before-switch", "before-continue", "before-merge", "before-resolve", "before-cancel"):
                raise ValueError("unknown recovery purpose")
            expected["purpose"] = metadata["purpose"]
            if "branch" in metadata:
                from . import branches
                branches.display(metadata["branch"])
                expected["branch"] = metadata["branch"]
            if "switch_to" in metadata:
                if "branch" not in metadata or metadata["paths"] is not None:
                    raise ValueError("missing switch context")
                branches.display(metadata["switch_to"])
                expected["switch_to"] = metadata["switch_to"]
            if metadata["purpose"] == "before-switch" and "switch_to" not in metadata:
                raise ValueError("missing switch destination")
        if lines[:3] != ["object " + identity, "type commit", "tag pvm-version"] or metadata != expected:
            raise ValueError("different capture description")
    except (ValueError, UnicodeError, KeyError, TypeError) as exc:
        raise Error("Version interpretation is missing or inconsistent; scope is unknown.") from exc
    return tree, description, metadata


def validate_seal(root, identity, seal):
    return sealed_capture(root, identity, seal)[:2]


def make_seal(root, identity, metadata):
    tag = "object %s\ntype commit\ntag pvm-version\ntagger PVM <local@pvm.invalid> %d +0000\n\n%s\n" % (
        identity, int(time.time()), json.dumps(metadata, sort_keys=True))
    return text(git(root, "mktag", data=tag.encode()))


def capture(root, identity):
    identity = oid(identity)
    seal = reference(root, VERSIONS + identity)
    kind = "development"
    if not seal:
        seal = reference(root, RECOVERIES + identity)
        kind = "recovery"
    if not seal:
        raise Error("No retained PVM capture description for this version; unknown scope is not empty scope.")
    from .objects import Reader
    with Reader(root) as reader:
        tree, description, metadata = sealed_capture(root, identity, seal, kind, reader=reader)
        entries = capture_entries(root, tree, metadata, reader=reader)
    blobs = sorted({obj for mode, obj in entries.values() if mode != "040000"})
    if blobs:
        inspection = git(root, "cat-file", "--batch-check", data=("\n".join(blobs) + "\n").encode()).stdout
        lines = inspection.decode("ascii").splitlines()
        if len(lines) != len(blobs) or any(not line.startswith(obj + " blob ") for obj, line in zip(blobs, lines)):
            raise Error("A retained version has missing or invalid file objects; availability is incomplete.")
    return entries, description, metadata


def capture_entries(root, tree, metadata, reader=None):
    """Interpret one fixed recorded tree/scope, independently of mutable retention."""
    entries = tree_entries(root, tree, reader=reader)
    if metadata["format"] == 2:
        from . import coverage
        if coverage.project(entries, metadata["coverage"]) != entries:
            raise Error("Recorded contents disagree with their coverage interpretation.")
    return entries


def snapshot(root, identity):
    return capture(root, identity)[:2]


def read_blob(root, identity):
    data = git(root, "cat-file", "blob", identity).stdout
    if blob_id(data) != identity:
        raise Error("Stored file bytes failed their Git identity check.")
    return data


def index_entries(root):
    entries = {}
    for item in git(root, "ls-files", "--stage", "-z").stdout.split(b"\0"):
        if not item:
            continue
        header, name = item.split(b"\t", 1)
        mode, identity, stage = header.decode().split()
        if stage != "0":
            raise Error("Git has unresolved index entries; leave them intact and resolve outside state first.")
        entries[name.decode("utf-8")] = (mode, identity)
    for item in git(root, "ls-files", "-v", "-z").stdout.split(b"\0"):
        if item and not item.startswith(b"H "):
            raise Error("Special Git index flags are unsupported; the index was left intact.")
    return entries


def files_only(entries):
    return {p: value for p, value in entries.items() if value[0] != "040000"}


def in_scope(path, paths):
    return paths is None or any(path == p or path.startswith(p + "/") for p in paths)


def view(entries, paths):
    return {p: v for p, v in entries.items() if in_scope(p, paths)}


def desired_contents(current, source, paths, known):
    if paths is not None:
        for path in paths:
            if path not in current and path not in source and path not in known:
                raise Error("Unknown selected path; absence is not an arbitrary deletion request: %r" % path)
    result = {p: v for p, v in current.items() if not in_scope(p, paths)}
    result.update(view(source, paths))
    siblings = {}
    for path in result:
        parent, _, name = path.rpartition("/")
        siblings.setdefault(parent, []).append(name)
        if parent and result.get(parent, (None,))[0] != "040000":
            raise Error("Restoration needs an unselected parent change at %r. Select that parent explicitly." % parent)
    for names in siblings.values():
        check_names(names)
    return result


def verify_payloads(root, entries):
    from .objects import Reader
    with Reader(root) as reader:
        reader.verify_payloads(entries)


def index_digest(root):
    path = root / ".git" / "index"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def check_context(root, index_lock=None):
    from . import branches
    rename = branches.rename_pending(root)
    if rename:
        from . import restoration
        if index_lock != restoration.guard_bytes(rename):
            raise Error("A branch rename is pending. Inspect branch and repeat its original branch --rename OLD --to NEW; working contents will not be replayed.")
    branches.current(root)
    for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "index.lock", "shallow", "info/grafts", "objects/info/alternates", "worktrees", "info/sparse-checkout"):
        if (root / ".git" / name).exists():
            if name == "index.lock" and index_lock is not None:
                path = root / ".git" / name
                if not path.is_symlink() and file_bytes(path)[0] == index_lock:
                    continue
            raise Error("Outside Git state requires attention: " + name)
    if text(git(root, "rev-parse", "--show-object-format")) != "sha1":
        raise Error("Unsupported Git object format.")


def baseline(root, index_lock=None):
    from . import branches
    check_context(root, index_lock=index_lock)
    current = reference(root, CURRENT)
    if reference(root, branches.current(root)) != current:
        raise Error("Git's branch moved outside PVM; recording is paused. Existing versions remain inspectable by ID.")
    if current and not reference(root, VERSIONS + current):
        raise Error("The current position is not retained development; outside context was left intact.")
    if not current and git(root, "for-each-ref", "--format=%(refname)", VERSIONS).stdout:
        raise Error("Recorded versions exist but the current position is missing; this is not a fresh project.")
    entries = snapshot(root, current)[0] if current else {}
    if index_entries(root) != files_only(entries):
        raise Error("Git has staged changes outside PVM; recording is paused and the index is untouched.")
    return current, entries


@contextlib.contextmanager
def locked(root, retention_initialization=False):
    with (root / ".git" / "pvm" / "lock").open("a+b") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Error("Another PVM mutation is running; retry when it finishes.") from exc
        try:
            if not retention_initialization:
                from . import release
                release.require_writable(root)
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def reconcile_index(root, tree, expected_digest, operation=None):
    """Reconcile only the index, using the existing working-operation guard when held."""
    from . import restoration
    guard = restoration.guard_bytes(operation) if operation else None
    expected = files_only(tree_entries(root, tree))
    check_context(root, index_lock=guard)
    if index_entries(root) != expected:
        if index_digest(root) != expected_digest:
            raise Error("The index changed outside PVM; no automatic replacement.")
        if operation:
            staged = restoration.stage_path(root, operation) / "prepared-index"
            if os.path.lexists(staged.parent) and (staged.parent.is_symlink() or not staged.parent.is_dir()):
                raise Error("Index staging changed outside PVM.")
            staged.parent.mkdir(exist_ok=True)
            for path in (staged, staged.with_name(staged.name + ".lock")):
                if os.path.lexists(path):
                    if path.is_symlink() or not path.is_file():
                        raise Error("Index staging changed outside PVM.")
                    path.unlink()
            git(root, "read-tree", tree, index_file=staged)
            if index_digest(root) != expected_digest:
                raise Error("Git staging changed before index handoff.")
            check_context(root, index_lock=guard)
            os.replace(staged, root / ".git/index")
        else:
            git(root, "read-tree", tree)  # No -u: never write working files.
    if index_entries(root) != expected:
        raise Error("Index reconciliation is incomplete.")
    check_context(root, index_lock=guard)


def validate_prepared_record(value):
    """Fixed recorded publication intent, including valid legacy optional fields.

    This validates only the supplied value. It does not prove object availability,
    branch/index/policy agreement, ancestry, protection, or publication completion.
    """
    from . import branches, coverage
    try:
        required = {"new", "old", "seal", "index_before"}
        if not isinstance(value, dict) or not required <= set(value) or set(value) - required - {"branch", "coverage"}:
            raise ValueError("unknown prepared recording fields")
        oid(value["new"])
        oid(value["seal"])
        if value["old"] is not None:
            oid(value["old"])
        digest = value["index_before"]
        if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("invalid index identity")
        if "branch" in value:
            branches.display(value["branch"])
        if "coverage" in value:
            coverage.validate(value["coverage"])
    except (Error, ValueError, KeyError, TypeError) as exc:
        raise Error("Unreadable interrupted-record information; no automatic reconciliation.") from exc
    return value


def finish_record(root, pending, operation=None):
    """Only reconcile this captured record; never recapture or write working files."""
    from . import coverage, restoration
    pending = validate_prepared_record(pending)
    coverage.check_fixed(root, pending)
    check_context(root, index_lock=restoration.guard_bytes(operation) if operation else None)
    from . import branches
    branch = pending.get("branch", MAIN)
    if branches.current(root) != branch:
        raise Error("The recording belongs to a different branch; no automatic reconciliation.")
    new, old, seal = pending["new"], pending["old"], pending["seal"]
    expected_digest = pending["index_before"]
    tree, _, metadata = sealed_capture(root, new, seal)
    verify_payloads(root, capture_entries(root, tree, metadata))
    heads = (reference(root, branch), reference(root, CURRENT))
    existing_seal = reference(root, VERSIONS + new)
    if heads == (old, old) and existing_seal in (None, seal):
        if index_digest(root) != expected_digest:
            raise Error("The index changed after record preparation; pending recording left intact.")
        old_value = old or ZERO
        retention = ("verify" if existing_seal else "create") + " %s %s" % (VERSIONS + new, seal)
        updates = "start\n%s\nupdate %s %s %s\nupdate %s %s %s\nprepare\ncommit\n" % (
            retention, branch, new, old_value, CURRENT, new, old_value)
        if operation and "source_branch" in operation:
            updates = updates.replace("prepare\n", "verify %s %s\nprepare\n" % (operation["source_branch"], operation["source"]))
        git(root, "update-ref", "--stdin", data=updates.encode())
    elif heads != (new, new) or existing_seal != seal:
        raise Error("Interrupted recording has conflicting reference state; no automatic reconciliation.")
    # Publication can complete before Git's ordinary index is brought up to date.
    # A retry may finish that step only if the index is still old or already correct.
    reconcile_index(root, tree, expected_digest, operation)
    if operation is None:
        (root / ".git" / "pvm" / "record.json").unlink()
    return new


def selected_state(previous, current, paths):
    """Compose a complete state, adding only necessary new ancestor directories."""
    if paths is None:
        return dict(current)
    inherited = dict(previous)
    for path in view(current, paths):
        parent = path.rpartition("/")[0]
        while parent:
            if not in_scope(parent, paths):
                if parent in previous and previous[parent][0] != "040000":
                    raise Error("Recording needs an unselected parent change at %r. Select that parent explicitly." % parent)
                if parent not in previous:
                    inherited[parent] = current[parent]  # Only directory containers, never sibling files.
            parent = parent.rpartition("/")[0]
    return desired_contents(inherited, current, paths, previous)


def record(root, description="", paths=None):
    selection_supplied = paths is not None
    paths = normalize_paths(paths)
    pending_path = root / ".git" / "pvm" / "record.json"
    with locked(root):
        from . import coverage, restoration
        restoration.before_record(root)
        if pending_path.exists():
            if description or selection_supplied:
                raise Error("An interrupted recording has a fixed capture and description. Retry bare record without --only or --description to finish it.")
            return finish_record(root, read_json(pending_path)), True
        old, previous = baseline(root)
        rules = coverage.current(root)
        old_scope = coverage.recorded(root, old)
        new_scope = coverage.compose(old_scope, rules, paths)
        before_index = index_digest(root)
        if paths is None:
            current = scan(root, store=True)
        else:
            observed = scan(root)
            coverage.check_selection(previous, observed, rules, paths)
            selected_state(previous, observed, paths)  # Refuse unknown/invalid scope before writing objects.
            current = scan(root, store=True, paths=paths)
            if current != observed:
                raise Error("Project contents changed during capture; no version published. Pause editing and retry.")
        if current != scan(root):
            raise Error("Project contents changed during capture; no version published. Pause editing and retry.")
        captured = selected_state(previous, current, paths)
        if coverage.current(root) != rules:
            raise Error("Coverage changed during capture; no version published.")
        if captured == previous and old_scope == new_scope:
            return None, False
        tree = make_tree(root, captured)
        metadata = coverage.metadata(root, "development", tree, new_scope)
        args = ["commit-tree", tree]
        if old:
            args += ["-p", old]
        new = text(git(root, *args, data=coverage.message(description or "Recorded version", metadata)))
        seal = reference(root, VERSIONS + new)
        if seal:
            if sealed_capture(root, new, seal)[2] != metadata:
                raise Error("Existing version has different scope; no interpretation replaced.")
        else:
            seal = make_seal(root, new, metadata)
        pending = {"new": new, "old": old, "seal": seal, "index_before": before_index}
        from . import branches
        pending["branch"] = branches.current(root)
        if coverage.enabled(root):
            pending["coverage"] = rules
        # Persist the fixed target before publishing any references.
        write_json(pending_path, pending)
        return finish_record(root, pending), False


def history(root):
    current = reference(root, CURRENT)
    if not current:
        if git(root, "for-each-ref", "--format=%(refname)", VERSIONS).stdout:
            raise Error("Current position is missing, but retained version references exist. Inspect known versions by ID.")
        return []
    identities = text(git(root, "rev-list", current)).splitlines()
    if any(not reference(root, VERSIONS + identity) for identity in identities):
        raise Error("Development history contains an unrecognized capture; no lineage inferred.")
    return [(identity, snapshot(root, identity)[1]) for identity in identities]


def recovery_history(root):
    refs = text(git(root, "for-each-ref", "--sort=-creatordate", "--format=%(refname)", RECOVERIES)).splitlines()
    return [(oid(ref[len(RECOVERIES):]), *capture(root, ref[len(RECOVERIES):])[1:]) for ref in refs]


def changes(previous, current):
    return [(path, "added" if path not in previous else "removed" if path not in current else "changed")
            for path in sorted(previous.keys() | current.keys()) if previous.get(path) != current.get(path)]


def copy_version(root, identity, destination):
    identity = oid(identity)
    try:
        entries, _ = snapshot(root, identity)
        # Verify every required object before creating a destination. Materialization
        # below independently checks actual bytes again; a prior pass is not a write guard.
        verify_payloads(root, entries)
    except (Error, OSError) as exc:
        exc.add_note("No copy destination was created. Inspect source evidence: pvm retention --id " + identity)
        raise
    raw = Path(destination).absolute()
    if not raw.parent.is_dir():
        raise Error("The copy destination's parent must already exist.")
    target = raw.parent.resolve() / raw.name
    if target == root or root in target.parents:
        raise Error("Choose a new destination outside the source project.")
    if os.path.lexists(target):
        raise Error("The destination already exists; PVM will not overwrite or merge into it.")
    target.mkdir()  # Exclusive creation. Never remove output on later failure.
    try:
        for path, (mode, obj) in sorted(entries.items()):
            output = target / path
            if mode == "040000":
                output.mkdir()
            else:
                data = read_blob(root, obj)
                with output.open("xb") as stream:
                    stream.write(data)
                output.chmod(0o755 if mode == "100755" else 0o644)
        if scan(target) != entries:
            raise Error("Retrieved contents failed independent read-back verification.")
    except (OSError, Error) as exc:
        raise Error("Copy incomplete at %s; partial output was left for inspection. %s. This output is not verified; choose a different new destination if retrying." % (target, exc)) from exc
    return target
