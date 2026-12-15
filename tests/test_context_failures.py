"""Phase-boundary I/O failures for switches and merges; restart through real CLI processes."""
import errno
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, merging, restoration
from test_loop import inventory
import test_storage_failures as shared

CHECKOUT = Path(__file__).resolve().parents[1]


class ContextFailureTests(unittest.TestCase):
    # Reuse injected JSON write/fsync/replace and CLI error-reporting mechanics,
    # without inheriting/re-running the recording/restoration test cases.
    receipt_fault = shared.StorageFailureTests.receipt_fault
    failed_cli = shared.StorageFailureTests.failed_cli

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-context-failure-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.number = 0
        self.copies = 0

    def prepare(self):
        self.number += 1
        self.root = self.base / ("Booklet-%d" % self.number)
        self.root.mkdir()
        (self.root / "draft.txt").write_bytes(b"First draft\n")
        (self.root / "notes.bin").write_bytes(b"Unchanged research\0\xff")
        (self.root / "empty").mkdir()
        core.init(self.root)
        self.command("exclude", "scratch")
        self.first_contents = inventory(self.root)
        self.first = core.record(self.root, "Initial booklet")[0]
        branches.create(self.root, "Alternative")
        (self.root / "draft.txt").write_bytes(b"Alternative wording\n")
        (self.root / "source.txt").write_bytes(b"Alternative appendix\n")
        self.source_contents = inventory(self.root)
        self.source = core.record(self.root, "Alternative booklet")[0]
        self.alt = branches.ref_for("Alternative")
        branches.switch(self.root, "main")
        (self.root / "draft.txt").write_bytes(b"Main wording\n")
        self.main_contents = inventory(self.root)
        self.main = core.record(self.root, "Main booklet")[0]
        (self.root / "scratch").write_bytes(b"Excluded work\0\xff")
        self.before = inventory(self.root)

    def command(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *map(str, args)],
                                cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def covered(self, contents=None):
        return {p: v for p, v in (contents if contents is not None else inventory(self.root)).items() if p != "scratch"}

    def exact(self, identity, contents):
        self.copies += 1
        destination = self.base / ("Retrieved-%d" % self.copies)
        self.command("copy", "--id", identity, "--to", destination)
        self.assertEqual(inventory(destination), contents)

    def positions(self, selected=core.MAIN, current=None):
        self.assertEqual(branches.current(self.root), selected)
        self.assertEqual(core.reference(self.root, core.CURRENT), current or self.main)
        self.assertEqual(core.reference(self.root, core.MAIN), self.main)
        self.assertEqual(core.reference(self.root, self.alt), self.source)
        self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])
        self.assertEqual((self.root / "notes.bin").read_bytes(), self.before["notes.bin"][1])

    def earlier(self):
        for identity, contents in ((self.first, self.first_contents), (self.main, self.main_contents),
                                   (self.source, self.source_contents)):
            self.exact(identity, contents)

    def dirty(self, value=b"Unfinished wording\n"):
        (self.root / "draft.txt").write_bytes(value)
        return inventory(self.root)

    def reviewed(self):
        self.command("merge", "Alternative")
        self.dirty(b"Accepted integrated wording\n")
        self.command("resolve", "--only", "draft.txt")
        return self.covered()

    def result(self, expected, identity=None):
        operation = merging.read(self.root)
        self.assertEqual(operation["state"], "completed")
        result = operation["result"]
        if identity:
            self.assertEqual(result, identity)
        self.assertEqual(core.reference(self.root, core.MAIN), result)
        self.assertEqual(core.reference(self.root, core.CURRENT), result)
        self.assertEqual(core.reference(self.root, self.alt), self.source)
        self.assertEqual(branches.current(self.root), core.MAIN)
        self.assertEqual(core.text(core.git(self.root, "rev-list", "--parents", "-n", "1", result)).split()[1:],
                         [self.main, self.source])
        self.exact(result, expected)
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertIsNone(core.reference(self.root, merging.candidate_ref(operation)))
        self.assertEqual((self.root / "scratch").read_bytes(), self.before["scratch"][1])
        self.earlier()

    def test_switch_receipt_failures_distinguish_active_applied_and_completed(self):
        for phase in ("active", "applied", "completed"):
            with self.subTest(phase=phase):
                self.prepare()
                original = self.dirty()
                previous_receipt = restoration.receipt_path(self.root).read_bytes()
                with self.receipt_fault("restore.json", "fsync", phase):
                    self.failed_cli("switch", "Alternative", "--leave-work")
                operation = restoration.read_operation(self.root)
                self.earlier()
                protection = core.recovery_history(self.root)[0][0]
                self.exact(protection, self.covered(original))
                if phase == "active":
                    # A prior completed switch receipt remains authoritative;
                    # failure does not erase it or turn it into the new switch.
                    self.assertEqual(restoration.receipt_path(self.root).read_bytes(), previous_receipt)
                    self.assertEqual(operation["state"], "completed")
                    self.assertEqual(inventory(self.root), original)
                    self.positions()
                    self.assertFalse((self.root / ".git/index.lock").exists())
                    self.command("switch", "--continue")
                    self.assertEqual(inventory(self.root), original)
                    self.positions()
                else:
                    self.assertEqual(operation["state"], "active" if phase == "applied" else "applied")
                    self.assertEqual(self.covered(), self.source_contents)
                    self.positions(self.alt if phase == "completed" else core.MAIN,
                                   self.source if phase == "completed" else self.main)
                    status = self.command("status", ok=False).stdout.lower()
                    self.assertIn("only index/context handoff remains" if phase == "completed" else "pending", status)
                later = self.dirty(b"Later after failed receipt\n")
                if phase == "active":
                    self.command("switch", "Alternative", "--leave-work")
                else:
                    self.command("switch", "--continue")
                finished = restoration.read_operation(self.root)
                self.assertEqual(finished["state"], "completed")
                self.positions(self.alt, self.source)
                if phase == "completed":
                    self.assertEqual(inventory(self.root), later)
                    self.assertEqual(finished["recoveries"], operation["recoveries"])
                else:
                    self.assertEqual(self.covered(), self.source_contents)
                    self.exact(finished["recoveries"][-1], self.covered(later))

    def test_applied_switch_missing_protection_refuses_without_replay(self):
        self.prepare()
        original = self.dirty()
        with mock.patch.object(branches, "handoff", side_effect=OSError(errno.EIO, "injected storage failure")):
            self.failed_cli("switch", "Alternative", "--leave-work")
        operation = restoration.read_operation(self.root)
        blob = core.snapshot(self.root, operation["protection"])[0]["draft.txt"][1]
        path = self.root / ".git/objects" / blob[:2] / blob[2:]
        saved = path.read_bytes(); path.unlink()
        later = self.dirty(b"Later while handoff pending\n")
        receipt = restoration.receipt_path(self.root).read_bytes()
        self.command("switch", "--continue", ok=False)
        self.command("switch", "--stop", ok=False)
        self.assertEqual(inventory(self.root), later)
        self.assertEqual(restoration.receipt_path(self.root).read_bytes(), receipt)
        self.positions()
        path.write_bytes(saved)  # Fixture repair only, not a PVM repair workflow.
        self.command("switch", "--continue")
        self.assertEqual(inventory(self.root), later)
        self.positions(self.alt, self.source)
        self.assertEqual(restoration.read_operation(self.root)["recoveries"], operation["recoveries"])
        self.exact(operation["protection"], self.covered(original))
        self.earlier()

    def test_merge_candidate_and_initial_receipt_publication_fail_before_work(self):
        for point in ("candidate", "receipt"):
            with self.subTest(point=point):
                self.prepare()
                original = self.dirty()
                call = core.git
                def fail(root, *args, **kwargs):
                    if args[0] == "update-ref" and args[1].startswith("refs/pvm/merge-candidates/"):
                        raise OSError(errno.ENOSPC, "injected storage failure")
                    return call(root, *args, **kwargs)
                fault = (mock.patch.object(core, "git", side_effect=fail) if point == "candidate"
                         else self.receipt_fault("merge.json", "replace", "preparing"))
                with fault:
                    self.failed_cli("merge", "Alternative", "--leave-work")
                self.assertIsNone(merging.read(self.root))
                self.assertFalse(core.git(self.root, "for-each-ref", "refs/pvm/merge-candidates").stdout)
                self.assertFalse((self.root / ".git/index.lock").exists())
                self.assertEqual(inventory(self.root), original)
                self.positions(); self.earlier()
                recoveries = core.recovery_history(self.root)
                self.assertEqual(len(recoveries), 0 if point == "candidate" else 1)
                if recoveries:
                    self.exact(recoveries[0][0], self.covered(original))
                self.command("merge", "--continue", ok=False)
                self.command("merge", "Alternative", "--leave-work")
                self.assertEqual(merging.read(self.root)["state"], "review")
                self.command("merge", "--cancel")
                self.positions()
                self.assertEqual(self.covered(), self.main_contents)

    def test_merge_review_and_decision_receipt_failures_keep_truthful_pending_state(self):
        self.prepare()
        with self.receipt_fault("merge.json", "fsync", "review"):
            self.failed_cli("merge", "Alternative")
        operation = merging.read(self.root)
        self.assertEqual(operation["state"], "preparing")
        self.assertEqual(core.reference(self.root, merging.candidate_ref(operation)), operation["candidate"])
        self.assertTrue((self.root / "source.txt").exists())
        later = self.dirty(b"Later after preparation\n")
        self.command("merge", "--continue")
        operation = merging.read(self.root)
        self.exact(operation["recoveries"][-1], self.covered(later))
        self.assertEqual(operation["state"], "review")
        accepted = self.dirty(b"Saved decision\n")
        with self.receipt_fault("merge.json", "replace", "review"):
            self.failed_cli("resolve", "--only", "draft.txt")
        self.assertEqual(merging.read(self.root)["resolved"], {})
        self.assertEqual(inventory(self.root), accepted)
        self.command("merge", "--complete", ok=False)
        self.positions()
        self.command("resolve", "--only", "draft.txt")
        self.command("merge", "--complete")
        self.result(self.covered(accepted))

    def test_merge_result_preparation_failure_keeps_review_and_requires_current_decision(self):
        for point in ("seal", "receipt"):
            with self.subTest(point=point):
                self.prepare(); self.reviewed()
                before = merging.receipt(self.root).read_bytes()
                fault = (mock.patch.object(core, "make_seal", side_effect=OSError(errno.ENOSPC, "injected storage failure"))
                         if point == "seal" else self.receipt_fault("merge.json", "fsync", "completing"))
                with fault:
                    self.failed_cli("merge", "--complete")
                self.assertEqual(merging.receipt(self.root).read_bytes(), before)
                self.positions()
                self.assertEqual(merging.read(self.root)["state"], "review")
                later = self.dirty(b"Changed after failed result preparation\n")
                self.command("merge", "--complete", ok=False)
                self.assertEqual(inventory(self.root), later)
                self.command("resolve", "--only", "draft.txt")
                self.command("merge", "--complete")
                self.result(self.covered(later))

    def test_fixed_merge_missing_result_refuses_then_completes_without_recapture(self):
        self.prepare(); expected = self.reviewed()
        with mock.patch.object(core, "finish_record", side_effect=OSError(errno.EIO, "injected storage failure")):
            self.failed_cli("merge", "--complete", "--description", "Fixed integration")
        operation = merging.read(self.root)
        identity = operation["completion"]["new"]
        blob = core.blob_id(expected["draft.txt"][1])
        path = self.root / ".git/objects" / blob[:2] / blob[2:]
        saved = path.read_bytes(); path.unlink()
        later = self.dirty(b"Later than fixed integration\n")
        receipt = merging.receipt(self.root).read_bytes()
        self.command("merge", "--complete", ok=False)
        self.command("merge", "--continue", ok=False)
        self.command("merge", "--cancel", ok=False)
        self.positions()
        self.assertEqual(merging.receipt(self.root).read_bytes(), receipt)
        self.assertEqual(inventory(self.root), later)
        self.assertIsNone(core.reference(self.root, core.VERSIONS + identity))
        path.write_bytes(saved)
        self.command("merge", "--complete")
        self.assertEqual(inventory(self.root), later)
        self.assertEqual(merging.read(self.root)["resolved"], operation["resolved"])
        self.result(expected, identity)

    def test_merge_terminal_receipt_and_candidate_cleanup_failures_never_replay(self):
        for point in ("receipt", "cleanup"):
            with self.subTest(point=point):
                self.prepare(); expected = self.reviewed()
                operation = merging.read(self.root)
                call = core.git
                def fail(root, *args, **kwargs):
                    if args[:3] == ("update-ref", "-d", merging.candidate_ref(operation)):
                        raise OSError(errno.EIO, "injected storage failure")
                    return call(root, *args, **kwargs)
                fault = (self.receipt_fault("merge.json", "write", "completed") if point == "receipt"
                         else mock.patch.object(core, "git", side_effect=fail))
                with fault:
                    self.failed_cli("merge", "--complete")
                operation = merging.read(self.root)
                self.assertEqual(operation["state"], "completing" if point == "receipt" else "completed")
                identity = operation["completion"]["new"]
                self.assertEqual(core.reference(self.root, core.CURRENT), identity)
                self.exact(identity, expected)
                self.assertEqual(core.index_entries(self.root), core.files_only(core.snapshot(self.root, identity)[0]))
                later = self.dirty(b"After published integration\n")
                recoveries = core.recovery_history(self.root)
                self.command("merge", "--complete")
                self.assertEqual(inventory(self.root), later)
                self.assertEqual(core.recovery_history(self.root), recoveries)
                self.result(expected, identity)

    def test_failed_cancel_completion_preserves_later_work_on_fresh_cancel(self):
        self.prepare(); expected = self.reviewed()
        with self.receipt_fault("merge.json", "fsync", "cancelled"):
            self.failed_cli("merge", "--cancel")
        operation = merging.read(self.root)
        self.assertEqual(operation["state"], "cancelling")
        self.assertEqual(self.covered(), self.main_contents)
        self.exact(operation["recoveries"][-1], expected)
        later = self.dirty(b"Later while cancellation remains pending\n")
        self.command("merge", "--complete", ok=False)
        self.command("merge", "--cancel")
        operation = merging.read(self.root)
        self.assertEqual(operation["state"], "cancelled")
        self.exact(operation["recoveries"][-1], self.covered(later))
        self.assertEqual(self.covered(), self.main_contents)
        self.positions(); self.earlier()
        later = self.dirty(b"After completed cancellation\n")
        self.command("merge", "--cancel")
        self.assertEqual(inventory(self.root), later)
