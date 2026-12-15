"""Ordinary merge journeys with independent file inventories and interruption probes."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, merging, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-merge-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "draft.txt").write_bytes(b"Opening\n\nMiddle\n\nEnding\n")
        (self.root / "notes.txt").write_bytes(b"Notes\r\n")
        (self.root / "empty").mkdir()
        self.initial = core.record(self.root, "Starting draft")[0]
        branches.create(self.root, "Alternative", stay=True)
        self.source_ref = branches.ref_for("Alternative")

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def diverge(self, conflict=False):
        branches.switch(self.root, "Alternative")
        (self.root / "draft.txt").write_bytes(b"Source opening\n\nMiddle\n\nEnding\n" if conflict else b"Opening\n\nMiddle\n\nSource ending\n")
        (self.root / "source empty").mkdir()
        self.source = core.record(self.root, "Source development")[0]
        branches.switch(self.root, "main")
        (self.root / "draft.txt").write_bytes(b"Receiving opening\n\nMiddle\n\nEnding\n")
        (self.root / "receiving.bin").write_bytes(b"\0\xff\x01")
        self.receiving = core.record(self.root, "Receiving development")[0]
        self.before = inventory(self.root)
        self.index = (self.root / ".git/index").read_bytes()

    def positions(self, receiving=None):
        self.assertEqual(core.reference(self.root, core.MAIN), receiving or self.receiving)
        self.assertEqual(core.reference(self.root, core.CURRENT), receiving or self.receiving)
        self.assertEqual(core.reference(self.root, self.source_ref), self.source)
        self.assertEqual(branches.current(self.root), core.MAIN)

    def retained(self, identity, expected, name):
        core.copy_version(self.root, identity, self.base / name)
        self.assertEqual(inventory(self.base / name), expected)

    def fail_write(self):
        replace = os.replace
        def fail(source, target):
            replace(source, target)
            if self.root in Path(target).parents and self.root / ".git" not in Path(target).parents:
                raise OSError("Interrupted working write")
        return mock.patch.object(restoration.os, "replace", side_effect=fail)

    def test_clean_text_and_independent_changes_wait_for_completion(self):
        self.diverge()
        # Custom drivers/attributes must not execute as part of this bounded file merger.
        core.git(self.root, "config", "merge.trap.driver", "touch ../driver-ran")
        (self.root / ".git/info").mkdir()
        (self.root / ".git/info/attributes").write_text("*.txt merge=trap\n")
        result = self.cli("merge", "Alternative")
        self.assertIn("Neither branch has advanced", result.stdout)
        self.positions()
        self.assertEqual((self.root / ".git/index").read_bytes(), self.index)
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"Receiving opening\n\nMiddle\n\nSource ending\n")
        self.assertTrue((self.root / "source empty").is_dir())
        self.assertTrue((self.root / "empty").is_dir())
        self.assertFalse((self.base / "driver-ran").exists())
        self.assertEqual(merging.read(self.root)["recoveries"], [])
        self.cli("status")
        compared = self.cli("compare", "--only", "draft.txt")
        self.assertIn("Source ending", compared.stdout)
        self.cli("record", ok=False)
        expected = inventory(self.root)
        self.cli("merge", "--complete", "--description", "Combine both drafts")
        operation = merging.read(self.root)
        identity = operation["result"]
        parents = core.text(core.git(self.root, "rev-list", "--parents", "-n", "1", identity)).split()[1:]
        self.assertEqual(parents, [self.receiving, self.source])
        self.positions(identity)
        self.retained(identity, expected, "Completed copy")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertIsNone(core.reference(self.root, merging.candidate_ref(operation)))

    def test_conflict_acceptance_is_explicit_bound_to_bytes_and_whole_completion(self):
        self.diverge(conflict=True)
        self.cli("merge", "Alternative")
        self.assertEqual((self.root / "draft.txt").read_bytes(), self.before["draft.txt"][1])
        status = self.cli("status").stdout
        self.assertIn('Conflict: "draft.txt"', status)
        # Equal receiving bytes do not mean a conflict or pending merge has ended.
        compared = self.cli("compare", "--only", "draft.txt").stdout
        self.assertIn("The merge is still pending", compared)
        self.assertNotIn("No included changes", compared)
        (self.root / "draft.txt").write_text("Saved resolution\n")
        self.cli("merge", "--complete", ok=False)
        self.cli("resolve", "--only", "draft.txt")
        (self.root / "draft.txt").write_text("Changed after acceptance\n")
        self.cli("merge", "--complete", ok=False)
        (self.root / "extra review.txt").write_text("Unselected review work is included in completion")
        before_choice = inventory(self.root)
        self.cli("resolve", "--only", "draft.txt", "--use", "source")
        operation = merging.read(self.root)
        self.retained(operation["recoveries"][-1], before_choice, "Before choice")
        self.assertTrue((self.root / "extra review.txt").exists())
        self.cli("merge", "--complete")
        entries = core.snapshot(self.root, merging.read(self.root)["result"])[0]
        self.assertIn("extra review.txt", entries)

    def test_binary_delete_modify_and_absence_resolution(self):
        branches.switch(self.root, "Alternative")
        (self.root / "draft.txt").write_bytes(b"\0Source\xff")
        (self.root / "notes.txt").write_bytes(b"Source notes")
        self.source = core.record(self.root)[0]
        branches.switch(self.root, "main")
        (self.root / "draft.txt").write_bytes(b"\0Receiving\xfe")
        (self.root / "notes.txt").unlink()
        self.receiving = core.record(self.root)[0]
        self.cli("merge", "Alternative")
        self.assertEqual(merging.read(self.root)["conflicts"], {"draft.txt": "binary/large", "notes.txt": "delete/modify"})
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"\0Receiving\xfe")
        self.assertFalse((self.root / "notes.txt").exists())
        self.cli("resolve", "--only", "draft.txt", "--only", "notes.txt", "--use", "receiving")
        self.cli("merge", "--complete")
        self.assertFalse((self.root / "notes.txt").exists())
        self.assertEqual((self.root / "draft.txt").read_bytes(), b"\0Receiving\xfe")

    def test_fast_forward_reuse_description_refusal_and_edited_result(self):
        branches.switch(self.root, "Alternative")
        (self.root / "notes.txt").write_text("Source change")
        source = core.record(self.root)[0]
        branches.switch(self.root, "main")
        self.cli("merge", "Alternative")
        self.assertEqual(core.reference(self.root, core.MAIN), self.initial)
        self.cli("merge", "--complete", "--description", "Cannot label an existing version", ok=False)
        self.assertEqual(merging.read(self.root)["state"], "review")
        self.cli("merge", "--complete")
        self.assertEqual(core.reference(self.root, core.MAIN), source)
        self.assertTrue(merging.read(self.root)["reused"])
        branches.switch(self.root, "Alternative")
        (self.root / "notes.txt").write_text("Next source change")
        next_source = core.record(self.root)[0]
        branches.switch(self.root, "main")
        self.cli("merge", "Alternative")
        (self.root / "review.txt").write_text("Review adjustment")
        self.cli("merge", "--complete")
        result = merging.read(self.root)
        self.assertFalse(result["reused"])
        self.assertNotEqual(result["result"], next_source)
        self.assertTrue(merging.ancestor(self.root, next_source, result["result"]))

    def test_equal_contents_diverged_ancestry_and_satisfied_noop(self):
        branches.switch(self.root, "Alternative")
        (self.root / "notes.txt").write_text("Same contents")
        self.source = core.record(self.root, "Source intent")[0]
        branches.switch(self.root, "main")
        (self.root / "notes.txt").write_text("Same contents")
        self.receiving = core.record(self.root, "Receiving intent")[0]
        before = inventory(self.root)
        self.cli("merge", "Alternative")
        self.positions()
        self.cli("merge", "--complete")
        self.assertEqual(inventory(self.root), before)
        merged = merging.read(self.root)["result"]
        self.assertNotEqual(merged, self.receiving)
        (self.root / "new.txt").write_text("Unfinished")
        before = inventory(self.root)
        saved = merging.receipt(self.root).read_bytes()
        self.cli("merge", "Alternative", "--leave-work")
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(merging.receipt(self.root).read_bytes(), saved)
        self.assertEqual(core.reference(self.root, core.MAIN), merged)

    def test_dirty_pause_leave_work_and_protected_cancel_do_not_replay(self):
        self.diverge()
        (self.root / "draft.txt").write_text("Unfinished before merge")
        (self.root / "private notes").write_bytes(b"New unfinished bytes")
        unfinished = inventory(self.root)
        self.cli("merge", "Alternative", ok=False)
        self.assertFalse(merging.receipt(self.root).exists())
        self.assertEqual(inventory(self.root), unfinished)
        self.cli("merge", "Alternative", "--leave-work")
        initial_recovery = merging.read(self.root)["recoveries"][0]
        self.assertFalse((self.root / "private notes").exists())
        (self.root / "draft.txt").write_text("Candidate review edits")
        reviewed = inventory(self.root)
        self.cli("merge", "--cancel")
        operation = merging.read(self.root)
        self.retained(initial_recovery, unfinished, "Unfinished before merge")
        self.retained(operation["recoveries"][-1], reviewed, "Review before cancellation")
        self.assertEqual(inventory(self.root), self.before)
        self.positions()
        (self.root / "draft.txt").write_text("After cancelled acknowledgement")
        later = inventory(self.root)
        self.cli("merge", "--cancel")
        self.assertEqual(inventory(self.root), later)

    def test_structural_conflict_and_unknown_resolution_refuse(self):
        branches.switch(self.root, "Alternative")
        (self.root / "item").mkdir()
        (self.root / "item/child").write_text("Source directory")
        source = core.record(self.root)[0]
        branches.switch(self.root, "main")
        (self.root / "item").write_text("Receiving file")
        receiving = core.record(self.root)[0]
        before = inventory(self.root)
        self.cli("merge", "Alternative", ok=False)
        self.assertFalse(merging.receipt(self.root).exists())
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(core.reference(self.root, core.MAIN), receiving)
        self.assertEqual(core.reference(self.root, self.source_ref), source)
        self.cli("resolve", "--only", "item", ok=False)

    def test_failed_protection_prevents_writes_and_drops_unpublished_candidate_pin(self):
        self.diverge()
        (self.root / "draft.txt").write_text("Unfinished")
        before = inventory(self.root)
        call = core.git
        def fail(root, *args, **kwargs):
            if args[0] == "update-ref" and args[1].startswith(core.RECOVERIES):
                raise core.Error("Recovery publication unavailable")
            return call(root, *args, **kwargs)
        with mock.patch.object(core, "git", side_effect=fail):
            with self.assertRaisesRegex(core.Error, "publication unavailable"):
                merging.prepare(self.root, "Alternative", leave_work=True)
        self.assertEqual(inventory(self.root), before)
        self.assertFalse(merging.receipt(self.root).exists())
        self.assertEqual(core.git(self.root, "for-each-ref", "--format=%(refname)", "refs/pvm/merge-candidates/").stdout, b"")
        self.positions()

    def test_interrupted_preparation_protects_later_edits_and_blocks_other_mutations(self):
        self.diverge()
        with self.fail_write():
            with self.assertRaises(OSError):
                merging.prepare(self.root, "Alternative")
        for args in (("record",), ("branch", "Blocked"), ("switch", "Alternative", "--leave-work"),
                     ("restore", "--id", self.initial, "--all"), ("merge", "Alternative")):
            self.cli(*args, ok=False)
        self.cli("status", ok=False)
        (self.root / "later.txt").write_text("After interruption")
        later = inventory(self.root)
        self.cli("merge", "--continue")
        operation = merging.read(self.root)
        self.assertEqual(operation["state"], "review")
        self.retained(operation["recoveries"][-1], later, "Continuation before-state")
        self.positions()
        self.cli("merge", "--cancel")

    def test_interrupted_resolution_and_cancellation_keep_fixed_intent(self):
        self.diverge(conflict=True)
        self.cli("merge", "Alternative")
        self.cli("resolve", "--only", "unknown", ok=False)
        (self.root / "draft.txt").write_text("Manual candidate")
        original = inventory(self.root)
        with self.fail_write():
            with self.assertRaises(OSError):
                merging.resolve(self.root, ["draft.txt"], "source")
        (self.root / "draft.txt").write_text("Later changed candidate")
        later = inventory(self.root)
        self.cli("merge", "--continue")
        operation = merging.read(self.root)
        self.retained(operation["recoveries"][0], original, "Before input choice")
        self.retained(operation["recoveries"][-1], later, "Before choice retry")
        with self.fail_write():
            with self.assertRaises(OSError):
                merging.cancel(self.root)
        (self.root / "later.txt").write_text("During cancellation")
        later = inventory(self.root)
        self.cli("merge", "--cancel")
        self.retained(merging.read(self.root)["recoveries"][-1], later, "Before cancellation retry")
        self.assertEqual(inventory(self.root), self.before)
        self.positions()

    def test_completion_failure_retries_fixed_capture_and_keeps_later_edits(self):
        self.diverge()
        self.cli("merge", "Alternative")
        reviewed = inventory(self.root)
        with mock.patch.object(core, "finish_record", side_effect=OSError("Before publication")):
            with self.assertRaises(OSError):
                merging.complete(self.root, "Fixed description")
        pending = merging.read(self.root)
        self.assertEqual(pending["state"], "completing")
        (self.root / "later.txt").write_text("After completion capture")
        later = inventory(self.root)
        self.cli("merge", "--cancel", ok=False)
        self.cli("merge", "--complete", "--description", "Changed description", ok=False)
        write = core.write_json
        def lose_ack(path, value):
            write(path, value)
            if path.name == "merge.json" and value["state"] == "completed":
                raise OSError("Lost completion acknowledgement")
        with mock.patch.object(core, "write_json", side_effect=lose_ack):
            with self.assertRaisesRegex(OSError, "acknowledgement"):
                merging.complete(self.root)
        operation = merging.read(self.root)
        self.assertEqual(operation["result"], pending["completion"]["new"])
        self.retained(operation["result"], reviewed, "Fixed completed capture")
        self.assertEqual(inventory(self.root), later)
        self.cli("merge", "--complete")
        self.assertEqual(inventory(self.root), later)
        self.positions(operation["result"])

    def test_real_process_kill_after_completion_index_handoff_is_recoverable(self):
        self.diverge()
        self.cli("merge", "Alternative")
        script = '''
import os, signal, sys
from pathlib import Path
from pvm import merging
root=Path(sys.argv[1]); replace=os.replace
def kill(source,target):
    replace(source,target)
    if Path(target)==root/'.git/index': os.kill(os.getpid(),signal.SIGKILL)
os.replace=kill
merging.complete(root)
'''
        result = subprocess.run([sys.executable, "-c", script, str(self.root)], cwd=CHECKOUT, capture_output=True)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        self.assertEqual(merging.read(self.root)["state"], "completing")
        self.assertNotEqual(core.git(self.root, "add", "-A", check=False).returncode, 0)
        (self.root / "later.txt").write_text("After killed completion")
        later = inventory(self.root)
        self.cli("merge", "--complete")
        self.assertEqual(inventory(self.root), later)
        self.positions(merging.read(self.root)["result"])
        self.assertFalse((self.root / ".git/index.lock").exists())

    def test_pins_survive_gc_and_outside_changes_or_corrupt_receipts_refuse(self):
        self.diverge()
        self.cli("merge", "Alternative")
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        self.cli("status")
        before = inventory(self.root)
        core.git(self.root, "update-ref", self.source_ref, self.initial)
        self.cli("merge", "--complete", ok=False)
        self.assertEqual(inventory(self.root), before)
        core.git(self.root, "update-ref", self.source_ref, self.source)
        saved = merging.receipt(self.root).read_bytes()
        merging.receipt(self.root).write_text('{"state":"completed"}')
        self.cli("merge", "--cancel", ok=False)
        self.cli("record", ok=False)
        self.assertTrue((self.root / ".git/index.lock").exists())
        merging.receipt(self.root).write_bytes(saved)
        self.cli("merge", "--complete")

    def test_terminal_merge_receipt_does_not_block_later_restore_or_switch(self):
        self.diverge()
        self.cli("merge", "Alternative")
        self.cli("merge", "--complete")
        with self.fail_write():
            with self.assertRaises(OSError):
                restoration.restore(self.root, self.initial)
        self.cli("restore", "--continue")
        self.cli("switch", "Alternative", "--leave-work")
        self.cli("record")
        self.assertEqual(branches.current(self.root), self.source_ref)
