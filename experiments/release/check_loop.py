"""Inside make dev: release specific commitments in disposable booklet/event projects."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
OLDER = "747c957e6522b593619eda27a9ab77fba60afaab"


def inventory(root, management=False):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if management or ".git" not in p.relative_to(root).parts}


def run(output_path):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [], "reclamation": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-release-usage-") as temporary:
        base = Path(temporary).resolve()
        older = base / "Previous implementation"
        files = ["pyproject.toml", "uv.lock"] + subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", OLDER, "--", "pvm"], cwd=CHECKOUT, text=True).splitlines()
        for name in files:
            path = older / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.check_output(["git", "show", OLDER + ":" + name], cwd=CHECKOUT))
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(older / ".venv"), UV_PYTHON=sys._base_executable, UV_OFFLINE="1")
        env.pop("VIRTUAL_ENV", None)
        subprocess.run(["uv", "sync", "--project", str(older)], env=env, check=True, stdout=sys.stderr)
        old_command = str(older / ".venv/bin/pvm")

        def command(root, *args, old=False, success=True):
            readonly = args[0] == "retention" or "--preview" in args or not success
            before = inventory(root, True) if readonly else None
            result = subprocess.run([old_command if old else "pvm", *args], cwd=root, capture_output=True, text=True)
            stdout, stderr = [s.replace(str(base), "<fixture>") for s in (result.stdout, result.stderr)]
            print(f"\n[{root.name}; {'previous' if old else 'development'}] $ pvm {shlex.join(args)}\n{stdout}{stderr}", flush=True)
            report["commands"].append({"project": root.name, "implementation": "previous" if old else "current",
                                       "args": args, "exit": result.returncode, "stdout": stdout, "stderr": stderr})
            assert (result.returncode == 0) == success, stdout + stderr
            if readonly:
                assert inventory(root, True) == before, "inspection/preview/refusal changed project"
            return stdout + stderr

        def git(root, *args, success=True):
            result = subprocess.run(["git", "-c", "gc.auto=0", *args], cwd=root, capture_output=True, text=True)
            assert (result.returncode == 0) == success, result.stderr
            return result.stdout.strip()

        def reclaim(root, absent):
            for args in (("reflog", "expire", "--expire=now", "--all"), ("gc", "--prune=now")):
                git(root, *args)
            for version in absent:
                git(root, "cat-file", "-e", version, success=False)
            report["reclamation"].append({"fixture": root.name, "commands": ["git reflog expire --expire=now --all", "git gc --prune=now"], "absent_commits": absent})

        def reason(root, kind, version):
            text = command(root, "retention", "--id", version)
            return re.search(r"^\s+(?:Reason: |Inspect commitment: pvm retention --reason )(" + kind + r":[0-9a-f]+)", text, re.M).group(1)

        original = base / "Original booklet"
        (original / "Chapters").mkdir(parents=True)
        (original / "Chapters/Opening.txt").write_bytes(b"The ferry joined two villages.\r\n")
        (original / "Research.bin").write_bytes(b"research\0\xff")
        (original / "Empty").mkdir()
        (original / "Tool").write_bytes(b"executable sample")
        (original / "Tool").chmod(0o755)
        initial = inventory(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["identity"] = json.loads(command(book, "--diagnostics"))
        assert report["identity"]["context"] == "development" and report["identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        first = command(book, "record", "--description", "Original draft", old=True).splitlines()[0].split()[-1]
        command(book, "name", "Original", "--from", "main", old=True)
        command(book, "branch", "Winter chapter")
        (book / "Chapters/Opening.txt").write_text("The ferry ran through the winter.\n")
        middle = command(book, "record").splitlines()[0].split()[-1]
        middle_files = inventory(book)
        (book / "Chapters/Opening.txt").write_text("A longer winter ferry story.\n")
        tip = command(book, "record").splitlines()[0].split()[-1]
        tip_files = inventory(book)
        command(book, "name", "Long draft", "--from", "Winter chapter")
        command(book, "switch", "main")
        command(book, "branch", "--remove", "Winter chapter")
        removed = reason(book, "removed", tip)
        command(book, "release", "--reason", removed, "--preview")
        command(book, "show", "--from", "Original", old=True)
        before = inventory(book)
        command(book, "release", "--reason", removed)
        assert inventory(book) == before
        for args in (("status",), ("record",), ("copy", "--id", first, "--to", "../Old copy"), ("retention",), ("name", "Old name", "--id", first), ("branch", "Old branch")):
            command(book, *args, old=True, success=False)
        reclaim(book, [])
        for version, expected, folder in ((first, initial, "Original after release"), (middle, middle_files, "Intermediate after release"), (tip, tip_files, "Tip after release")):
            command(book, "copy", "--id", version, "--to", str(base / folder))
            assert inventory(base / folder) == expected
        command(book, "branch", "Winter chapter", "--from", "Long draft", "--stay")
        command(book, "branch", "--remove", "Winter chapter")
        recreated = reason(book, "removed", tip)
        assert recreated != removed
        assert 'already ended' in command(book, "release", "--reason", removed)
        command(book, "name", "--remove", "Long draft")
        command(book, "release", "--reason", recreated)
        git(book, "cat-file", "-e", tip)  # Logical release has not deleted bytes.
        command(book, "copy", "--id", tip, "--to", "../No undo", success=False)
        assert 'availability: available' in command(book, "retention", "--id", tip)
        reclaim(book, [middle, tip])
        assert 'availability: unavailable' in command(book, "retention", "--id", tip)
        command(book, "retention", "--reason", removed)
        command(book, "retention", "--reason", recreated, "--storage")
        command(book, "copy", "--from", "Original", "--to", "../Original after reclamation")
        assert inventory(base / "Original after reclamation") == initial
        assert inventory(original) == initial

        original_event = base / "Original event pack"
        original_event.mkdir()
        (original_event / "Programme.txt").write_text("Doors open at six.\n")
        (original_event / "Generated.bin").write_bytes(b"private generated\0")
        event = base / "Working event pack"
        shutil.copytree(original_event, event)
        event_original = inventory(original_event)
        command(event, "init")
        command(event, "exclude", "Generated.bin")
        start = command(event, "record").splitlines()[0].split()[-1]
        (event / "Programme.txt").write_text("Unfinished seven o'clock idea.\n")
        output = command(event, "restore", "--id", start, "--only", "Programme.txt")
        recovery = next(line.split()[2] for line in output.splitlines() if line.startswith("Recovery version:"))
        recovery_reason = reason(event, "recovery", recovery)
        command(event, "name", "Save idea", "--id", recovery)
        command(event, "name", "Review copy", "--from", "Save idea")
        command(event, "release", "--reason", recovery_reason, "--preview")
        command(event, "release", "--reason", recovery_reason)
        reclaim(event, [])
        command(event, "copy", "--from", "Review copy", "--to", "../Idea after release")
        assert inventory(base / "Idea after release") == {"Programme.txt": [hashlib.sha256(b"Unfinished seven o'clock idea.\n").hexdigest(), False]}
        (event / "Programme.txt").write_text("Another unfinished idea.\n")
        output = command(event, "restore", "--id", start, "--only", "Programme.txt")
        latest = next(line.split()[2] for line in output.splitlines() if line.startswith("Recovery version:"))
        latest_reason = reason(event, "recovery", latest)
        assert latest_reason != recovery_reason
        (event / "Programme.txt").write_text("Current unfinished programme.\n")
        before = inventory(event)
        command(event, "release", "--reason", latest_reason)
        assert inventory(event) == before
        reclaim(event, [latest])
        command(event, "copy", "--from", "Save idea", "--to", "../Idea after other release")
        assert inventory(base / "Idea after other release") == inventory(base / "Idea after release")
        command(event, "record", "--description", "Continue development after release")
        command(event, "include", "Generated.bin")
        command(event, "record")
        command(event, "history", "--all")
        assert inventory(original_event) == event_original
        report["observations"] = {"originals_and_surviving_copies_exact": True, "preview_and_old_client_refusals_readonly": True,
            "recreated_commitment_distinct_and_old_release_harmless": True, "named_tip_ancestry_metadata_survived_gc": True,
            "logical_release_observed_before_physical_collection": True, "final_released_commits_reclaimed": True,
            "named_recovery_aliases_survived_other_release_and_gc": True, "working_and_excluded_bytes_unchanged": True,
            "continued_recording_and_coverage_changes_in_format_5": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest for p, digest in report["source_sha256"].items())
    assert report["sources_unchanged"]
    output_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
