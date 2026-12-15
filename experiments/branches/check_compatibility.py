"""Exercise legacy captures and safe older-reader refusal after enabling branches."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
REVISIONS = {"restoration": "62d40feff270712f4c627ff3807ad858d1d8c2c8",
             "first_loop": "3623cfa4ea726d6dc690f62b2c4dee8857802a73"}


def inventory(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def run():
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_revisions": REVISIONS, "commands": []}
    with tempfile.TemporaryDirectory(prefix="pvm-branch-compat-") as temporary:
        base = Path(temporary).resolve()
        commands = {"current": CHECKOUT / ".venv/bin/pvm"}
        for label, revision in REVISIONS.items():
            source = base / label
            files = ["pyproject.toml", "uv.lock"] + subprocess.check_output(
                ["git", "ls-tree", "-r", "--name-only", revision, "--", "pvm"], cwd=CHECKOUT, text=True).splitlines()
            for name in files:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(["git", "show", revision + ":" + name], cwd=CHECKOUT))
            env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(source / ".venv"), UV_PYTHON=sys._base_executable)
            env.pop("VIRTUAL_ENV", None)
            subprocess.run(["uv", "sync", "--project", str(source)], env=env, check=True, stdout=sys.stderr)
            commands[label] = source / ".venv/bin/pvm"
        project = base / "Book"
        project.mkdir()

        def command(label, *args, success=True):
            result = subprocess.run([str(commands[label]), *args], cwd=project, capture_output=True, text=True)
            report["commands"].append({"implementation": label, "args": args, "exit": result.returncode,
                                       "stdout": result.stdout.replace(str(base), "<fixture>"),
                                       "stderr": result.stderr.replace(str(base), "<fixture>")})
            assert (result.returncode == 0) == success, result.stdout + result.stderr
            return result.stdout + result.stderr

        report["identities"] = {label: json.loads(command(label, "--diagnostics")) for label in commands}
        command("restoration", "init")
        (project / "draft.txt").write_bytes(b"Earlier\r\n")
        first = command("restoration", "record").splitlines()[0].split()[-1]
        (project / "draft.txt").write_bytes(b"Recorded revision\n")
        second = command("restoration", "record").splitlines()[0].split()[-1]
        (project / "draft.txt").write_bytes(b"Legacy unfinished work\n")
        restored = command("restoration", "restore", "--id", first, "--all")
        recovery = next(line.split()[2] for line in restored.splitlines() if line.startswith("Recovery version:"))
        command("current", "show", "--id", recovery)
        command("first_loop", "show", "--id", second)
        command("current", "branch", "Alternative ending", "--stay")
        after_promotion = inventory(project)
        for label in REVISIONS:
            for args in (("init",), ("status",), ("record",), ("history",), ("show", "--id", first),
                         ("copy", "--id", recovery, "--all", "--to", "../Must not exist")):
                assert "Unsupported PVM project format" in command(label, *args, success=False)
                assert inventory(project) == after_promotion
        assert not (base / "Must not exist").exists()
        command("current", "copy", "--id", recovery, "--all", "--to", "../Legacy recovery")
        assert (base / "Legacy recovery/draft.txt").read_bytes() == b"Legacy unfinished work\n"
        command("current", "switch", "Alternative ending", "--leave-work")
        (project / "draft.txt").write_bytes(b"Alternative recorded\n")
        alternative = command("current", "record").splitlines()[0].split()[-1]
        command("current", "switch", "main")
        assert (project / "draft.txt").read_bytes() == b"Recorded revision\n"
        assert alternative not in command("current", "history")
        assert subprocess.check_output(["git", "show", "HEAD:draft.txt"], cwd=project) == b"Recorded revision\n"
        command("current", "restore", "--id", recovery, "--all")
        assert (project / "draft.txt").read_bytes() == b"Legacy unfinished work\n"
        report["observations"] = {"legacy_development_and_recovery_readable": True,
                                  "first_creation_promoted_marker_to_2": json.loads((project / ".git/pvm/project.json").read_text())["format"] == 2,
                                  "both_older_readers_refused_without_mutation": True,
                                  "git_native_recorded_bytes_readable": True,
                                  "branches_developed_independently": True,
                                  "legacy_recovery_restored_after_branch_switching": True}
    report["fixtures_removed"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
