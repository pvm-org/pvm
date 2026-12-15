"""Storage-boundary faults; fresh CLI processes verify restart and exact retrieval."""
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import errno
import io
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import cli, core, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class StorageFailureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-storage-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.number = 0

    def prepare(self):
        self.number += 1
        self.root = self.base / ("Book-%d" % self.number)
        self.root.mkdir()
        (self.root / "draft.txt").write_bytes(b"Original\r\n")
        (self.root / "notes.txt").write_bytes(b"Research\0\xff")
        (self.root / "empty").mkdir()
        core.init(self.root)
        self.command("exclude", "scratch")
        self.first_contents = inventory(self.root)
        self.first = core.record(self.root, "First draft")[0]
        (self.root / "draft.txt").write_bytes(b"Recorded revision\n")
        self.latest = core.record(self.root, "Revision")[0]
        self.index = (self.root / ".git/index").read_bytes()
        (self.root / "scratch").write_bytes(b"Excluded working bytes\0\xff")
        (self.root / "draft.txt").write_bytes(b"Unfinished wording\n")
        self.before = inventory(self.root)

    def command(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def failed_cli(self, *args):
        """Actual handler/error reporting under injection; subsequent calls use new processes."""
        out, err = io.StringIO(), io.StringIO()
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(cli.main(list(args)), 1)
        finally:
            os.chdir(previous)
        self.assertIn("injected storage failure", err.getvalue())
        return out.getvalue(), err.getvalue()

    def exact_copy(self, identity, expected):
        destination = self.base / ("Copy-%d" % len(list(self.base.iterdir())))
        self.command("copy", "--id", identity, "--to", str(destination))
        self.assertEqual(inventory(destination), expected)

    def unchanged_development(self):
        self.assertEqual(core.reference(self.root, core.MAIN), self.latest)
        self.assertEqual(core.reference(self.root, core.CURRENT), self.latest)
        self.assertEqual((self.root / ".git/index").read_bytes(), self.index)
        self.exact_copy(self.first, self.first_contents)

    @contextmanager
    def receipt_fault(self, name, phase, state=None):
        write = core.write_json
        dump = core.json.dump
        def fail(*args, **kwargs):
            raise OSError(errno.ENOSPC, "injected storage failure")
        def partial_dump(value, stream, **kwargs):
            stream.write('{"incomplete":')
            stream.flush()
            fail()
        def wrapped(path, value):
            if path.name != name or (state is not None and value.get("state") != state):
                return write(path, value)
            target, attr, callback = {
                "write": (core.json, "dump", partial_dump),
                "fsync": (core.os, "fsync", fail),
                "replace": (core.os, "replace", fail),
            }[phase]
            with mock.patch.object(target, attr, side_effect=callback):
                return write(path, value)
        with mock.patch.object(core, "write_json", side_effect=wrapped):
            yield

    def test_receipt_write_flush_and_replace_failures_do_not_publish_record(self):
        for phase in ("write", "fsync", "replace"):
            with self.subTest(phase=phase):
                self.prepare()
                refs = core.git(self.root, "show-ref").stdout
                with self.receipt_fault("record.json", phase):
                    self.failed_cli("record", "--only", "draft.txt")
                self.assertFalse((self.root / ".git/pvm/record.json").exists())
                self.assertEqual(core.git(self.root, "show-ref").stdout, refs)
                self.assertEqual(inventory(self.root), self.before)
                self.unchanged_development()
                self.command("record", "--only", "draft.txt")
                expected = {p: v for p, v in self.before.items() if p != "scratch"}
                self.exact_copy(core.reference(self.root, core.CURRENT), expected)
                self.assertEqual(inventory(self.root), self.before)

    def test_unpublished_restore_receipt_keeps_recovery_discoverable(self):
        for phase in ("write", "fsync", "replace"):
            with self.subTest(phase=phase):
                self.prepare()
                with self.receipt_fault("restore.json", phase):
                    self.failed_cli("restore", "--id", self.first, "--only", "draft.txt")
                self.assertIsNone(restoration.read_operation(self.root))
                self.assertFalse((self.root / ".git/index.lock").exists())
                self.assertEqual(inventory(self.root), self.before)
                self.unchanged_development()
                recoveries = core.recovery_history(self.root)
                self.assertEqual(len(recoveries), 1)
                recovery = recoveries[0][0]
                self.assertIn(recovery, self.command("history", "--all").stdout)
                self.exact_copy(recovery, {p: v for p, v in self.before.items() if p != "scratch"})
                self.command("restore", "--continue", ok=False)
                self.command("restore", "--id", self.first, "--only", "draft.txt")
                self.assertEqual((self.root / "draft.txt").read_bytes(), b"Original\r\n")
                self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])

    def test_guard_and_staging_fsync_failures_leave_valid_active_intent(self):
        for point in ("guard", "staging"):
            with self.subTest(point=point):
                self.prepare()
                fsync = os.fsync
                def fail(fd):
                    paths = list((self.root / ".git/pvm").glob("restore-guard-*" if point == "guard" else "restore-stage-*/*"))
                    if any(p.is_file() and p.stat().st_ino == os.fstat(fd).st_ino for p in paths):
                        raise OSError(errno.ENOSPC, "injected storage failure")
                    return fsync(fd)
                with mock.patch.object(os, "fsync", side_effect=fail):
                    self.failed_cli("restore", "--id", self.first, "--only", "draft.txt")
                operation = restoration.read_operation(self.root)
                self.assertEqual(operation["state"], "active")
                self.assertEqual(inventory(self.root), self.before)
                self.unchanged_development()
                self.exact_copy(operation["protection"], {p: v for p, v in self.before.items() if p != "scratch"})
                self.assertIn("pending", self.command("status", ok=False).stdout)
                (self.root / "draft.txt").write_bytes(b"Later editing\n")
                (self.root / "notes.txt").write_bytes(b"Unrelated later research\n")
                later = {p: v for p, v in inventory(self.root).items() if p != "scratch"}
                self.command("restore", "--continue")
                finished = restoration.read_operation(self.root)
                self.assertEqual(finished["state"], "completed")
                self.exact_copy(finished["recoveries"][-1], later)
                self.assertEqual((self.root / "draft.txt").read_bytes(), b"Original\r\n")
                self.assertEqual((self.root / "notes.txt").read_bytes(), b"Unrelated later research\n")
                self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])

    def test_failed_completion_receipt_stays_pending_and_protects_later_edits(self):
        self.prepare()
        with self.receipt_fault("restore.json", "fsync", "completed"):
            self.failed_cli("restore", "--id", self.first, "--only", "draft.txt")
        operation = restoration.read_operation(self.root)
        self.assertEqual(operation["state"], "active")
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"Original\r\n")
        self.assertIn("pending", self.command("status", ok=False).stdout)
        self.unchanged_development()
        (self.root / "draft.txt").write_bytes(b"Later after application\n")
        later = {p: v for p, v in inventory(self.root).items() if p != "scratch"}
        receipt = restoration.receipt_path(self.root).read_bytes()
        with self.receipt_fault("restore.json", "replace", "active"):
            self.failed_cli("restore", "--continue")
        self.assertEqual(restoration.receipt_path(self.root).read_bytes(), receipt)
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"Later after application\n")
        self.command("restore", "--continue")
        self.exact_copy(restoration.read_operation(self.root)["recoveries"][-1], later)
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"Original\r\n")
        self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])

    def test_failed_stop_receipt_cannot_release_guard_or_change_contents(self):
        self.prepare()
        with mock.patch.object(restoration, "apply_contents", side_effect=OSError(errno.EIO, "injected storage failure")):
            self.failed_cli("restore", "--id", self.first, "--only", "draft.txt")
        receipt = restoration.receipt_path(self.root).read_bytes()
        with self.receipt_fault("restore.json", "write", "stopped"):
            self.failed_cli("restore", "--stop")
        self.assertEqual(restoration.receipt_path(self.root).read_bytes(), receipt)
        self.assertTrue((self.root / ".git/index.lock").exists())
        self.assertEqual(inventory(self.root), self.before)
        self.command("restore", "--stop")
        self.assertEqual(restoration.read_operation(self.root)["state"], "stopped")
        self.assertEqual(inventory(self.root), self.before)
        self.unchanged_development()

    def test_terminal_cleanup_failures_retry_without_replaying_work(self):
        for kind in ("record", "restore"):
            with self.subTest(kind=kind):
                self.prepare()
                unlink = Path.unlink
                target = self.root / (".git/pvm/record.json" if kind == "record" else ".git/index.lock")
                def fail(path, *args, **kwargs):
                    if path == target:
                        raise OSError(errno.EIO, "injected storage failure")
                    return unlink(path, *args, **kwargs)
                with mock.patch.object(Path, "unlink", fail):
                    args = ("record",) if kind == "record" else ("restore", "--id", self.first, "--only", "draft.txt")
                    self.failed_cli(*args)
                if kind == "record":
                    published = core.reference(self.root, core.CURRENT)
                    self.exact_copy(published, {p: v for p, v in self.before.items() if p != "scratch"})
                else:
                    self.assertEqual(restoration.read_operation(self.root)["state"], "completed")
                (self.root / "draft.txt").write_bytes(b"Later after completion\n")
                later = inventory(self.root)
                self.command(*(("record",) if kind == "record" else ("restore", "--continue")))
                self.assertEqual(inventory(self.root), later)
                self.exact_copy(self.first, self.first_contents)

    def test_structural_application_failure_preserves_absence_and_later_work(self):
        self.prepare()
        # Restore a historical folder over a current ordinary file; deletion can precede mkdir.
        (self.root / "empty").rmdir()
        (self.root / "empty").write_bytes(b"Unrecorded replacement\n")
        before = inventory(self.root)
        mkdir = Path.mkdir
        def fail(path, *args, **kwargs):
            if path == self.root / "empty":
                raise OSError(errno.ENOSPC, "injected storage failure")
            return mkdir(path, *args, **kwargs)
        with mock.patch.object(Path, "mkdir", fail):
            self.failed_cli("restore", "--id", self.first, "--only", "empty")
        self.assertFalse((self.root / "empty").exists())
        self.assertEqual(restoration.read_operation(self.root)["state"], "active")
        self.exact_copy(restoration.read_operation(self.root)["protection"], {p: v for p, v in before.items() if p != "scratch"})
        (self.root / "empty").write_bytes(b"Later replacement\n")
        later = {p: v for p, v in inventory(self.root).items() if p != "scratch"}
        self.command("restore", "--continue")
        self.exact_copy(restoration.read_operation(self.root)["recoveries"][-1], later)
        self.assertTrue((self.root / "empty").is_dir())
        self.assertEqual((self.root / "draft.txt").read_bytes(), before["draft.txt"][1])
        self.assertEqual((self.root / "scratch").read_bytes(), before["scratch"][1])
        self.unchanged_development()

    def test_kill_during_completion_receipt_keeps_authoritative_intent(self):
        self.prepare()
        script = r'''
import os, signal, sys
from pathlib import Path
from pvm import core, restoration
original = core.json.dump
def kill(value, stream, **kwargs):
    if isinstance(value, dict) and value.get("state") == "completed":
        stream.write('{"state":')
        stream.flush()
        os.kill(os.getpid(), signal.SIGKILL)
    return original(value, stream, **kwargs)
core.json.dump = kill
restoration.restore(Path(sys.argv[1]), sys.argv[2], ["draft.txt"])
'''
        result = subprocess.run([sys.executable, "-c", script, str(self.root), self.first],
                                env=dict(os.environ, PYTHONPATH=str(CHECKOUT)), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        receipt = restoration.receipt_path(self.root)
        self.assertEqual(receipt.with_suffix(".tmp").read_bytes(), b'{"state":')
        operation = restoration.read_operation(self.root)
        self.assertEqual(operation["state"], "active")
        self.exact_copy(operation["protection"], {p: v for p, v in self.before.items() if p != "scratch"})
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"Original\r\n")
        self.assertIn("pending", self.command("status", ok=False).stdout)
        (self.root / "draft.txt").write_bytes(b"Later after killed completion\n")
        later = {p: v for p, v in inventory(self.root).items() if p != "scratch"}
        self.command("restore", "--continue")
        finished = restoration.read_operation(self.root)
        self.assertEqual(finished["state"], "completed")
        self.exact_copy(finished["recoveries"][-1], later)
        self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])
        self.unchanged_development()
