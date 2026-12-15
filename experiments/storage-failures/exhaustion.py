"""Optional macOS APFS exhaustion experiment, confined to a new 128 MiB disk image.

Run from make dev: python experiments/storage-failures/exhaustion.py REPORT.json
Never mounts, fills, or reclaims an existing project/device. Does not test power loss.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pvm import core, restoration


def inventory(root):
    return {p.relative_to(root).as_posix():
            ["dir"] if p.is_dir() else ["file", hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)]
            for p in root.rglob("*") if ".git" not in p.relative_to(root).parts}


def run(output):
    report = {"kind": "actual APFS exhaustion; no process kill or power loss", "commands": [], "checks": [],
              "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((ROOT / "pvm").glob("*.py")), Path(__file__).resolve()]}}
    base = Path(tempfile.mkdtemp(prefix="pvm-exhaustion-")).resolve()
    image, mount = base / "bounded.sparseimage", base / "volume"
    mount.mkdir()
    attached = False
    report["fixture"] = str(base)
    def shell(args, cwd=base, ok=True):
        result = subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True)
        report["commands"].append({"argv": list(map(str, args)), "exit": result.returncode,
                                   "stdout": result.stdout.decode(errors="replace"), "stderr": result.stderr.decode(errors="replace")})
        if ok:
            assert result.returncode == 0, report["commands"][-1]
        return result
    def pvm(*args, ok=True):
        result = shell([sys.executable, ROOT / "bin/pvm", *args], cwd=project, ok=ok)
        if not ok:
            assert result.returncode != 0, "Exhausted operation unexpectedly succeeded"
            assert b"space" in result.stderr.lower(), result.stderr
        return result
    def check(label, condition):
        assert condition, label
        report["checks"].append(label)
    def fill():
        # Refuse to fill anything except our separately mounted, bounded filesystem.
        stat = os.statvfs(mount)
        assert mount.stat().st_dev != base.stat().st_dev
        assert 0 < stat.f_blocks * stat.f_frsize <= 160 * 1024**2
        filler = mount / "filler"
        count = 0
        failure = None
        with filler.open("wb", buffering=0) as stream:
            for size in (1024**2, 4096):
                while True:
                    assert count < 160 * 1024**2, "Fill bound exceeded"
                    try:
                        count += stream.write(b"x" * size)
                    except OSError as exc:
                        assert exc.errno == errno.ENOSPC
                        failure = exc.errno
                        break
            try:
                os.fsync(stream.fileno())
            except OSError as exc:
                assert exc.errno == errno.ENOSPC
                failure = exc.errno
        report.setdefault("fills", []).append({"written": count, "errno": failure,
                                               "available": os.statvfs(mount).f_bavail * stat.f_frsize})
        assert failure == errno.ENOSPC
        return filler
    try:
        assert sys.platform == "darwin", "This optional experiment requires macOS"
        assert shutil.disk_usage(base).free > 1024**3, "Insufficient host headroom for bounded image"
        shell(["hdiutil", "create", "-size", "128m", "-type", "SPARSE", "-fs", "APFS", "-volname", "PVM disposable", image])
        attached_result = shell(["hdiutil", "attach", "-nobrowse", "-mountpoint", mount, "-plist", image])
        attached = True
        report["attachment"] = plistlib.loads(attached_result.stdout)
        project = mount / "Book"
        project.mkdir()
        (project / "draft.bin").write_bytes(os.urandom(4 * 1024**2))
        (project / "notes.txt").write_bytes(b"Research\r\n")
        (project / "empty").mkdir()
        pvm("init")
        pvm("exclude", "scratch")
        first_contents = inventory(project)
        pvm("record", "--description", "Original scan")
        first = core.reference(project, core.CURRENT)
        (project / "draft.bin").write_bytes(os.urandom(4 * 1024**2))
        pvm("record", "--description", "New scan")
        (project / "scratch").write_bytes(b"Excluded private working bytes\0\xff")
        (project / "new.bin").write_bytes(os.urandom(4 * 1024**2))
        (project / "draft.bin").write_bytes(os.urandom(4 * 1024**2))
        before = inventory(project)
        refs = core.git(project, "show-ref").stdout
        filler = fill()
        pvm("record", ok=False)
        check("failed full-volume recording leaves refs and working/excluded contents unchanged",
              core.git(project, "show-ref").stdout == refs and inventory(project) == before)
        check("no prepared intent published on object-storage failure", not (project / ".git/pvm/record.json").exists())
        pvm("restore", "--id", first, "--only", "draft.bin", ok=False)
        check("exhausted recovery capture cannot authorize restoration",
              restoration.read_operation(project) is None and not (project / ".git/index.lock").exists()
              and core.git(project, "show-ref").stdout == refs and inventory(project) == before)
        pvm("copy", "--id", first, "--to", base / "original-while-full")
        check("original exactly retrievable while source volume is full", inventory(base / "original-while-full") == first_contents)
        filler.unlink()
        pvm("record", "--description", "New material after freeing space")
        captured = core.reference(project, core.CURRENT)
        pvm("copy", "--id", captured, "--to", base / "recorded")
        check("record restart captures exactly covered state", inventory(base / "recorded") == {p: v for p, v in before.items() if p != "scratch"})
        # Reserve before exhaustion: APFS may refuse even a shrinking truncate when full.
        reserve = mount / "metadata-reserve"
        with reserve.open("wb") as stream:
            stream.write(b"r" * 1024**2)
            stream.flush()
            os.fsync(stream.fileno())
        filler = fill()
        # Unlink the reserve to allow receipt/guard writes, less than the 4 MiB payload.
        reserve.unlink()
        pvm("restore", "--id", first, "--only", "draft.bin", ok=False)
        operation = restoration.read_operation(project)
        check("staging exhaustion leaves fixed active receipt and unchanged working/excluded contents",
              operation and operation["state"] == "active" and inventory(project) == before)
        check("clean restoration uses existing recorded protection", operation["protection"] == captured)
        staged = [p.stat().st_size for p in restoration.stage_path(project, operation).iterdir() if p.is_file()]
        report["failed_stage_file_sizes"] = staged
        check("exhaustion reached a staged payload file (possibly zero bytes)", bool(staged))
        pvm("copy", "--id", captured, "--to", base / "protected-while-full")
        check("protection exactly retrievable while staging is exhausted", inventory(base / "protected-while-full") == {p: v for p, v in before.items() if p != "scratch"})
        filler.unlink()
        (project / "draft.bin").write_bytes(b"Later edit after staging failure\n")
        (project / "notes.txt").write_bytes(b"Later unrelated notes\n")
        later = inventory(project)
        pvm("restore", "--continue")
        completed = restoration.read_operation(project)
        check("fresh-process continuation completes without branch advance", completed["state"] == "completed" and core.reference(project, core.CURRENT) == captured)
        pvm("copy", "--id", completed["recoveries"][-1], "--to", base / "later-recovery")
        check("later working edits exactly recoverable", inventory(base / "later-recovery") == {p: v for p, v in later.items() if p != "scratch"})
        expected = dict(later)
        expected["draft.bin"] = first_contents["draft.bin"]
        check("only selected contents restored; excluded and unrelated edits survive", inventory(project) == expected)
        pvm("status")
        report["success"] = True
    except BaseException as exc:
        report["success"] = False
        report["error"] = repr(exc)
        raise
    finally:
        if attached:
            result = shell(["hdiutil", "detach", mount], ok=False)
            if result.returncode == 0:
                attached = False
        if not attached:
            shutil.rmtree(base)
        report["fixtures_removed"] = not base.exists()
        if attached:
            report["success"] = False
            report["cleanup_error"] = "Could not detach disposable image; fixture left intact"
        output.write_text(json.dumps(report, indent=2) + "\n")
        if attached:
            raise RuntimeError("Disposable image remains attached at " + str(mount))


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
