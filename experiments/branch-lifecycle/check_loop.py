"""Run inside make dev: ordinary branch lifecycle and actual preceding-client compatibility."""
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
OLDER = "2ea70e8acff0b392b38d46d6af652de5556346e4"


def inventory(root, management=False):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if management or ".git" not in p.relative_to(root).parts}


def run(output):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-branch-lifecycle-") as temporary:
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
        (original / "Research").mkdir(parents=True)
        (original / "Opening.txt").write_text("The ferry joined two villages.\n")
        (original / "Research/Sources.txt").write_text("Archive notes.\n")
        (original / "Previews").mkdir()
        (original / "Previews/Layout.bin").write_bytes(b"excluded preview\0\xff")
        initial = inventory(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["current_identity"] = json.loads(command(book, "--diagnostics"))
        report["older_identity"] = json.loads(command(book, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development"
        assert report["current_identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        command(book, "exclude", "Previews", old=True)
        first = command(book, "record", old=True).splitlines()[0].split()[-1]
        command(book, "name", "First draft", "--id", first)
        (book / "Opening.txt").write_text("A century of crossings joined the villages.\n")
        second = command(book, "record").splitlines()[0].split()[-1]
        (book / "Research/Sources.txt").write_text("Unfinished research for the next chapter.\n")
        work = inventory(book)
        before = inventory(book, management=True)
        command(book, "branch", "Earlier direction", "--from", "First draft", "--preview")
        command(book, "branch", "Earlier direction", "--from", "First draft", success=False)
        assert inventory(book, management=True) == before
        command(book, "branch", "Consider later", "--from", "First draft", "--stay")
        assert inventory(book) == work
        command(book, "branch", "Earlier direction", "--from", "First draft", "--leave-work")
        receipt = json.loads((book / ".git/pvm/restore.json").read_text())
        command(book, "copy", "--id", receipt["protection"], "--to", "../Unfinished research")
        covered_work = {p:v for p,v in work.items() if not p.startswith("Previews")}
        assert inventory(base / "Unfinished research") == covered_work
        before = inventory(book)
        command(book, "branch", "--rename", "Earlier direction", "--to", "Essay direction")
        assert inventory(book) == before
        (book / "Opening.txt").write_text("An essay opens with the ferryman.\n")
        middle = command(book, "record", "--description", "Essay opening").splitlines()[0].split()[-1]
        middle_files = {p:v for p,v in inventory(book).items() if not p.startswith("Previews")}
        (book / "Opening.txt").write_text("An essay opens with the retired ferryman.\n")
        tip = command(book, "record", "--only", "Opening.txt").splitlines()[0].split()[-1]
        tip_files = {p:v for p,v in inventory(book).items() if not p.startswith("Previews")}
        command(book, "name", "Essay draft", "--from", "Essay direction")
        command(book, "branch", "--remove", "Essay direction", success=False)
        command(book, "switch", "main")
        command(book, "branch", "--rename", "Consider later", "--to", "Future possibility")
        command(book, "branch", "--remove", "Future possibility")
        before = inventory(book, management=True)
        command(book, "branch", "--remove", "Essay direction", "--preview")
        assert inventory(book, management=True) == before
        command(book, "branch", "--remove", "Essay direction")
        command(book, "branch", "Essay direction", "--stay")
        history_output = command(book, "history", "--all")
        assert middle in history_output and tip in history_output and 'Retained after branch removal: "Essay direction"' in history_output
        command(book, "branch", "Revived essay", "--from", "Essay draft", "--stay")
        # Existing storage/receipts remain readable and writable by actual previous PVM.
        command(book, "branch", old=True)
        command(book, "copy", "--id", middle, "--to", "../Older client intermediate", old=True)
        assert inventory(base / "Older client intermediate") == middle_files
        command(book, "switch", "Revived essay", old=True)
        assert {p:v for p,v in inventory(book).items() if not p.startswith("Previews")} == tip_files
        (book / "Research/Sources.txt").write_text("A source added with the preceding client.\n")
        old_written = command(book, "record", old=True).splitlines()[0].split()[-1]
        command(book, "switch", "main", old=True)
        command(book, "branch", "--remove", "Revived essay")
        subprocess.run(["git", "reflog", "expire", "--expire=now", "--all"], cwd=book, check=True, capture_output=True)
        subprocess.run(["git", "gc", "--prune=now"], cwd=book, check=True, capture_output=True)
        command(book, "copy", "--id", middle, "--to", "../Retained intermediate")
        command(book, "copy", "--from", "Essay draft", "--to", "../Named removed draft")
        assert inventory(base / "Retained intermediate") == middle_files
        assert inventory(base / "Named removed draft") == tip_files
        assert old_written in command(book, "history", "--all")
        assert (book / "Previews/Layout.bin").read_bytes() == b"excluded preview\0\xff"
        assert inventory(original) == initial
        # Initial branch rename is a reference transaction, not a new project format.
        pack = base / "Event pack"
        pack.mkdir()
        (pack / "Programme.txt").write_text("Doors open at seven.\n")
        command(pack, "init")
        command(pack, "record")
        # Interrupt after the new current reference is published, before retiring the old one.
        inject = """from pathlib import Path
import sys
from pvm import branches
root=Path(sys.argv[1]); transaction=branches.transaction
def interrupt(*args):
    transaction(*args)
    raise OSError('injected after reference publication')
branches.transaction=interrupt
try:
    branches.mutate(root,'rename','main','Programme')
except OSError:
    pass
else:
    raise AssertionError('interruption did not occur')
"""
        subprocess.run([sys.executable, "-c", inject, str(pack)], cwd=CHECKOUT, check=True, capture_output=True)
        before = inventory(pack, management=True)
        command(pack, "record", old=True, success=False)
        assert inventory(pack, management=True) == before
        command(pack, "branch")
        command(pack, "branch", "--rename", "main", "--to", "Programme")
        command(pack, "branch", old=True)
        (pack / "Programme.txt").write_text("Doors open at six thirty.\n")
        command(pack, "record", old=True)
        command(pack, "branch", "Short programme", "--stay", old=True)
        command(pack, "branch", "--rename", "Short programme", "--to", "Short PROGRAMME")
        command(pack, "branch", "--remove", "Short PROGRAMME")
        command(pack, "status", old=True)
        assert json.loads((pack / ".git/pvm/project.json").read_text())["format"] == 2
        report["observations"] = {"preview_and_blocked_entry_unchanged": True,
            "stay_preserved_unfinished_work": True, "earlier_named_entry_protected_covered_work": True,
            "current_and_inactive_renames_kept_positions": True, "removal_did_not_release_intermediate_development": True,
            "historical_names_did_not_retarget_on_reuse": True, "named_removed_state_retrieved": True,
            "preceding_client_read_wrote_and_switched": True, "retention_survived_pruning": True,
            "excluded_working_contents_preserved": True, "original_source_unchanged": True,
            "recorded_initial_branch_rename_readable_by_previous_client": True,
            "previous_writer_refused_during_interrupted_rename": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest
                                      for p, digest in report["source_sha256"].items())
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
