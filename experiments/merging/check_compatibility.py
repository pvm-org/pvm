"""Exercise the actual previous branch implementation around a current pending merge."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
OLDER = "e2723811d1183f716c29fe38540c4b265bbbab0f"


def inventory(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def run():
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revision": OLDER, "commands": []}
    with tempfile.TemporaryDirectory(prefix="pvm-merge-compat-") as temporary:
        base = Path(temporary).resolve()
        older = base / "Older branch implementation"
        files = ["pyproject.toml", "uv.lock"] + subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", OLDER, "--", "pvm"], cwd=CHECKOUT, text=True).splitlines()
        for name in files:
            path = older / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.check_output(["git", "show", OLDER + ":" + name], cwd=CHECKOUT))
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(older / ".venv"), UV_PYTHON=sys._base_executable)
        env.pop("VIRTUAL_ENV", None)
        subprocess.run(["uv", "sync", "--project", str(older)], env=env, check=True, stdout=sys.stderr)
        project = base / "Book"
        project.mkdir()
        commands = {"older": older / ".venv/bin/pvm", "current": CHECKOUT / ".venv/bin/pvm"}

        def command(label, *args, success=True):
            result = subprocess.run([str(commands[label]), *args], cwd=project, capture_output=True, text=True)
            report["commands"].append({"implementation": label, "args": args, "exit": result.returncode,
                                       "stdout": result.stdout.replace(str(base), "<fixture>"),
                                       "stderr": result.stderr.replace(str(base), "<fixture>")})
            assert (result.returncode == 0) == success, result.stdout + result.stderr
            return result.stdout + result.stderr

        report["identities"] = {label: json.loads(command(label, "--diagnostics")) for label in commands}
        command("older", "init")
        (project / "draft.txt").write_bytes(b"Starting draft\r\n")
        first = command("older", "record").splitlines()[0].split()[-1]
        command("older", "branch", "Alternative")
        (project / "draft.txt").write_bytes(b"Alternative draft\n")
        source = command("older", "record").splitlines()[0].split()[-1]
        command("older", "switch", "main")
        (project / "draft.txt").write_bytes(b"Receiving draft\n")
        receiving = command("older", "record").splitlines()[0].split()[-1]
        (project / "draft.txt").write_bytes(b"Unfinished before merging\n")
        output = command("current", "merge", "Alternative", "--leave-work")
        recovery = next(line.split()[2] for line in output.splitlines() if line.startswith("Recovery version:"))
        before = inventory(project)
        for args in (("record",), ("branch", "Blocked"), ("switch", "Alternative", "--leave-work"),
                     ("restore", "--id", first, "--all")):
            assert "lock" in command("older", *args, success=False)
            assert inventory(project) == before
        command("older", "history")
        command("older", "show", "--id", source)
        command("older", "copy", "--id", receiving, "--all", "--to", "../Old receiving copy")
        assert (base / "Old receiving copy/draft.txt").read_bytes() == b"Receiving draft\n"
        assert inventory(project) == before
        assert "scope is unknown" in command("older", "show", "--id", recovery, success=False)
        command("current", "copy", "--id", recovery, "--all", "--to", "../Original unfinished work")
        assert (base / "Original unfinished work/draft.txt").read_bytes() == b"Unfinished before merging\n"
        command("current", "resolve", "--only", "draft.txt", "--use", "source")
        output = command("current", "merge", "--complete")
        merged = next(line.split()[2] for line in output.splitlines() if line.startswith("Completed version:"))
        assert merged in command("older", "history")
        command("older", "show", "--id", merged)
        parents = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", merged], cwd=project, text=True).split()[1:]
        assert parents == [receiving, source]
        (project / "draft.txt").write_bytes(b"Ordinary work after completed merge\n")
        recorded = command("older", "record").splitlines()[0].split()[-1]
        assert recorded in command("current", "history")
        command("current", "status")
        report["observations"] = {"older_mutations_blocked_by_existing_guard": True,
                                  "older_development_inspection_available": True,
                                  "older_unknown_recovery_purpose_refused": True,
                                  "original_unfinished_work_retrieved": True,
                                  "older_reader_understands_completed_development": True,
                                  "both_parents_are_git_visible": True,
                                  "older_post_merge_record_readable_by_current": True,
                                  "project_format_unchanged": json.loads((project / ".git/pvm/project.json").read_text())["format"] == 2}
    report["fixtures_removed"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
