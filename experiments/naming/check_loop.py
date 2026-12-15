"""Run inside make dev: named ordinary usage and an actual prior-reader format check."""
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
OLDER = "127f8f12ff8a2ef061102f9e9753563e66e79452"


def inventory(root, management=False):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if management or ".git" not in p.relative_to(root).parts}


def run(output):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [], "observations": {},
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-named-usage-") as temporary:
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
        original.mkdir()
        (original / "Opening.txt").write_text("The ferry brought two villages together.\n")
        (original / "Research.csv").write_text("Speaker,Memory\nMira,The morning crossing\n")
        (original / "Photographs").mkdir()
        source_inventory = inventory(original)
        project = base / "Working booklet"
        shutil.copytree(original, project)
        report["current_identity"] = json.loads(command(project, "--diagnostics"))
        report["older_identity"] = json.loads(command(project, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development"
        assert report["current_identity"]["checkout"] == str(CHECKOUT)
        command(project, "init", old=True)
        first = command(project, "record", "--description", "Original wording", old=True).splitlines()[0].split()[-1]
        before_preview = inventory(project, management=True)
        command(project, "name", "Before shortening", "--from", "main", "--preview")
        assert inventory(project, management=True) == before_preview
        command(project, "name", "Before shortening", "--from", "main")
        assert json.loads((project / ".git/pvm/project.json").read_text())["format"] == 3
        protected = inventory(project, management=True)
        for args in (("init",), ("status",), ("record",), ("branch", "Before shortening"),
                     ("restore", "--id", first, "--all"), ("copy", "--id", first, "--to", "../Old copy")):
            assert "Unsupported PVM project format" in command(project, *args, old=True, success=False)
            assert inventory(project, management=True) == protected
        command(project, "name")
        (project / "Opening.txt").write_text("Two villages, one ferry.\n")
        second = command(project, "record", "--description", "Shorter opening").splitlines()[0].split()[-1]
        command(project, "name", "Proofreading copy", "--from", "main")
        command(project, "show", "--from", "Before shortening", "--only", "Opening.txt")
        command(project, "copy", "--from", "Before shortening", "--to", "../Earlier wording")
        assert inventory(base / "Earlier wording") == source_inventory
        (project / "Opening.txt").write_text("Unfinished opening idea\n")
        (project / "Research.csv").write_text("Speaker,Memory\nMira,Follow up about winter crossings\n")
        unfinished = inventory(project)
        command(project, "restore", "--from", "Before shortening", "--only", "Opening.txt", "--preview")
        assert inventory(project) == unfinished
        output_text = command(project, "restore", "--from", "Before shortening", "--only", "Opening.txt")
        recovery = next(line.split()[2] for line in output_text.splitlines() if line.startswith("Recovery version:"))
        assert inventory(project)["Opening.txt"] == source_inventory["Opening.txt"]
        assert inventory(project)["Research.csv"] == unfinished["Research.csv"]
        command(project, "name", "Unfinished session", "--id", recovery)
        command(project, "copy", "--from", "Unfinished session", "--to", "../Session copy")
        assert inventory(base / "Session copy") == unfinished
        before = inventory(project)
        command(project, "name", "--rename", "Before shortening", "--to", "Original wording")
        command(project, "name", "Before shortening", "--from", "Proofreading copy")
        command(project, "show", "--from", "Original wording", "--only", "Opening.txt")
        command(project, "name", "--remove", "Original wording")
        command(project, "show", "--from", "Original wording", success=False)
        command(project, "copy", "--id", first, "--to", "../Retained original")
        assert inventory(base / "Retained original") == source_inventory
        assert inventory(project) == before
        assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip() == second
        command(project, "name")
        command(project, "status")
        assert inventory(original) == source_inventory

        # Actual prior format-2 branch project, selected non-main, also promotes safely.
        branched = base / "Existing alternative"
        branched.mkdir()
        (branched / "Notes.txt").write_text("An existing branch project\n")
        command(branched, "init", old=True)
        command(branched, "record", old=True)
        command(branched, "branch", "Alternative", old=True)
        command(branched, "name", "Before revision", "--from", "Alternative")
        head = subprocess.check_output(["git", "symbolic-ref", "HEAD"], cwd=branched, text=True)
        assert "Unsupported PVM project format" in command(branched, "switch", "main", old=True, success=False)
        command(branched, "branch", "Another direction", "--stay")
        assert subprocess.check_output(["git", "symbolic-ref", "HEAD"], cwd=branched, text=True) == head
        assert json.loads((branched / ".git/pvm/project.json").read_text())["format"] == 3
        command(branched, "copy", "--from", "Before revision", "--to", "../Named alternative")
        assert inventory(base / "Named alternative") == inventory(branched)
        report["observations"] = {"preview_no_management_or_content_writes": True, "name_fixed_after_recording": True,
                                  "named_copy_exact": True, "selected_restore_preserved_research": True,
                                  "named_recovery_copy_exact": True, "rename_and_reuse_keep_fixed_identities": True,
                                  "removal_kept_original_retrievable_by_id": True, "original_source_copy_unchanged": True,
                                  "actual_prior_reader_refuses_named_projects": True,
                                  "formats_1_and_2_promoted_without_context_change": True,
                                  "later_branch_creation_did_not_downgrade_format": True}
    report["fixtures_removed"] = True
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} commands; fixtures removed. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
