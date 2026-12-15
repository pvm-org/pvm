"""Check an actual older reader against interrupted restoration, in disposable folders."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


CHECKOUT = Path(__file__).resolve().parents[2]
OLDER_REVISION = "3623cfa4ea726d6dc690f62b2c4dee8857802a73"


def run():
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "older_source_revision": OLDER_REVISION,
              "commands": []}
    with tempfile.TemporaryDirectory(prefix="pvm-restore-compat-") as temporary:
        base = Path(temporary).resolve()
        older = base / "older source"
        files = ["pyproject.toml", "uv.lock"] + subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", OLDER_REVISION, "--", "pvm"], cwd=CHECKOUT, text=True).splitlines()
        for name in files:
            target = older / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(subprocess.check_output(["git", "show", OLDER_REVISION + ":" + name], cwd=CHECKOUT))
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(older / ".venv"), UV_PYTHON=sys._base_executable)
        env.pop("VIRTUAL_ENV", None)
        subprocess.run(["uv", "sync", "--project", str(older)], env=env, check=True, stdout=sys.stderr)
        project = base / "Book"
        project.mkdir()
        executables = {"older": older / ".venv/bin/pvm", "current": CHECKOUT / ".venv/bin/pvm"}

        def command(context, *args, success=True):
            result = subprocess.run([str(executables[context]), *args], cwd=project, capture_output=True, text=True)
            report["commands"].append({"implementation": context, "args": args, "exit": result.returncode,
                                       "stdout": result.stdout.replace(str(base), "<fixture>"),
                                       "stderr": result.stderr.replace(str(base), "<fixture>")})
            assert (result.returncode == 0) == success, result.stdout + result.stderr
            return result.stdout + result.stderr

        report["older_identity"] = json.loads(command("older", "--diagnostics"))
        report["current_identity"] = json.loads(command("current", "--diagnostics"))
        command("older", "init")
        (project / "chapter.txt").write_bytes(b"Earlier\r\n")
        first = command("older", "record").splitlines()[0].split()[-1]
        (project / "chapter.txt").write_bytes(b"Latest recorded\n")
        latest = command("older", "record").splitlines()[0].split()[-1]
        (project / "chapter.txt").write_bytes(b"Unfinished working contents\n")
        (project / "notes.txt").write_bytes(b"New unrecorded notes\n")
        index = (project / ".git/index").read_bytes()
        kill = '''
import os, signal, sys
from pathlib import Path
from pvm import restoration
root = Path(sys.argv[1])
replace = os.replace
def interrupt(source, target):
    replace(source, target)
    if root in Path(target).parents and root / '.git' not in Path(target).parents:
        os.kill(os.getpid(), signal.SIGKILL)
os.replace = interrupt
restoration.restore(root, sys.argv[2])
'''
        child = subprocess.run([sys.executable, "-c", kill, str(project), first], cwd=CHECKOUT, capture_output=True)
        assert child.returncode == -signal.SIGKILL, child.stderr
        receipt = json.loads((project / ".git/pvm/restore.json").read_text())
        recovery = receipt["protection"]
        partial = {p.name: p.read_bytes() for p in project.iterdir() if p.is_file()}
        assert "index.lock" in command("older", "record", success=False)
        assert "index.lock" in command("older", "status", success=False)
        assert (project / ".git/index").read_bytes() == index
        assert {p.name: p.read_bytes() for p in project.iterdir() if p.is_file()} == partial
        command("older", "copy", "--id", latest, "--all", "--to", "../Older development copy")
        assert "unknown scope" in command("older", "show", "--id", recovery, success=False)
        command("current", "copy", "--id", recovery, "--all", "--to", "../Protected contents")
        assert (base / "Protected contents/chapter.txt").read_bytes() == b"Unfinished working contents\n"
        assert (base / "Protected contents/notes.txt").read_bytes() == b"New unrecorded notes\n"
        command("current", "restore", "--continue")
        assert (project / "chapter.txt").read_bytes() == b"Earlier\r\n"
        assert not (project / "notes.txt").exists()
        assert (project / ".git/index").read_bytes() == index
        command("older", "status")
        recorded = command("older", "record").splitlines()[0].split()[-1]
        assert recorded in command("current", "history")
        assert recovery in command("current", "history", "--all")
        report["observations"] = {"killed_after_working_write": True, "older_mutation_refused_while_pending": True,
                                  "older_development_copy_available": True, "older_recovery_scope_refused": True,
                                  "original_work_retrieved": True, "continuation_preserved_index": True,
                                  "older_record_after_completion_readable_by_current": True,
                                  "storage_marker": json.loads((project / ".git/pvm/project.json").read_text())}
    report["fixtures_removed"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
