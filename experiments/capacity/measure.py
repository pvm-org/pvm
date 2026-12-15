"""Optional bounded qualification, not a benchmark gate or a maximum-capacity test.

Inside make dev: python experiments/capacity/measure.py OUTPUT.json [--profile NAME]
All project writes occur below a new temporary directory; fixtures are removed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
WORKER = Path(__file__).with_name("worker.py")
MIB = 1024**2
# Fixed, bounded profiles; no caller-supplied arbitrary scale or existing project path.
PROFILES = ([{"name": "file-%dMiB" % n, "files": 2, "asset_bytes": n*MIB} for n in (1, 32, 128)]
            + [{"name": "files-%d" % n, "files": n, "asset_bytes": 1024, "layout": "collection"} for n in (100, 500, 1500)]
            + [{"name": "folders-%d" % n, "files": 16, "asset_bytes": 1024, "folders": n} for n in (16, 256)]
            + [{"name": "total-%dMiB" % (32*n), "files": 32, "asset_bytes": n*MIB, "all_assets": True} for n in (1, 8)]
            + [{"name": "history-" + mode, "files": 20, "asset_bytes": MIB, "history": mode} for mode in ("stable", "changing")])


def inventory(root, management=False):
    result = {}
    for directory, dirs, files in os.walk(root):
        dirs.sort()
        if not management and Path(directory) == root and ".git" in dirs:
            dirs.remove(".git")
        for name in dirs + sorted(files):
            p = Path(directory) / name
            relative = p.relative_to(root).as_posix()
            if p.is_dir():
                result[relative] = ["dir"]
            else:
                digest = hashlib.sha256()
                with p.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(MIB), b""):
                        digest.update(chunk)
                result[relative] = ["file", p.stat().st_size, digest.hexdigest(), bool(p.stat().st_mode & 0o111)]
    return result


def covered(items):
    return {p: v for p, v in items.items() if p != "Excluded scratch"}


def write_asset(path, size, seed):
    rng = random.Random(seed)
    with path.open("wb") as stream:
        while size:
            count = min(MIB, size)
            stream.write(rng.randbytes(count))
            size -= count


def storage(root):
    def sizes(path):
        files = [p for p in path.rglob("*") if p.is_file()]
        return {"file_bytes": sum(p.stat().st_size for p in files),
                "allocated_file_bytes": sum(p.stat().st_blocks * 512 for p in files)}
    result = {"objects": sizes(root / ".git/objects"), "management": sizes(root / ".git/pvm")}
    args = ["git", "--git-dir=" + str(root / ".git"), "count-objects", "-v"]
    result["git_count_objects"] = subprocess.check_output(args, text=True)
    return result


class Journey:
    def __init__(self, base, profile, report):
        self.base, self.profile, self.report = base, profile, report
        self.root = base / "Project"
        self.root.mkdir()
        self.number = 0
        self.unique = {}

    def remember(self, contents):
        for entry in contents.values():
            if entry[0] == "file":
                self.unique[entry[2]] = entry[1]

    def command(self, label, *args, measured=True):
        assert shutil.disk_usage(self.base).free >= 4*1024**3, "Host headroom fell below 4 GiB"
        self.number += 1
        metrics, stdout, stderr = [self.base / ("command-" + suffix) for suffix in ("metrics.json", "out", "err")]
        if metrics.exists():
            metrics.unlink()
        sample = {"label": label, "args": list(args)}
        peak_stage, peak_stage_allocated = 0, 0
        started = time.monotonic()
        with stdout.open("wb") as out, stderr.open("wb") as err:
            process = subprocess.Popen([sys.executable, str(WORKER), str(metrics), *args], cwd=self.root,
                                       stdout=out, stderr=err, start_new_session=True)
            try:
                while process.poll() is None:
                    if time.monotonic() - started > 180:
                        raise TimeoutError("Bounded command exceeded 180 seconds: " + repr(args))
                    if args[0] == "restore":
                        logical = allocated = 0
                        for folder in (self.root / ".git/pvm").glob("restore-stage-*"):
                            for p in folder.glob("*"):
                                try:
                                    stat = p.stat()
                                    logical += stat.st_size
                                    allocated += stat.st_blocks * 512
                                except FileNotFoundError:
                                    pass
                        peak_stage = max(peak_stage, logical)
                        peak_stage_allocated = max(peak_stage_allocated, allocated)
                    time.sleep(.01)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        sample.update(seconds=round(time.monotonic()-started, 6), exit=process.returncode,
                      stdout_bytes=stdout.stat().st_size, stderr=stderr.read_text(),
                      sampled_stage_bytes=peak_stage, sampled_stage_allocated_bytes=peak_stage_allocated)
        if metrics.exists():
            sample.update(json.loads(metrics.read_text()))
        if measured:
            self.report["samples"].append(sample)
        self.report["cli_interactions"] += 1
        assert process.returncode == 0, sample
        return stdout.read_text()

    def identity(self):
        return subprocess.check_output(["git", "--git-dir=" + str(self.root / ".git"),
                                        "rev-parse", "refs/pvm/current"], text=True).strip()

    def read_pass(self, first, latest, prefix=""):
        before = inventory(self.root, management=True)
        for repeat in range(3):
            for label, args in [
                ("status", ["status"]),
                ("show-file", ["show", "--id", latest, "--only", self.primary]),
                ("history", ["history"]), ("retention", ["retention"]),
                ("compare-recorded", ["compare", "--from-id", first, "--to-id", latest]),
            ]:
                self.command(prefix + label, *args)
        assert inventory(self.root, management=True) == before, "Read-only commands changed the fixture"
        # A real opaque working difference, created/restored outside command timings.
        path = self.root / self.primary
        with path.open("r+b") as stream:
            original = stream.read(1)
            stream.seek(0)
            stream.write(bytes([original[0] ^ 1]))
        dirty = inventory(self.root, management=True)
        try:
            for repeat in range(3):
                self.command(prefix + "compare-work", "compare")
            assert inventory(self.root, management=True) == dirty, "Working comparison modified the fixture"
        finally:
            with path.open("r+b") as stream:
                stream.write(original)
        assert inventory(self.root, management=True) == before
        self.report["checks"].append(prefix + "read-only contents/management inventory unchanged, including dirty comparison")

    def snapshot_storage(self, label):
        self.report["storage"].append({"label": label, "known_unique_content_bytes": sum(self.unique.values()),
                                        "unique_content_hashes": len(self.unique), **storage(self.root)})

    def prepare(self):
        p = self.profile
        self.primary = "Assets/Primary.bin"
        (self.root / "Assets").mkdir()
        (self.root / "Empty").mkdir()
        for n in range(p.get("folders", 0)):
            (self.root / "Folders" / ("Group-%04d" % n) / "Empty").mkdir(parents=True)
        write_asset(self.root / self.primary, p["asset_bytes"], 1)
        for n in range(1, p["files"]):
            parent = self.root / ("Research/Group-%02d" % (n % 10) if p.get("layout") else "Research")
            parent.mkdir(parents=True, exist_ok=True)
            path = parent / ("Item-%04d" % n)
            if p.get("all_assets"):
                write_asset(path, p["asset_bytes"], n+1)
            elif n % 4 == 0:
                write_asset(path, 1024, n+1)
            else:
                path.write_bytes(("Research item %d\r\n" % n).encode() + b"saved research\n" * 64)
        # One executable ordinary file exercises supported properties, not application interpretation.
        (self.root / self.primary).chmod(0o755)
        self.command("init", "init", measured=False)
        self.command("exclude", "exclude", "Excluded scratch", measured=False)
        (self.root / "Excluded scratch").write_bytes(b"Unmanaged working bytes\0\xff")
        self.original = covered(inventory(self.root))
        self.remember(self.original)
        self.report["contents"] = {"files": sum(e[0] == "file" for e in self.original.values()),
                                   "directories": sum(e[0] == "dir" for e in self.original.values()),
                                   "logical_bytes": sum(e[1] for e in self.original.values() if e[0] == "file"),
                                   "largest_file_bytes": max(e[1] for e in self.original.values() if e[0] == "file")}
        self.command("record-first", "record", "--description", "Original project")
        self.first = self.identity()
        self.snapshot_storage("one-version")

    def run(self):
        self.prepare()
        p = self.profile
        if p.get("history"):
            for number in range(1, 81):
                if number > 1:
                    (self.root / "Revision.txt").write_text("Research revision %d\n" % number)
                    if p["history"] == "changing":
                        write_asset(self.root / self.primary, p["asset_bytes"], number)
                    self.remember(covered(inventory(self.root)))
                    self.command("record-%d" % number, "record", "--description", "Research revision %d" % number,
                                 measured=number in (20, 80))
                if number in (1, 20, 80):
                    self.read_pass(self.first, self.identity(), "%d-" % number)
                    self.snapshot_storage("%d-versions" % number)
        else:
            write_asset(self.root / self.primary, p["asset_bytes"], 100)
            self.remember(covered(inventory(self.root)))
            self.command("record-changed", "record", "--description", "Revised asset")
            self.read_pass(self.first, self.identity())
            self.snapshot_storage("two-versions")
        latest, expected = self.identity(), covered(inventory(self.root))
        for number in range(3):
            target = self.base / "Copy"
            source, contents = (self.first, self.original) if number == 0 else (latest, expected)
            self.command("copy-original" if number == 0 else "copy-latest", "copy", "--id", source, "--to", str(target))
            assert inventory(target) == contents, "Copy differs from independent source inventory"
            shutil.rmtree(target)
        self.report["checks"].append("original/latest complete copies equal independent bytes, paths and executable flags")
        for number in range(3):
            write_asset(self.root / self.primary, p["asset_bytes"], 1000)
            (self.root / "Later notes.txt").write_bytes(b"Unrelated unfinished notes\r\n")
            before = inventory(self.root)
            self.remember(covered(before))
            self.command("restore-protected", "restore", "--id", self.first, "--only", self.primary)
            desired = dict(before)
            desired[self.primary] = self.original[self.primary]
            assert inventory(self.root) == desired, "Selected restoration changed unrelated/excluded contents"
            assert self.identity() == latest, "Restoration advanced development"
            operation = json.loads((self.root / ".git/pvm/restore.json").read_text())
            assert operation["state"] == "completed"
            target = self.base / "Recovery"
            self.command("copy-recovery", "copy", "--id", operation["protection"], "--to", str(target), measured=False)
            assert inventory(target) == covered(before), "Recovery differs from actual pre-restoration contents"
            shutil.rmtree(target)
        self.report["checks"].append("all three restorations preserve unrelated/excluded work, branch position and exact recovery")
        self.snapshot_storage("after-recoveries")
        self.report["required_staged_payload_bytes"] = self.original[self.primary][1]


def run(output, chosen=None):
    if sys.platform != "darwin":
        raise RuntimeError("This qualification profile is currently macOS-only")
    memory = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]))
    assert memory >= 8*1024**3, "At least 8 GiB host RAM required"
    assert shutil.disk_usage(tempfile.gettempdir()).free >= 8*1024**3, "At least 8 GiB disk headroom required"
    profiles = [p for p in PROFILES if chosen is None or p["name"] in chosen]
    assert profiles and (chosen is None or set(chosen) == {p["name"] for p in profiles}), "Unknown profile"
    report = {"baseline": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "host": {"platform": platform.platform(), "python": sys.version, "ram_bytes": memory,
                       "git": subprocess.check_output(["git", "--version"], text=True).strip()},
              "method": "Serial fresh CLI processes; stdout to file; 10ms restoration-stage sampling. Resource RSS includes measurement wrapper; child high-water is largest waited child, not sum. No cache flush, GC or full gate concurrently.",
              "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((ROOT / "pvm").glob("*.py")), Path(__file__).resolve(), WORKER]},
              "profiles": []}
    try:
        for profile in profiles:
            result = {"profile": profile, "samples": [], "checks": [], "storage": [], "cli_interactions": 0}
            report["profiles"].append(result)
            with tempfile.TemporaryDirectory(prefix="pvm-capacity-") as temporary:
                base = Path(temporary).resolve()
                result["fixture"] = str(base)
                Journey(base, profile, result).run()
            result["fixtures_removed"] = not base.exists()
            print(profile["name"], "passed:", result["cli_interactions"], "CLI interactions", flush=True)
            output.write_text(json.dumps(report, indent=2) + "\n")
        report["success"] = True
    except BaseException as exc:
        report["success"] = False
        report["error"] = repr(exc)
        if 'base' in locals():
            result["fixtures_removed"] = not base.exists()
        raise
    finally:
        output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", action="append")
    args = parser.parse_args()
    run(args.output.resolve(), args.profile)
