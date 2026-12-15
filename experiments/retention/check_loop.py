"""Inside make dev: inspect booklet/event-pack preservation without changing either project."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
OLDER = "87295cfd1bfa079f8a1420ebcd6a5670008cd550"


def inventory(root):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*")}


def contents(root):
    return {p: value for p, value in inventory(root).items() if p != ".git" and not p.startswith(".git/")}


def run(output_path):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-retention-usage-") as temporary:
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
            before = inventory(root) if args[0] == "retention" else None
            result = subprocess.run([old_command if old else "pvm", *args], cwd=root, capture_output=True, text=True)
            stdout, stderr = [s.replace(str(base), "<fixture>") for s in (result.stdout, result.stderr)]
            print(f"\n[{root.name}; {'older' if old else 'development'}] $ pvm {shlex.join(args)}\n{stdout}{stderr}", flush=True)
            report["commands"].append({"project": root.name, "implementation": "older" if old else "current",
                                       "args": args, "exit": result.returncode, "stdout": stdout, "stderr": stderr})
            assert (result.returncode == 0) == success, stdout + stderr
            if before is not None:
                assert inventory(root) == before, "retention inspection changed working or management contents"
            return stdout + stderr

        original = base / "Original booklet"
        (original / "Chapters").mkdir(parents=True)
        (original / "Chapters/Opening.txt").write_text("The ferry joined two villages.\n")
        (original / "Research.bin").write_bytes(b"archive research\0\xff")
        (original / "Empty").mkdir()
        initial = contents(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["current_identity"] = json.loads(command(book, "--diagnostics"))
        report["older_identity"] = json.loads(command(book, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development"
        assert report["current_identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        assert 'No recorded identities discovered' in command(book, "retention", "--storage")
        first = command(book, "record", "--description", "First draft", old=True).splitlines()[0].split()[-1]
        command(book, "name", "Original", "--from", "main", old=True)
        command(book, "name", "Archive copy", "--from", "Original")
        command(book, "branch", "Long ending")
        (book / "Chapters/Opening.txt").write_text("The ferry ran throughout the winter.\n")
        middle = command(book, "record", "--description", "Explore winter opening").splitlines()[0].split()[-1]
        (book / "Chapters/Opening.txt").write_text("A longer account of the winter ferry.\n")
        tip = command(book, "record", "--description", "Extended opening").splitlines()[0].split()[-1]
        command(book, "switch", "main")
        command(book, "branch", "--remove", "Long ending")
        command(book, "branch", "Long ending", "--stay")
        output = command(book, "retention")
        removed = re.search(r'^removed:[0-9a-f]{64}', output, re.M).group()
        details = command(book, "retention", "--reason", removed)
        assert all(identity in details for identity in (first, middle, tip))
        assert 'historical branch spelling, not a live alias' in details
        overlap = command(book, "retention", "--from", "Original")
        assert 'Fixed version name: "Original"' in overlap and 'Fixed version name: "Archive copy"' in overlap
        assert 'Active branch history: "Long ending"' in overlap and 'Retained after branch removal' in overlap
        command(book, "name", "Long draft", "--id", tip)
        assert 'Git ancestry dependency of name:' in command(book, "retention", "--id", middle)
        command(book, "exclude", "Research.bin")
        command(book, "record", "--description", "Manage booklet without archive binary")
        (book / "Chapters/Opening.txt").write_text("Unfinished opening idea.\n")
        restored = command(book, "restore", "--from", "Original", "--only", "Chapters")
        recovery = next(line.split()[2] for line in restored.splitlines() if line.startswith("Recovery version:"))
        command(book, "name", "Saved opening", "--id", recovery)
        output = command(book, "retention", "--from", "Saved opening", "--storage")
        assert 'Recovery retention' in output and 'Fixed version name' in output
        assert 'exclude "Research.bin"' in output
        assert 'size-pack:' in output and 'neither logical retained size nor reclaimable space' in output
        command(book, "copy", "--from", "Original", "--to", "../Original retrieved", old=True)
        assert contents(base / "Original retrieved") == initial
        command(book, "record", "--description", "Continue with preceding client", old=True)
        command(book, "retention", "--reason", removed)
        command(book, "retention", "--reason", "missing", success=False)
        command(book, "history", "--all")
        assert contents(original) == initial

        # Independent damaged copy: a missing older payload cannot erase its reasons or hide intact versions.
        damaged = base / "Damaged independent copy"
        shutil.copytree(book, damaged)
        blob = subprocess.check_output(["git", "rev-parse", middle + ":Chapters/Opening.txt"], cwd=damaged, text=True).strip()
        (damaged / ".git/objects" / blob[:2] / blob[2:]).unlink()
        output = command(damaged, "retention", "--id", middle)
        assert 'availability: unavailable' in output and 'Unmet preservation commitment' in output
        assert 'Retained after branch removal' in output
        assert 'availability: available' in command(damaged, "retention", "--from", "Original")
        command(damaged, "retention", "--reason", removed)
        # Missing primary evidence with an intact independent name still permits verification of the capture.
        subprocess.run(["git", "update-ref", "-d", "refs/pvm/versions/" + first], cwd=damaged, check=True)
        output = command(damaged, "retention", "--from", "Original")
        assert 'availability: available' in output and 'capture safeguard: not observed' in output

        original_event = base / "Original event pack"
        original_event.mkdir()
        (original_event / "Programme.txt").write_text("Doors open at six.\n")
        event_initial = contents(original_event)
        event = base / "Working event pack"
        shutil.copytree(original_event, event)
        command(event, "init")
        start = command(event, "record").splitlines()[0].split()[-1]
        command(event, "branch", "Later doors")
        (event / "Programme.txt").write_text("Doors open at seven.\n")
        command(event, "record")
        command(event, "switch", "main")
        (event / "Programme.txt").write_text("Doors open at five.\n")
        command(event, "record")
        command(event, "merge", "Later doors")
        output = command(event, "retention", "--id", start, "--storage")
        assert 'merge.json: review' in output and 'merge-candidates/' in output
        command(event, "resolve", "--only", "Programme.txt", "--use", "source")
        command(event, "merge", "--complete")
        output = command(event, "retention")
        main_reason = next(line.split()[0] for line in output.splitlines() if 'Active branch history: "main"' in line)
        assert '4 known IDs' in command(event, "retention", "--reason", main_reason)
        command(event, "copy", "--id", start, "--to", "../Original event retrieved", old=True)
        assert contents(base / "Original event retrieved") == event_initial
        assert contents(original_event) == event_initial
        report["observations"] = {"every_retention_inspection_preserved_work_and_management": True,
            "overlapping_aliases_branches_and_removed_ancestry_visible": True,
            "name_reuse_did_not_retarget_removed_reason": True, "recovery_scope_fixed_and_named": True,
            "damaged_version_kept_reasons_and_intact_versions_readable": True,
            "surviving_name_verified_contents_after_capture_ref_loss": True,
            "pending_merge_observed_without_cleanup": True, "both_merge_parent_lines_inspected": True,
            "storage_measurement_separated_from_reclaimable_space": True,
            "preceding_client_record_copy_succeeded": True, "independent_originals_and_copies_verified": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest
                                      for p, digest in report["source_sha256"].items())
    assert report["sources_unchanged"]
    output_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
