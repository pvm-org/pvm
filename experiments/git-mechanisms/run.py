#!/usr/bin/env python3
"""Disposable Git plumbing experiments. No PVM code or existing-repo mutation.

Run from any directory: python3 /path/to/run.py > /path/to/new-report.json
All repositories are created inside one TemporaryDirectory and removed on exit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import tempfile
from datetime import datetime, timezone


ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update({
    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
    "GIT_AUTHOR_NAME": "Mechanism fixture", "GIT_COMMITTER_NAME": "Mechanism fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-12-11T12:00:00+00:00",
    "GIT_COMMITTER_DATE": "2026-12-11T12:00:00+00:00",
})
CONFIG = {
    "core.hooksPath": os.devnull, "core.attributesFile": os.devnull,
    "core.autocrlf": "false", "core.safecrlf": "false",
    "gc.auto": "0", "gc.autoDetach": "false",
    "maintenance.auto": "false", "core.logAllRefUpdates": "false",
}
PREFIX = ["git"]
for key, value in CONFIG.items():
    PREFIX += ["-c", f"{key}={value}"]


def require(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


class Repo:
    def __init__(self, root, name):
        self.path = root / name
        self.path.mkdir()
        self.trace = []
        self.git("init", "--quiet", "--initial-branch=main", "--object-format=sha1",
                 "--template=")

    def git(self, *args, data=None, index=None, ok=True):
        env = dict(ENV)
        if index:
            env["GIT_INDEX_FILE"] = str(index)
        result = subprocess.run(PREFIX + list(args), cwd=self.path, env=env,
                                input=data, capture_output=True, timeout=30)
        self.trace.append({"args": list(args), "alternate_index": bool(index),
                           "exit": result.returncode})
        if ok and result.returncode:
            raise RuntimeError(f"{args}: {result.stderr.decode(errors='replace')}")
        return result

    def oid(self, *args, **kwargs):
        return self.git(*args, **kwargs).stdout.decode().strip()

    def blob(self, data):
        return self.oid("hash-object", "-w", "--no-filters", "--stdin", data=data)

    def tree(self, entries):
        # Each fixture path is one component; mktree handles canonical tree order.
        data = b"".join(f"{mode} {kind} {oid}\t{name}".encode() + b"\0"
                        for mode, kind, oid, name in entries)
        return self.oid("mktree", "-z", data=data)

    def commit(self, tree, message, parent=None):
        args = ["commit-tree", tree]
        if parent:
            args += ["-p", parent]
        return self.oid(*args, data=(message + "\n").encode())

    def version(self, message, parent=None):
        blob = self.blob((message + "\n").encode())
        tree = self.tree([("100644", "blob", blob, "intro.txt")])
        return self.commit(tree, message, parent), blob

    def ref(self, name, oid):
        self.git("update-ref", name, oid)

    def exists(self, oid):
        return self.git("cat-file", "-e", oid, ok=False).returncode == 0

    def maintenance(self):
        # Only called on our private temporary repositories, without other writers.
        self.git("reflog", "expire", "--expire=now", "--expire-unreachable=now", "--all")
        self.git("gc", "--prune=now", "--quiet")


def bytes_case(root):
    r = Repo(root, "M1-bytes")
    fixtures = {
        "intro.txt": b"Chapter one\nSecond line\n",
        "notes.txt": b"Notes\r\nSecond line\r\n",
        "mixed.txt": b"One\r\nTwo\nThree\r",
        "empty.bin": b"",
        "image.bin": bytes(range(256)),
        "large.bin": bytes(range(256)) * 4096,
        "r\u00e9sum\u00e9 notes.txt": "R\u00e9sum\u00e9\n".encode(),
    }
    observed = []
    for name, data in fixtures.items():
        (r.path / name).write_bytes(data)
        oid = r.blob(data)
        recovered = r.git("cat-file", "blob", oid).stdout
        require(recovered == data, f"Byte mismatch: {name}")
        observed.append({"path": name, "bytes": len(data), "oid": oid,
                         "sha256": hashlib.sha256(data).hexdigest(), "exact": True})
    (r.path / ".gitattributes").write_bytes(b"*.txt text eol=lf\n")
    raw = r.blob(fixtures["notes.txt"])
    filtered = r.oid("hash-object", "-w", "--path=notes.txt", "--stdin",
                     data=fixtures["notes.txt"])
    require(raw != filtered, "Expected explicit text attributes to change CRLF input")
    require(r.git("cat-file", "blob", filtered).stdout == b"Notes\nSecond line\n",
            "Unexpected converted bytes")
    require(all((r.path / name).read_bytes() == data for name, data in fixtures.items()),
            "Fixture working bytes changed")
    return {"fixtures": observed, "aggregate_fixture_bytes": sum(map(len, fixtures.values())),
            "conversion_control": {"raw": raw, "filtered": filtered,
                                   "observed": "CRLF becomes LF only through filtered path"}}, [r]


def selective_case(root):
    r = Repo(root, "M2-selective")
    old = {"intro.txt": b"old intro\n", "notes.txt": b"old notes\n",
           "export.pdf": b"old export bytes\n"}
    base = r.commit(r.tree([("100644", "blob", r.blob(data), name)
                            for name, data in old.items()]), "baseline")
    r.ref("refs/heads/main", base)
    r.git("reset", "--hard", "HEAD")
    current = {"intro.txt": b"new intro\n", "notes.txt": b"new working notes\n",
               "export.pdf": b"new excluded export\n"}
    for name, data in current.items():
        (r.path / name).write_bytes(data)
    r.git("add", "notes.txt")  # Deliberately different outside staged intent.
    public_index = (r.path / ".git/index").read_bytes()
    alt = r.path / ".git/fixture-index"
    r.git("read-tree", base, index=alt)
    selected = r.blob(current["intro.txt"])
    r.git("update-index", "--add", "--cacheinfo", f"100644,{selected},intro.txt", index=alt)
    tree = r.oid("write-tree", index=alt)
    expected = dict(old, **{"intro.txt": current["intro.txt"]})
    for name, data in expected.items():
        require(r.git("cat-file", "blob", f"{tree}:{name}").stdout == data,
                f"Unexpected selected result: {name}")
    require((r.path / ".git/index").read_bytes() == public_index, "Public index changed")
    require(all((r.path / name).read_bytes() == data for name, data in current.items()),
            "Working files changed")
    require(r.oid("rev-parse", "HEAD") == base, "Branch advanced")
    return {"base": base, "result_tree": tree, "selected": ["intro.txt"],
            "inherited": ["notes.txt", "export.pdf"], "public_index_unchanged": True,
            "working_bytes_unchanged": True, "branch_unchanged": True,
            "limitation": "Selection manually supplied; no coverage interpreter or PVM refusal tested"}, [r]


def structure_case(root):
    r = Repo(root, "M3-structure")
    empty = r.tree([])
    script = r.blob(b"#!/bin/sh\nexit 0\n")
    target = r.blob(b"../outside-target")
    tree = r.tree([("040000", "tree", empty, "empty folder"),
                   ("100755", "blob", script, "tool.sh"),
                   ("120000", "blob", target, "link")])
    listing = r.git("ls-tree", tree).stdout.decode()
    require("040000 tree " + empty + "\tempty folder" in listing, "Empty subtree absent")
    require("100755 blob " + script in listing and "120000 blob " + target in listing,
            "Object modes changed")
    require(r.git("cat-file", "blob", target).stdout == b"../outside-target", "Link text changed")
    alt = r.path / ".git/fixture-index"
    r.git("read-tree", tree, index=alt)
    index_listing = r.git("ls-files", "--stage", index=alt).stdout.decode()
    require("empty folder" not in index_listing, "Unexpected empty directory index entry")
    unchanged = r.oid("write-tree", index=alt)
    require(unchanged == tree, "Unchanged cached tree did not preserve original tree")
    replacement = r.blob(b"#!/bin/sh\nexit 1\n")
    r.git("update-index", "--cacheinfo", f"100755,{replacement},tool.sh", index=alt)
    rewritten = r.oid("write-tree", index=alt)
    after = r.git("ls-tree", rewritten).stdout.decode()
    require("empty folder" not in after and rewritten != tree,
            "Expected empty-folder loss after file entry update")
    # An opaque description tests storage only, not a proposed schema or interpreter.
    description = b"fixture-only\nempty: empty folder\nincluded absent: removed.txt\nexcluded: exports/\noutside recovery scope: notes.txt\n"
    metadata = r.blob(description)
    require(r.git("cat-file", "blob", metadata).stdout == description, "Description changed")
    return {"direct_tree": tree, "tree_listing": listing,
            "index_entries": index_listing, "unchanged_index_tree": unchanged,
            "unchanged_round_trip_preserved_empty_subtree": True,
            "after_file_entry_update_empty_subtree_lost": True,
            "index_rewritten_tree": rewritten,
            "index_rewritten_listing": after, "description_blob": metadata,
            "limitation": "No safe link materialization, empty-folder restoration, or scope semantics tested"}, [r]


def recovery_case(root):
    r = Repo(root, "M4-recovery")
    base, _ = r.version("development")
    r.ref("refs/heads/main", base)
    r.git("reset", "--hard", "HEAD")
    working_before = (r.path / "intro.txt").read_bytes()
    payload = r.blob(b"unfinished recovered bytes\r\n")
    scope = r.blob(b"fixture scope: intro.txt only; no whole-project absence claim\n")
    recovery = r.commit(r.tree([("100644", "blob", payload, "intro.txt"),
                                ("100644", "blob", scope, "fixture-scope.txt")]), "recovery fixture")
    a, b = "refs/experiment/reason-a", "refs/experiment/reason-b"
    r.ref(a, recovery)
    r.ref(b, recovery)
    all_ref_visible = recovery in r.oid("rev-list", "--all").splitlines()
    r.maintenance()
    require(all(r.exists(x) for x in (recovery, payload, scope)), "Active recovery lost")
    stale = r.git("update-ref", "-d", a, base, ok=False)
    require(stale.returncode != 0 and r.oid("rev-parse", a) == recovery, "Stale delete not refused")
    r.git("update-ref", "-d", a, recovery)
    r.maintenance()
    require(all(r.exists(x) for x in (recovery, payload, scope)), "Second reason failed to retain")
    r.git("update-ref", "-d", b, recovery)
    immediately_available = r.exists(recovery)
    r.maintenance()
    require(not any(r.exists(x) for x in (recovery, payload, scope)), "Unexpected surviving recovery root")
    require(r.oid("rev-parse", "HEAD") == base, "Recovery advanced development")
    require((r.path / "intro.txt").read_bytes() == working_before, "Release changed working file")
    return {"base": base, "recovery": recovery, "scope_blob": scope,
            "active_and_overlap_survived": True, "stale_delete_exit": stale.returncode,
            "generic_all_ref_history_includes_recovery": all_ref_visible,
            "available_immediately_after_final_ref_removal": immediately_available,
            "unavailable_after_explicit_maintenance": True,
            "branch_and_working_file_unchanged": True,
            "fixture_choice": "Parentless recovery; metadata in fixture tree; neither is selected PVM architecture"}, [r]


def ancestry_case(root):
    r = Repo(root, "M5-ancestry")
    b1, p1 = r.version("B1")
    b2, p2 = r.version("B2", b1)
    b3, p3 = r.version("B3", b2)
    r.ref("refs/heads/main", b1)
    r.ref("refs/heads/alternative", b3)
    retained = "refs/experiment/removed-branch"
    r.ref(retained, b3)
    r.git("update-ref", "-d", "refs/heads/alternative", b3)
    r.maintenance()
    require(all(r.exists(x) for x in (b1, b2, b3, p1, p2, p3)), "Retained ancestry lost")
    ancestry = r.oid("rev-list", b3).splitlines()
    require(ancestry == [b3, b2, b1], "Wrong ancestry")
    r.git("update-ref", "-d", retained, b3)
    r.maintenance()
    require(r.exists(b1) and r.exists(p1), "Main dependency lost")
    require(not any(r.exists(x) for x in (b2, b3, p2, p3)), "Unexpected unique ancestry root")
    return {"ancestry": ancestry, "retained_tip_protected_all_ancestors": True,
            "after_release_and_maintenance": {"B1": "available", "B2": "unavailable", "B3": "unavailable"}}, [r]


def metadata_case(root):
    observations, repos = [], []
    for layout in ("text-id", "commit-parent", "blob-entry"):
        r = Repo(root, "M6-" + layout)
        repos.append(r)
        version, payload = r.version("unique payload")
        text = f"historical version identity: {version}\n".encode()
        description = r.blob(text)
        entries = [("100644", "blob", description, "history.txt")]
        if layout == "blob-entry":
            entries.append(("100644", "blob", payload, "linked-payload"))
        history = r.commit(r.tree(entries), "history fixture",
                           parent=version if layout == "commit-parent" else None)
        r.ref("refs/experiment/history", history)
        r.ref("refs/experiment/content", version)
        r.git("update-ref", "-d", "refs/experiment/content", version)
        r.maintenance()
        require(r.git("cat-file", "blob", f"{history}:history.txt").stdout == text,
                "Historical identifier lost")
        version_present, payload_present = r.exists(version), r.exists(payload)
        require(version_present == (layout == "commit-parent"), "Unexpected version reachability")
        require(payload_present == (layout != "text-id"), "Unexpected payload reachability")
        observations.append({"layout": layout, "version": version, "history": history,
                             "identifier_text_retained": True, "version_available": version_present,
                             "payload_available": payload_present})
    return {"layouts": observations}, repos


def filesystem_profile(path):
    if platform.system() == "Darwin":
        # Resolve the actual volume containing the temporary fixtures.
        df = subprocess.check_output(["df", "-P", str(path)], text=True)
        mount = df.splitlines()[-1].split()[-1]
        result = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", mount], capture_output=True)
        if result.returncode == 0:
            info = plistlib.loads(result.stdout)
            return {k: info[k] for k in ("FilesystemType", "FilesystemName") if k in info}
    return {"type": "not determined"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=[f"M{i}" for i in range(1, 7)],
                        help="Run only one mechanism case; omit to run all six")
    args = parser.parse_args()
    report = {"run_utc": datetime.now(timezone.utc).isoformat(),
              "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "scope": "Git mechanism experiments only; no PVM implementation",
              "profile": {"system": platform.system(), "release": platform.release(),
                          "macos": platform.mac_ver()[0], "machine": platform.machine(),
                          "python": platform.python_version(),
                          "git": subprocess.check_output(["git", "--version"], text=True).strip(),
                          "git_config_overrides": CONFIG, "object_format": "sha1",
                          "user_system_config_and_system_attributes": "disabled",
                          "templates": "empty", "concurrent_writers": "none in fixture repos"},
              "cases": []}
    with tempfile.TemporaryDirectory(prefix="pvm-git-mechanisms-") as temporary:
        root = Path(temporary)
        report["profile"]["filesystem"] = filesystem_profile(root)
        for number, case in enumerate((bytes_case, selective_case, structure_case,
                                       recovery_case, ancestry_case, metadata_case), 1):
            if args.case and args.case != f"M{number}":
                continue
            entry = {"id": f"M{number}", "name": case.__name__}
            try:
                observed, repos = case(root)
                entry.update(verdict="passed", observations=observed,
                             commands={r.path.name: r.trace for r in repos})
            except Exception as exc:
                entry.update(verdict="failed", error=str(exc))
            report["cases"].append(entry)
    report["disposable_repositories_removed"] = not root.exists()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all(c["verdict"] == "passed" for c in report["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
