"""Branch lifecycle preservation through real commands and failure boundaries."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, coverage, merging, names, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class BranchLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-lifecycle-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "Opening.txt").write_bytes(b"original\r\n")
        (self.root / "Research.txt").write_bytes(b"research\0\xff")
        (self.root / "Empty").mkdir()
        self.first = core.record(self.root, "First draft")[0]
        self.original = inventory(self.root)

    def cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def management(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in (self.root / ".git").rglob("*") if p.is_file()}

    def later(self):
        (self.root / "Opening.txt").write_bytes(b"revised")
        return core.record(self.root, "Revised draft")[0]

    def copied(self, identity, expected, directory):
        core.copy_version(self.root, identity, self.base / directory)
        self.assertEqual(inventory(self.base / directory), expected)

    def test_current_and_inactive_rename_preserve_work_position_names_and_coverage(self):
        self.cli("name", "Original", "--id", self.first)
        self.cli("exclude", "Private")
        (self.root / "Private").write_bytes(b"not captured")
        (self.root / "Opening.txt").write_bytes(b"unfinished")
        work = inventory(self.root)
        policy = coverage.current(self.root)
        before = self.management()
        self.cli("branch", "--rename", "main", "--to", "Book draft", "--preview")
        self.assertEqual(self.management(), before)
        self.cli("branch", "--rename", "main", "--to", "Book draft")
        self.assertEqual(branches.current(self.root), branches.ref_for("Book draft"))
        self.assertEqual(core.baseline(self.root)[0], self.first)
        self.assertEqual(inventory(self.root), work)
        self.assertEqual(coverage.current(self.root), policy)
        self.assertEqual(names.resolve(self.root, "Original"), self.first)
        self.cli("branch", "Alternative", "--stay")
        self.cli("branch", "--rename", "Alternative", "--to", "ALTERNATIVE")
        self.assertIn('"ALTERNATIVE"', self.cli("branch"))
        before = self.management()
        self.cli("branch", "--rename", "ALTERNATIVE", "--to", "ALTERNATIVE")
        self.assertEqual(self.management(), before)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json")["format"], 4)
        self.assertEqual(core.recovery_history(self.root), [])

    def test_collision_invalid_requests_and_pending_operations_do_not_mutate(self):
        self.cli("branch", "Résumé", "--stay")
        self.cli("name", "Published", "--id", self.first)
        before = self.management()
        for args in (("--rename", "main", "--to", "RE\u0301SUME\u0301"), ("--rename", "main", "--to", "Published"),
                     ("--rename", "main"), ("--remove", "main"), ("--remove", "Résumé", "--to", "X"),
                     ("--rename", "main", "--to", "X", "--stay"), ("X", "--stay", "--leave-work"),
                     ("--remove", "Published"), ("X", "--leave-work"), ("X", "--id", self.first, "--leave-work")):
            self.cli("branch", *args, ok=False)
            self.assertEqual(self.management(), before)
        branches.create(self.root, "Alternative")
        self.later()
        branches.switch(self.root, "main")
        merging.prepare(self.root, "Alternative")
        before = self.management()
        for args in (("--rename", "Résumé", "--to", "R"), ("--remove", "Résumé"), ("Earlier", "--id", self.first, "--stay")):
            self.cli("branch", *args, ok=False)
            self.assertEqual(self.management(), before)
        merging.cancel(self.root)
        (self.root / "Opening.txt").write_text("unfinished")
        with mock.patch.object(core, "finish_record", side_effect=OSError("prepared recording")):
            with self.assertRaises(OSError): core.record(self.root)
        self.cli("branch", "--rename", "main", "--to", "Blocked", ok=False)
        self.cli("record")

    def test_remove_unique_history_preserves_intermediates_after_gc_and_name_reuse(self):
        branches.create(self.root, "Long ending")
        second = self.later()
        second_files = inventory(self.root)
        (self.root / "Opening.txt").write_text("third")
        third = core.record(self.root)[0]
        third_files = inventory(self.root)
        branches.switch(self.root, "main")
        (self.root / "Research.txt").write_bytes(b"unfinished research")
        work = inventory(self.root)
        before = self.management()
        self.cli("branch", "--remove", "Long ending", "--preview")
        self.assertEqual(self.management(), before)
        self.cli("branch", "--remove", "Long ending")
        self.assertNotIn('"Long ending"', self.cli("branch"))
        self.assertEqual(branches.removed(self.root), [("Long ending", third)])
        self.assertEqual(inventory(self.root), work)
        self.assertEqual(core.baseline(self.root)[0], self.first)
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        self.copied(second, second_files, "Intermediate")
        self.copied(third, third_files, "Removed tip")
        output = self.cli("history", "--all")
        self.assertIn(second, output)
        self.assertIn(third, output)
        self.assertIn('Retained after branch removal: "Long ending"', output)
        self.cli("branch", "Long ending", "--stay")
        self.assertEqual(names.resolve(self.root, "Long ending"), self.first)
        self.assertEqual(branches.removed(self.root), [("Long ending", third)])
        self.cli("branch", "Recovered direction", "--id", third, "--stay")
        self.assertEqual(core.reference(self.root, branches.ref_for("Recovered direction")), third)

    def test_integrated_removal_and_inactive_main_need_no_duplicate_marker(self):
        branches.create(self.root, "Alternative")
        self.later()
        branches.switch(self.root, "main")
        merging.prepare(self.root, "Alternative")
        merging.complete(self.root)
        self.cli("branch", "--remove", "Alternative")
        self.assertEqual(branches.removed(self.root), [])
        branches.create(self.root, "Book")
        self.cli("branch", "--remove", "main")
        self.assertEqual(branches.removed(self.root), [])
        self.cli("branch", "main", "--stay")
        self.assertEqual(len(branches.listing(self.root)), 2)

    def test_removal_missing_ancestor_payload_or_transaction_failure_keeps_branch(self):
        branches.create(self.root, "Alternative")
        intermediate = self.later()
        (self.root / "Opening.txt").write_text("last")
        tip = core.record(self.root)[0]
        branches.switch(self.root, "main")
        seal = core.reference(self.root, core.VERSIONS + intermediate)
        core.git(self.root, "update-ref", "-d", core.VERSIONS + intermediate)
        self.cli("branch", "--remove", "Alternative", ok=False)
        self.assertEqual(core.reference(self.root, branches.ref_for("Alternative")), tip)
        core.git(self.root, "update-ref", core.VERSIONS + intermediate, seal)
        with mock.patch.object(branches, "transaction", side_effect=OSError("transaction unavailable")):
            with self.assertRaises(OSError): branches.mutate(self.root, "remove", "Alternative")
        self.assertEqual(core.reference(self.root, branches.ref_for("Alternative")), tip)
        self.assertEqual(branches.removed(self.root), [])
        blob = core.snapshot(self.root, intermediate)[0]["Opening.txt"][1]
        payload = self.root / ".git/objects" / blob[:2] / blob[2:]
        payload.unlink()
        self.cli("branch", "--remove", "Alternative", ok=False)
        self.assertEqual(core.reference(self.root, branches.ref_for("Alternative")), tip)

    def test_rename_atomic_failure_lost_ack_and_recovery_context_stays_historical(self):
        branches.create(self.root, "Alternative")
        (self.root / "Opening.txt").write_text("unfinished")
        branches.switch(self.root, "main", leave_work=True)
        recovery = restoration.read_operation(self.root)["protection"]
        metadata = core.capture(self.root, recovery)[2]
        with mock.patch.object(branches, "transaction", side_effect=OSError("failed transaction")):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "Alternative", "New")
        self.assertEqual(core.reference(self.root, branches.ref_for("Alternative")), self.first)
        self.assertIsNone(core.reference(self.root, branches.ref_for("New")))
        original = branches.transaction
        def lose_ack(*args):
            original(*args)
            raise OSError("lost acknowledgement")
        with mock.patch.object(branches, "transaction", side_effect=lose_ack):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "Alternative", "New")
        self.assertEqual(core.reference(self.root, branches.ref_for("New")), self.first)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Alternative")))
        self.cli("branch", "Alternative", "--stay")
        self.assertEqual(core.capture(self.root, recovery)[2], metadata)
        self.assertIn("Historical branch name:", self.cli("history", "--all"))

    def test_earlier_named_entry_protects_unfinished_work_and_stay_never_loads(self):
        self.cli("name", "First draft", "--id", self.first)
        later = self.later()
        (self.root / "Research.txt").write_bytes(b"unfinished\0\xff")
        (self.root / "Unfinished folder").mkdir()
        work = inventory(self.root)
        before = self.management()
        output = self.cli("branch", "Earlier", "--from", "First draft", "--preview")
        self.assertIn("Blocked", output)
        self.assertEqual(self.management(), before)
        self.cli("branch", "Earlier", "--from", "First draft", ok=False)
        self.assertEqual(self.management(), before)
        self.cli("branch", "Inspect later", "--from", "First draft", "--stay")
        self.assertEqual(inventory(self.root), work)
        self.assertEqual(branches.current(self.root), core.MAIN)
        self.cli("branch", "Earlier", "--from", "First draft", "--leave-work")
        self.assertEqual(inventory(self.root), self.original)
        self.assertEqual(core.reference(self.root, core.MAIN), later)
        self.assertEqual(core.baseline(self.root)[0], self.first)
        recovery = restoration.read_operation(self.root)["protection"]
        self.copied(recovery, work, "Unfinished")
        self.cli("branch", "Recovery is not development", "--id", recovery, "--stay", ok=False)
        (self.root / "Opening.txt").write_bytes(b"earlier alternative")
        new = core.record(self.root)[0]
        self.assertEqual(core.text(core.git(self.root, "rev-parse", new + "^")), self.first)
        self.assertEqual(core.reference(self.root, core.MAIN), later)

    def test_same_identity_creation_carries_work_but_different_identity_does_not(self):
        (self.root / "Opening.txt").write_text("unfinished")
        work = inventory(self.root)
        self.cli("branch", "Stay", "--from", "main", "--stay")
        self.cli("branch", "Same", "--from", "main")
        self.assertEqual(inventory(self.root), work)
        self.assertEqual(core.recovery_history(self.root), [])
        self.cli("record")
        self.cli("restore", "--id", self.first, "--all")
        identical_tree = core.record(self.root)[0]
        self.assertNotEqual(identical_tree, self.first)
        (self.root / "Research.txt").write_text("new work")
        self.cli("branch", "Different ID", "--id", self.first, ok=False)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Different ID")))

    def test_coverage_refusals_precede_creation_and_stay_keeps_excluded_work(self):
        self.cli("exclude", "Research.txt")
        omitted = core.record(self.root)[0]
        (self.root / "Research.txt").write_bytes(b"excluded private")
        work = inventory(self.root)
        self.cli("branch", "Blocked", "--id", self.first, ok=False)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Blocked")))
        self.assertEqual(inventory(self.root), work)
        self.cli("branch", "Earlier stored", "--id", self.first, "--stay")
        self.assertEqual(inventory(self.root), work)
        self.cli("include", "Research.txt")
        self.cli("record")
        self.cli("branch", "Omission", "--id", omitted, "--leave-work", ok=False)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Omission")))
        self.cli("exclude", "Research.txt")
        self.cli("record")
        self.cli("branch", "Omission", "--id", omitted)
        self.assertEqual((self.root / "Research.txt").read_bytes(), b"excluded private")
        self.assertEqual(coverage.current(self.root), {"Research.txt": "exclude"})

    def test_failed_protection_and_pre_receipt_interruption_do_not_write_contents(self):
        self.later()
        (self.root / "Research.txt").write_text("unfinished")
        work = inventory(self.root)
        with mock.patch.object(restoration, "capture_recovery", side_effect=OSError("protection failed")):
            with self.assertRaises(OSError): branches.create(self.root, "Earlier", identity=self.first, leave_work=True)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Earlier")))
        self.assertEqual(inventory(self.root), work)
        write = core.write_json
        def fail_receipt(path, value):
            if path.name == "restore.json": raise OSError("receipt unavailable")
            return write(path, value)
        with mock.patch.object(core, "write_json", side_effect=fail_receipt):
            with self.assertRaises(OSError): branches.create(self.root, "Earlier", identity=self.first, leave_work=True)
        self.assertEqual(core.reference(self.root, branches.ref_for("Earlier")), self.first)
        self.assertEqual(branches.current(self.root), core.MAIN)
        self.assertEqual(inventory(self.root), work)
        self.cli("switch", "Earlier", "--leave-work")
        self.assertEqual(inventory(self.root), self.original)

    def test_real_killed_earlier_entry_continues_fixed_source_after_label_reuse(self):
        names.mutate(self.root, "assign", "Draft", identity=self.first)
        self.later()
        (self.root / "Research.txt").write_text("unfinished")
        work = inventory(self.root)
        script = '''import os,signal,sys
from pathlib import Path
from pvm import branches
root=Path(sys.argv[1]); replace=os.replace
def kill(source,target):
    replace(source,target)
    if root in Path(target).parents and root/'.git' not in Path(target).parents:
        os.kill(os.getpid(),signal.SIGKILL)
os.replace=kill
branches.create(root,'Earlier',source='Draft',leave_work=True)
'''
        p = subprocess.run([sys.executable, "-c", script, str(self.root)], cwd=CHECKOUT, capture_output=True)
        self.assertEqual(p.returncode, -signal.SIGKILL, p.stderr)
        operation = restoration.read_operation(self.root)
        self.copied(operation["protection"], work, "Before kill")
        names.mutate(self.root, "rename", "Draft", to="Original")
        names.mutate(self.root, "assign", "Draft", source="main")
        self.cli("branch", "--remove", "Earlier", ok=False)
        self.cli("branch", "--rename", "main", "--to", "Blocked", ok=False)
        self.assertNotEqual(core.git(self.root, "add", "-A", check=False).returncode, 0)
        (self.root / "Opening.txt").write_text("later edit")
        later = inventory(self.root)
        self.cli("switch", "--continue")
        receipt = restoration.read_operation(self.root)
        self.copied(receipt["recoveries"][-1], later, "Later recovery")
        self.assertEqual(core.baseline(self.root)[0], self.first)
        self.assertEqual(inventory(self.root), self.original)

    def test_killed_removal_transaction_is_atomic_and_keeps_unique_development(self):
        branches.create(self.root, "Alternative")
        tip = self.later()
        expected = inventory(self.root)
        branches.switch(self.root, "main")
        script = '''import os,signal,sys
from pathlib import Path
from pvm import branches
root=Path(sys.argv[1]); transaction=branches.transaction
def kill(*args):
    transaction(*args)
    os.kill(os.getpid(),signal.SIGKILL)
branches.transaction=kill
branches.mutate(root,'remove','Alternative')
'''
        p = subprocess.run([sys.executable, "-c", script, str(self.root)], cwd=CHECKOUT, capture_output=True)
        self.assertEqual(p.returncode, -signal.SIGKILL, p.stderr)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Alternative")))
        self.assertEqual(branches.removed(self.root), [("Alternative", tip)])
        self.copied(tip, expected, "After killed removal")
        self.assertEqual(inventory(self.root), self.original)
        self.cli("record")

    def test_current_rename_interruption_continuity_and_cleanup_never_replays_work(self):
        (self.root / "Opening.txt").write_text("unfinished before rename")
        before = inventory(self.root)
        transaction = branches.transaction
        def interrupt(*args):
            result = transaction(*args)
            if branches.current(self.root) != core.MAIN:
                raise OSError("after context publication")
            return result
        with mock.patch.object(branches, "transaction", side_effect=interrupt):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "main", "Book")
        self.assertEqual(branches.current(self.root), branches.ref_for("Book"))
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)
        self.assertEqual(core.reference(self.root, branches.ref_for("Book")), self.first)
        self.assertEqual(inventory(self.root), before)
        self.assertIn("Pending branch rename", self.cli("branch"))
        self.cli("record", ok=False)
        self.cli("exclude", "Research.txt", ok=False)
        self.cli("branch", "--remove", "main", ok=False)
        (self.root / "Research.txt").write_text("later work")
        later = inventory(self.root)
        cleanup = restoration.cleanup
        def lose_ack(*args):
            cleanup(*args)
            raise OSError("cleanup acknowledgement lost")
        with mock.patch.object(restoration, "cleanup", side_effect=lose_ack):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "main", "Book")
        self.assertIsNone(core.reference(self.root, core.MAIN))
        self.assertEqual(branches.rename_pending(self.root)["state"], "completed")
        self.cli("branch", "--rename", "main", "--to", "Book")
        self.assertIsNone(branches.rename_pending(self.root))
        self.assertEqual(inventory(self.root), later)
        self.assertEqual(core.baseline(self.root)[0], self.first)
        self.assertEqual(core.recovery_history(self.root), [])

    def test_unborn_rename_and_corrupt_rename_receipt_refuse_without_working_changes(self):
        fresh = self.base / "Fresh"
        fresh.mkdir()
        core.init(fresh)
        with self.assertRaisesRegex(core.Error, "initial version"):
            branches.mutate(fresh, "rename", "main", "Book")
        self.assertEqual(core.read_json(fresh / ".git/pvm/project.json"), core.FORMAT)
        before = inventory(self.root)
        core.write_json(self.root / ".git/pvm/branch-rename.json", {"state": "completed"})
        self.cli("record", ok=False)
        self.cli("branch", "--rename", "main", "--to", "Book", ok=False)
        self.assertEqual(inventory(self.root), before)

    def test_pending_current_rename_rechecks_a_later_shared_name_collision(self):
        with mock.patch.object(branches, "transaction", side_effect=OSError("before publication")):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "main", "Book")
        # Naming is independent and preceding clients do not know the rename receipt.
        names.mutate(self.root, "assign", "Book", identity=self.first)
        before = inventory(self.root)
        self.cli("branch", "--rename", "main", "--to", "Book", ok=False)
        self.assertEqual(branches.current(self.root), core.MAIN)
        self.assertIsNone(core.reference(self.root, branches.ref_for("Book")))
        self.assertEqual(names.resolve(self.root, "Book"), self.first)
        self.assertEqual(inventory(self.root), before)
        names.mutate(self.root, "remove", "Book")
        self.cli("branch", "--rename", "main", "--to", "Book")
        self.assertEqual(branches.current(self.root), branches.ref_for("Book"))

    def test_interrupted_current_case_rename_keeps_retry_guidance_discoverable(self):
        branches.create(self.root, "Essay")
        transaction = branches.transaction
        def interrupt(*args):
            transaction(*args)
            raise OSError("after context publication")
        with mock.patch.object(branches, "transaction", side_effect=interrupt):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "Essay", "ESSAY")
        output = self.cli("branch")
        self.assertIn('"Essay" -> "ESSAY"', output)
        self.assertIn(self.first, output)
        self.cli("branch", "--rename", "Essay", "--to", "ESSAY")
        self.assertIn('* "ESSAY"', self.cli("branch"))
        self.assertEqual(inventory(self.root), self.original)
