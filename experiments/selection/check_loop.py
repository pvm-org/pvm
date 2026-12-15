"""Run inside make dev: selective ordinary usage and actual previous-client compatibility."""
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
OLDER = "6c67ff02379c0efb88093720ca14fa3960816612"


def inventory(root, management=False):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if management or ".git" not in p.relative_to(root).parts}


def run(output):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-selected-usage-") as temporary:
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
            result = subprocess.run([old_command if old else "pvm", *args], cwd=root, capture_output=True, text=True)
            stdout, stderr = [s.replace(str(base), "<fixture>") for s in (result.stdout, result.stderr)]
            print(f"\n[{root.name}; {'older' if old else 'development'}] $ pvm {shlex.join(args)}\n{stdout}{stderr}", flush=True)
            report["commands"].append({"project": root.name, "implementation": "older" if old else "current",
                                       "args": args, "exit": result.returncode, "stdout": stdout, "stderr": stderr})
            assert (result.returncode == 0) == success, stdout + stderr
            return stdout + stderr

        original = base / "Original booklet"
        (original / "Chapters").mkdir(parents=True)
        (original / "Chapters/Opening.txt").write_text("A ferry linked the villages.\n")
        (original / "Chapters/Old caption.txt").write_text("Provisional caption.\n")
        (original / "Research.csv").write_text("Speaker,Memory\nMira,Winter crossing\n")
        (original / "Credits.txt").write_text("Local archive.\n")
        source = inventory(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["current_identity"] = json.loads(command(book, "--diagnostics"))
        report["older_identity"] = json.loads(command(book, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development"
        assert report["current_identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        command(book, "record", "--description", "First complete draft", old=True)
        command(book, "name", "First draft", "--from", "main")
        (book / "Chapters/Opening.txt").write_text("Two villages shared a ferry.\n")
        (book / "Chapters/Old caption.txt").unlink()
        (book / "Chapters/Map.bin").write_bytes(bytes(range(256)))
        (book / "Research.csv").write_text("Speaker,Memory\nMira,Check winter date\n")
        (book / "Interview questions.txt").write_text("Ask about the ice.\n")
        (book / "Credits.txt").unlink()
        unfinished = inventory(book)
        before = inventory(book, management=True)
        command(book / "Chapters", "compare", "--only", "Chapters")
        assert inventory(book, management=True) == before
        result = command(book / "Chapters", "record", "--only", "Chapters", "--description", "Opening and map ready")
        selected = result.splitlines()[0].split()[-1]
        remaining = result.split("Remaining unrecorded work (checked now):")[1]
        assert all(path in remaining for path in ("Research.csv", "Interview questions.txt", "Credits.txt"))
        assert "Opening.txt" not in remaining
        assert inventory(book) == unfinished
        expected = {p: v for p, v in source.items() if p != "Chapters" and not p.startswith("Chapters/")}
        expected.update({p: v for p, v in unfinished.items() if p == "Chapters" or p.startswith("Chapters/")})
        command(book, "name", "Opening ready", "--from", "main")
        command(book, "show", "--from", "Opening ready", old=True)
        command(book, "copy", "--from", "Opening ready", "--to", "../Ready copy", old=True)
        assert inventory(base / "Ready copy") == expected
        command(book, "status", old=True)
        assert json.loads((book / ".git/pvm/project.json").read_text())["format"] == 3
        command(book, "branch", "Interview revision")
        assert inventory(book) == unfinished
        command(book, "record", "--only", "Research.csv", "--only", "Interview questions.txt", "--description", "Interview follow-up")
        command(book, "switch", "main", success=False)
        command(book, "switch", "main", "--leave-work")
        assert inventory(book) == expected
        command(book, "merge", "Interview revision")
        command(book, "compare", "--only", "Research.csv")
        command(book, "merge", "--complete")
        combined = dict(expected, **{p: unfinished[p] for p in ("Research.csv", "Interview questions.txt")})
        assert inventory(book) == combined  # Unrecorded credits deletion was not merged.
        (book / "Chapters/Opening.txt").write_text("Another unfinished opening.\n")
        (book / "Research.csv").write_text("Unfinished new interview.\n")
        before_restore = inventory(book)
        result = command(book, "restore", "--from", "Opening ready", "--only", "Chapters", old=True)
        recovery = next(line.split()[2] for line in result.splitlines() if line.startswith("Recovery version:"))
        command(book, "copy", "--id", recovery, "--to", "../Protected session")
        assert inventory(base / "Protected session") == before_restore
        assert inventory(book)["Research.csv"] == before_restore["Research.csv"]
        command(book, "record", "--only", "Chapters")  # No selected difference, even with unrelated edits.
        current_work = inventory(book)
        command(book, "record", "--description", "Keep the remaining session", old=True)
        command(book, "copy", "--from", "main", "--to", "../Whole session")
        assert inventory(base / "Whole session") == current_work
        command(book, "copy", "--from", "Opening ready", "--to", "../Still fixed")
        assert inventory(base / "Still fixed") == expected
        assert inventory(original) == source

        # First recording: only the finished handout, with enough folders to contain it.
        pack = base / "Event pack"
        (pack / "Handouts").mkdir(parents=True)
        (pack / "Handouts/Welcome.txt").write_text("Welcome to the archive afternoon.\n")
        (pack / "Handouts/Unfinished programme.txt").write_text("Speakers TBD.\n")
        (pack / "Budget.csv").write_text("Item,Amount\nRoom,TBD\n")
        command(pack, "init")
        marker = (pack / ".git/pvm/project.json").read_bytes()
        command(pack, "compare", "--only", "Handouts/Welcome.txt")
        command(pack, "record", "--only", "Handouts/Welcome.txt")
        command(pack, "copy", "--from", "main", "--to", "../Welcome copy", old=True)
        assert inventory(base / "Welcome copy") == {p: v for p, v in inventory(pack).items() if p in ("Handouts", "Handouts/Welcome.txt")}
        assert (pack / ".git/pvm/project.json").read_bytes() == marker

        # The preceding client completes a fixed selective receipt, without recapturing later work.
        (pack / "Handouts/Welcome.txt").write_text("Doors open at noon.\n")
        injection = '''from pathlib import Path
from unittest import mock
from pvm import core
with mock.patch.object(core, "finish_record", side_effect=core.Error("injected interruption before publication")):
    try:
        core.record(Path.cwd(), paths=["Handouts/Welcome.txt"])
    except core.Error as error:
        print(error)
'''
        subprocess.run([sys.executable, "-c", injection], cwd=pack, check=True)
        fixed = json.loads((pack / ".git/pvm/record.json").read_text())["new"]
        (pack / "Handouts/Welcome.txt").write_text("Later unfinished welcome.\n")
        later = inventory(pack)
        assert fixed in command(pack, "record", old=True)
        command(pack, "copy", "--id", fixed, "--to", "../Fixed capture", old=True)
        assert (base / "Fixed capture/Handouts/Welcome.txt").read_text() == "Doors open at noon.\n"
        assert not (base / "Fixed capture/Budget.csv").exists()
        assert inventory(pack) == later
        command(pack, "history")
        command(pack, "status")
        report["observations"] = {
            "selection_preview_wrote_nothing": True, "root_relative_folder_selection_from_subfolder": True,
            "selected_modification_addition_and_deletion_recorded": True,
            "unselected_modification_addition_and_deletion_inherited": True,
            "recording_left_working_files_unchanged": True, "remaining_work_reported": True,
            "original_independent_copy_unchanged": True, "names_keep_complete_fixed_state": True,
            "branch_creation_keeps_work_and_switch_requires_protection": True,
            "merge_uses_only_recorded_changes": True, "restoration_protected_whole_unfinished_state": True,
            "initial_nested_selection_has_only_required_parent_folders": True,
            "actual_previous_client_inspects_copies_restores_and_records": True,
            "previous_client_completes_fixed_selective_receipt_without_recapture": True,
            "no_format_promotion_for_selective_recording": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest
                                      for p, digest in report["source_sha256"].items())
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
