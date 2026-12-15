"""Run inside make dev: ordinary coverage use and actual preceding-client refusal."""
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
OLDER = "186a1500b5ae69ed352e52674a617ca8a63e2210"


def inventory(root, management=False):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if management or ".git" not in p.relative_to(root).parts}


def run(output):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER,
              "selected_command": shutil.which("pvm"), "commands": [],
              "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-coverage-usage-") as temporary:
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
        (original / "Opening.txt").write_text("Two villages shared a ferry.\n")
        (original / "Research/Private interview.txt").write_text("Earlier interview notes.\n")
        (original / "Research/Sources.txt").write_text("Public archive sources.\n")
        source = inventory(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["current_identity"] = json.loads(command(book, "--diagnostics"))
        report["older_identity"] = json.loads(command(book, "--diagnostics", old=True))
        assert report["current_identity"]["context"] == "development" and report["current_identity"]["checkout"] == str(CHECKOUT)
        command(book, "init", old=True)
        first = command(book, "record", old=True).splitlines()[0].split()[-1]
        command(book, "name", "Original wording", "--from", "main", old=True)
        before = inventory(book, management=True)
        command(book, "exclude", "Research", "--preview")
        command(book, "coverage", "--only", "Research")
        assert inventory(book, management=True) == before
        command(book, "include", "Research/Sources.txt")
        command(book, "exclude", "Research")
        protected = inventory(book, management=True)
        for args in (("init",), ("record",), ("record", "--only", "Research"), ("switch", "main"),
                     ("restore", "--id", first, "--all"), ("name", "Old client", "--id", first),
                     ("copy", "--id", first, "--to", "../Old client copy")):
            assert "Unsupported PVM project format" in command(book, *args, old=True, success=False)
            assert inventory(book, management=True) == protected
        (book / "Research/Private interview.txt").write_text("New confidential interview; keep in working folder only.\n")
        (book / "Opening.txt").write_text("A ferry connected the villages for a century.\n")
        working = inventory(book)
        command(book / "Research", "coverage", "--only", "Research")
        command(book, "compare", "--only", "Opening.txt")
        inherited = command(book, "record", "--only", "Opening.txt").splitlines()[0].split()[-1]
        command(book, "copy", "--id", inherited, "--to", "../Inherited research")
        assert (base / "Inherited research/Research/Private interview.txt").read_text() == "Earlier interview notes.\n"
        assert inventory(book) == working
        command(book, "status")
        omitted = command(book, "record", "--only", "Research").splitlines()[0].split()[-1]
        command(book, "name", "Public draft", "--from", "main")
        command(book, "show", "--from", "Public draft", "--only", "Research/Private interview.txt")
        command(book, "copy", "--from", "Public draft", "--to", "../Public copy")
        expected = dict(working)
        del expected["Research/Private interview.txt"]
        assert inventory(base / "Public copy") == expected
        command(book, "copy", "--from", "Original wording", "--to", "../Earlier retained")
        assert inventory(base / "Earlier retained") == source
        (book / "Opening.txt").write_text("Unfinished opening after exclusions.\n")
        before_restore = inventory(book)
        command(book, "restore", "--from", "Original wording", "--all", success=False)
        assert inventory(book) == before_restore
        result = command(book, "restore", "--from", "Original wording", "--only", "Opening.txt")
        recovery = next(line.split()[2] for line in result.splitlines() if line.startswith("Recovery version:"))
        command(book, "copy", "--id", recovery, "--to", "../Covered session")
        del before_restore["Research/Private interview.txt"]
        assert inventory(base / "Covered session") == before_restore
        assert inventory(book)["Research/Private interview.txt"] == working["Research/Private interview.txt"]
        command(book, "record")
        command(book, "branch", "Short opening")
        (book / "Opening.txt").write_text("The ferry came first.\n")
        command(book, "record")
        command(book, "switch", "main")
        command(book, "merge", "Short opening")
        command(book, "exclude", "Opening.txt", success=False)
        command(book, "merge", "--complete")
        assert inventory(book)["Research/Private interview.txt"] == working["Research/Private interview.txt"]
        command(book, "include", "Research/Private interview.txt")
        before = inventory(book)
        assert "not permission to delete" in command(book, "restore", "--id", omitted, "--all", success=False)
        assert inventory(book) == before
        command(book, "record", "--only", "Research/Private interview.txt")
        command(book, "copy", "--from", "main", "--to", "../Reincluded session")
        assert inventory(base / "Reincluded session") == inventory(book)
        assert inventory(original) == source

        # First-use scope, future files, exact inheritance, and folder exceptions.
        pack = base / "Event pack"
        (pack / "Exports").mkdir(parents=True)
        (pack / "Invitation.txt").write_text("Saturday archive afternoon.\n")
        (pack / "Exports/Preview.bin").write_bytes(bytes(range(256)))
        (pack / "Exports/Handout.txt").write_text("Visitor handout.\n")
        command(pack, "init")
        command(pack, "coverage")
        command(pack, "exclude", "Exports")
        command(pack, "include", "Exports/Handout.txt")
        command(pack, "exclude", "Future previews")
        command(pack, "record")
        (pack / "Future previews").mkdir()
        (pack / "Future previews/New.bin").write_bytes(b"new excluded preview")
        assert "No included changes" in command(pack, "record")
        command(pack, "coverage", "--inherit", "Exports", "--preview")
        command(pack, "coverage", "--inherit", "Exports")
        command(pack, "compare")
        command(pack, "record")
        command(pack, "copy", "--from", "main", "--to", "../Event copy")
        expected = {p: v for p, v in inventory(pack).items() if not p.startswith("Future previews")}
        assert inventory(base / "Event copy") == expected
        # PVM kept all ordinary working contents in place.
        assert (pack / "Future previews/New.bin").read_bytes() == b"new excluded preview"
        report["observations"] = {"preview_and_inspection_read_only": True, "previous_client_refused_before_mutation": True,
            "selective_recording_inherited_earlier_excluded_contents": True, "omission_recording_kept_working_bytes": True,
            "fixed_names_and_earlier_contents_remain_retrievable": True, "recovery_omitted_excluded_bytes": True,
            "switch_and_merge_preserved_excluded_work": True, "pending_policy_change_refused": True,
            "historical_omission_not_treated_as_deletion": True, "reinclusion_captured_only_after_recording": True,
            "prospective_exclusions_and_included_exceptions_worked": True, "exact_inheritance_kept_descendant_rule": True,
            "original_source_unchanged": True}
    report["fixtures_removed"] = True
    report["sources_unchanged"] = all(hashlib.sha256((CHECKOUT / p).read_bytes()).hexdigest() == digest
                                      for p, digest in report["source_sha256"].items())
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI commands; fixtures removed. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())
