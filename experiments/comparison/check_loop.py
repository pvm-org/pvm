"""Inside make dev: compare booklet/event-pack states without disturbing either project."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
OLDER = "117120b5e0a540b6f8a0bc9a4be0d55091ba2b13"


def inventory(root):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*")}


def contents(root):
    return {p: value for p, value in inventory(root).items() if p != ".git" and not p.startswith(".git/")}


def run(output):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-comparison-usage-") as temporary:
        base = Path(temporary).resolve()
        older = base / "Older implementation"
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
            before = inventory(root) if args[0] == "compare" else None
            result = subprocess.run([old_command if old else "pvm", *args], cwd=root, capture_output=True, text=True)
            stdout, stderr = [s.replace(str(base), "<fixture>") for s in (result.stdout, result.stderr)]
            print(f"\n[{root.name}; {'older' if old else 'development'}] $ pvm {shlex.join(args)}\n{stdout}{stderr}", flush=True)
            report["commands"].append({"project": root.name, "implementation": "older" if old else "current",
                                       "args": args, "exit": result.returncode, "stdout": stdout, "stderr": stderr})
            assert (result.returncode == 0) == success, stdout + stderr
            if before is not None:
                assert inventory(root) == before, "comparison changed working or management contents"
            return stdout + stderr

        original = base / "Original booklet"
        (original / "Chapters").mkdir(parents=True)
        (original / "Chapters/Opening.txt").write_bytes(b"The ferry joined two villages.\r\n")
        (original / "Notes.txt").write_text("Archive notes.\n")
        (original / "Cover.bin").write_bytes(b"original cover\0\xff")
        (original / "Empty").mkdir()
        initial = contents(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["current_identity"] = json.loads(command(book, "--diagnostics"))
        report["older_identity"] = json.loads(command(book, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development"
        assert report["current_identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        first = command(book, "record", "--description", "First draft", old=True).splitlines()[0].split()[-1]
        command(book, "name", "First draft", "--from", "main", old=True)
        (book / "Chapters/Opening.txt").write_text("The ferry kept two villages connected.\n")
        (book / "Notes.txt").write_text("Unfinished interpretation.\n")
        command(book, "compare", "--only", "Chapters")
        selected = command(book, "record", "--only", "Chapters", "--description", "Opening ready").splitlines()[0].split()[-1]
        text = command(book, "compare", "--from", "First draft", "--to", "main")
        assert '+The ferry kept' in text and 'Unfinished interpretation' not in text
        assert 'No differences' in command(book, "compare", "--from-id", first, "--to-id", selected, "--only", "Notes.txt")
        command(book, "copy", "--id", selected, "--to", "../Selected copy")
        expected = dict(initial, **{"Chapters/Opening.txt": contents(book)["Chapters/Opening.txt"]})
        assert contents(base / "Selected copy") == expected
        command(book, "exclude", "Notes.txt")
        (book / "Cover.bin").write_bytes(b"new cover\0\xff")
        command(book, "record", "--description", "Print draft without research")
        text = command(book, "compare", "--from", "First draft", "--to", "main")
        assert 'omitted in To by recorded coverage "Notes.txt"' in text and 'internal comparison unavailable' in text
        command(book, "compare", "--from", "First draft", "--to", "main", "--only", "Chapters", "--only", "Cover.bin")
        command(book, "include", "Notes.txt")
        command(book, "exclude", "Chapters")
        assert command(book, "compare", "--from", "First draft", "--to", "main") == text
        command(book, "compare", "--from", "First draft", success=False)
        command(book, "compare", "--from", "First draft", "--to", "main", "--only", ".", "--only", "Typo", success=False)
        command(book, "copy", "--from", "First draft", "--to", "../Original copy", old=True)
        assert contents(base / "Original copy") == initial
        command(book, "compare", old=True)
        command(book, "record", "--description", "Current policy and finished notes", old=True)
        assert contents(original) == initial

        event_original = base / "Original event pack"
        event_original.mkdir()
        (event_original / "Programme.txt").write_text("Doors open at six.\n")
        (event_original / "Handouts").mkdir()
        event = base / "Working event pack"
        shutil.copytree(event_original, event)
        event_initial = contents(event_original)
        command(event, "init")
        start = command(event, "record", "--description", "Initial programme").splitlines()[0].split()[-1]
        command(event, "branch", "Later doors")
        (event / "Programme.txt").write_text("Doors open at seven.\n")
        alternative = command(event, "record", "--description", "Later admission").splitlines()[0].split()[-1]
        command(event, "switch", "main")
        (event / "Programme.txt").write_text("Doors open at five.\n")
        command(event, "record", "--description", "Early admission")
        command(event, "merge", "Later doors")
        text = command(event, "compare", "--from", "main", "--to", "Later doors")
        assert '-Doors open at five.' in text and '+Doors open at seven.' in text
        command(event, "compare", "--from-id", start, "--to", "Later doors", "--only", "Handouts")
        command(event, "merge", "--cancel")
        command(event, "branch", "--remove", "Later doors")
        command(event, "history", "--all")
        assert '+Doors open at seven.' in command(event, "compare", "--from-id", start, "--to-id", alternative)
        (event / "Programme.txt").write_text("Unfinished event timing.\n")
        result = command(event, "restore", "--id", start, "--only", "Programme.txt")
        recovery = next(line.split()[2] for line in result.splitlines() if line.startswith("Recovery version:"))
        command(event, "name", "Saved timing", "--id", recovery)
        text = command(event, "compare", "--from-id", start, "--to", "Saved timing")
        assert 'Kind: recovery' in text and '+Unfinished event timing.' in text
        command(event, "copy", "--from", "Saved timing", "--to", "../Saved timing copy")
        assert (base / "Saved timing copy/Programme.txt").read_text() == "Unfinished event timing.\n"
        assert contents(event_original) == event_initial
        report["observations"] = {"every_comparison_preserved_work_and_management": True,
            "historical_scope_independent_of_current_policy": True, "selected_versions_inherited_unselected_contents": True,
            "missing_endpoint_and_unknown_selector_refused": True, "pending_conflict_comparison_readonly": True,
            "removed_development_and_recovery_compared": True, "independent_copies_verified": True,
            "preceding_client_record_compare_copy_succeeded": True, "originals_unchanged": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest
                                      for p, digest in report["source_sha256"].items())
    assert report["sources_unchanged"]
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
