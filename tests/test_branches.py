"""Branch journeys and interrupted working/context handoff in disposable projects."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class BranchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-branches-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "intro.txt").write_bytes(b"Original\r\n")
        (self.root / "notes.txt").write_bytes(b"Research\n")
        (self.root / "empty").mkdir()
        self.first = core.record(self.root, "Main draft")[0]
        self.original = inventory(self.root)
        self.alt = branches.ref_for("Alternative ending")

    def cli(self, *args, ok=True, cwd=None):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=cwd or self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def two_branches(self):
        branches.create(self.root, "Alternative ending")
        (self.root / "intro.txt").write_bytes(b"Alternative\0\xff")
        (self.root / "intro.txt").chmod(0o755)
        (self.root / "notes.txt").unlink()
        (self.root / "notes.txt").mkdir()
        (self.root / "notes.txt/detail").write_text("Different structure")
        (self.root / "alternative only").mkdir()
        identity = core.record(self.root, "Alternative draft")[0]
        self.alternative = inventory(self.root)
        return identity

    def unfinished(self):
        (self.root / "intro.txt").write_bytes(b"Unfinished, not recorded\n")
        (self.root / "new notes").write_text("Unrecorded addition")
        (self.root / "empty").rmdir()
        return inventory(self.root)

    def all_bytes(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def assert_context(self, branch, identity):
        self.assertEqual(branches.current(self.root), branch)
        self.assertEqual(core.baseline(self.root)[0], identity)
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)

    def retained(self, identity, expected, name):
        core.copy_version(self.root, identity, self.base / name)
        self.assertEqual(inventory(self.base / name), expected)

    def fail_working_write(self):
        replace = os.replace
        def fail(source, target):
            replace(source, target)
            if self.root in Path(target).parents and self.root / ".git" not in Path(target).parents:
                raise OSError("Injected working-write interruption")
        return mock.patch.object(restoration.os, "replace", side_effect=fail)

    def test_creation_keeps_unfinished_work_and_advances_only_new_branch(self):
        before = self.unfinished()
        index = (self.root / ".git/index").read_bytes()
        self.cli("branch", "Alternative ending", "--stay")
        self.assert_context(core.MAIN, self.first)
        self.cli("branch", "  New   direction  ")
        new = branches.ref_for("New direction")
        self.assert_context(new, self.first)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(core.recovery_history(self.root), [])
        self.cli("record", "--description", "Continue unfinished work here")
        recorded = core.reference(self.root, new)
        self.assertNotEqual(recorded, self.first)
        self.assertEqual(core.reference(self.root, self.alt), self.first)
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)
        self.assertEqual(core.text(core.git(self.root, "rev-parse", recorded + "^")), self.first)
        self.assertIn('* "New direction"', self.cli("branch").stdout)

    def test_names_collisions_and_first_recording_boundary(self):
        self.cli("branch", "Résumé", "--stay")
        before = self.all_bytes()
        for name in (" RE\u0301SUME\u0301 ", " MAIN ", "", "bad\nname", "x" * 101):
            self.cli("branch", name, ok=False)
            self.assertEqual(self.all_bytes(), before)
        self.cli("branch", "Resume", "--stay")
        self.cli("branch", "Résumé!", "--stay")
        fresh = self.base / "Fresh"
        fresh.mkdir()
        self.cli("init", cwd=fresh)
        self.cli("branch", "Unborn alternative", cwd=fresh, ok=False)
        self.assertIn("no recorded version", self.cli("branch", cwd=fresh).stdout)
        self.assertIsNone(core.reference(fresh, core.CURRENT))
        self.assertEqual(core.read_json(fresh / ".git/pvm/project.json"), core.FORMAT)

    def test_clean_switch_round_trip_and_restore_on_branch(self):
        second = self.two_branches()
        self.cli("switch", "MAIN")
        self.assert_context(core.MAIN, self.first)
        self.assertEqual(inventory(self.root), self.original)
        self.assertNotIn(second, self.cli("history").stdout)
        self.cli("switch", " alternative  ENDING ", cwd=self.root / "empty")
        self.assert_context(self.alt, second)
        self.assertEqual(inventory(self.root), self.alternative)
        self.cli("restore", "--id", self.first, "--only", "intro.txt")
        self.assert_context(self.alt, second)
        self.cli("record", "--description", "Restore earlier introduction here")
        third = core.reference(self.root, self.alt)
        self.assertEqual(core.text(core.git(self.root, "rev-parse", third + "^")), second)
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)

    def test_dirty_same_position_pause_preview_and_same_branch_noop(self):
        branches.create(self.root, "Alternative ending", stay=True)
        before = self.unfinished()
        management = self.all_bytes()
        self.assertIn("Blocked", self.cli("switch", "Alternative ending", "--preview").stdout)
        self.cli("switch", "Alternative ending", ok=False)
        self.assertEqual(self.all_bytes(), management)
        self.assertIsNone(restoration.read_operation(self.root))
        self.cli("switch", "main", "--leave-work")
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(self.all_bytes(), management)
        self.cli("switch", "Alternative ending", "--leave-work")
        self.assertEqual(inventory(self.root), self.original)
        self.assert_context(self.alt, self.first)

    def test_leave_work_recovery_return_does_not_replay_and_preview_rechecks(self):
        second = self.two_branches()
        self.unfinished()
        before_preview = self.all_bytes()
        self.cli("switch", "main", "--leave-work", "--preview")
        self.assertEqual(self.all_bytes(), before_preview)
        (self.root / "later save").write_text("After preview")
        before = inventory(self.root)
        self.cli("switch", "main", "--leave-work")
        operation = restoration.read_operation(self.root)
        recovery = operation["protection"]
        self.assertEqual(core.capture(self.root, recovery)[2]["branch"], self.alt)
        self.assertEqual(core.capture(self.root, recovery)[2]["purpose"], "before-switch")
        self.retained(recovery, before, "Original unfinished work")
        self.assertEqual(inventory(self.root), self.original)
        result = self.cli("switch", "Alternative ending")
        self.assertIn(recovery, result.stdout)
        self.assertEqual(inventory(self.root), self.alternative)
        self.assert_context(self.alt, second)
        self.cli("restore", "--id", recovery, "--all")
        self.assertEqual(inventory(self.root), before)
        self.assert_context(self.alt, second)

    def test_refusals_for_unknown_destination_staging_and_failed_protection(self):
        second = self.two_branches()
        before = self.unfinished()
        self.cli("switch", "Typo", "--leave-work", ok=False)
        self.assertIsNone(restoration.read_operation(self.root))
        core.git(self.root, "add", "intro.txt")
        staged = (self.root / ".git/index").read_bytes()
        self.cli("switch", "main", "--leave-work", ok=False)
        self.cli("branch", "Blocked", ok=False)
        self.assertEqual((self.root / ".git/index").read_bytes(), staged)
        self.assertEqual(inventory(self.root), before)
        core.git(self.root, "read-tree", core.commit_info(self.root, second)[0])
        call = core.git
        def fail(root, *args, **kwargs):
            if args[0] == "update-ref" and args[1].startswith(core.RECOVERIES):
                raise core.Error("Protection unavailable")
            return call(root, *args, **kwargs)
        with mock.patch.object(core, "git", side_effect=fail):
            with self.assertRaisesRegex(core.Error, "Protection unavailable"):
                branches.switch(self.root, "main", leave_work=True)
        self.assertEqual(inventory(self.root), before)
        self.assertIsNone(restoration.read_operation(self.root))
        self.assert_context(self.alt, second)

    def test_partial_switch_continuation_protects_later_edits(self):
        second = self.two_branches()
        before = self.unfinished()
        with self.fail_working_write():
            with self.assertRaises(OSError):
                branches.switch(self.root, "main", leave_work=True)
        pending = restoration.read_operation(self.root)
        self.assertEqual(pending["state"], "active")
        self.assertEqual(branches.current(self.root), self.alt)
        self.assertEqual(core.reference(self.root, core.CURRENT), second)
        self.assertEqual(core.index_entries(self.root), core.files_only(core.snapshot(self.root, second)[0]))
        for command in (("record",), ("branch", "Blocked"), ("restore", "--id", self.first, "--all"),
                        ("restore", "--continue"), ("switch", "Alternative ending")):
            self.cli(*command, ok=False)
        self.assertIn("partly applied", self.cli("status", ok=False).stdout)
        (self.root / "intro.txt").write_text("Later edit after interruption")
        later = inventory(self.root)
        self.cli("switch", "--continue")
        completed = restoration.read_operation(self.root)
        self.assertEqual(completed["protection"], pending["protection"])
        self.retained(completed["protection"], before, "Original protection")
        self.retained(completed["recoveries"][-1], later, "Continuation protection")
        self.assertEqual(inventory(self.root), self.original)
        self.assert_context(core.MAIN, self.first)

    def test_stop_partial_switch_leaves_files_and_outgoing_context(self):
        second = self.two_branches()
        before = self.unfinished()
        with self.fail_working_write():
            with self.assertRaises(OSError):
                branches.switch(self.root, "main", leave_work=True)
        partial = inventory(self.root)
        self.cli("switch", "--stop")
        self.assertEqual(inventory(self.root), partial)
        self.assert_context(self.alt, second)
        self.retained(restoration.read_operation(self.root)["protection"], before, "Protected")
        self.cli("record", "--description", "Deliberately keep inspected partial contents")

    def test_interrupted_index_handoff_preserves_later_edits(self):
        self.two_branches()
        before = self.unfinished()
        replace = os.replace
        def fail(source, target):
            replace(source, target)
            if Path(target) == self.root / ".git/index":
                raise OSError("Interrupted after index handoff")
        with mock.patch.object(core.os, "replace", side_effect=fail):
            with self.assertRaisesRegex(OSError, "index handoff"):
                branches.switch(self.root, "main", leave_work=True)
        pending = restoration.read_operation(self.root)
        self.assertEqual(pending["state"], "applied")
        self.cli("switch", "--stop", ok=False)
        self.assertIn("context handoff", self.cli("status", ok=False).stderr)
        (self.root / "intro.txt").write_text("New work after verified application")
        later = inventory(self.root)
        self.cli("switch", "--continue")
        self.assertEqual(inventory(self.root), later)
        self.assert_context(core.MAIN, self.first)
        self.retained(pending["protection"], before, "Protected before switch")

    def test_interrupted_context_publication_and_lost_ack_do_not_replay(self):
        self.two_branches()
        transaction = branches.transaction
        def fail(*args):
            transaction(*args)
            raise OSError("Interrupted after context publication")
        with mock.patch.object(branches, "transaction", side_effect=fail):
            with self.assertRaises(OSError):
                branches.switch(self.root, "main")
        self.assertEqual(restoration.read_operation(self.root)["state"], "applied")
        (self.root / "intro.txt").write_text("Later work")
        later = inventory(self.root)
        write = core.write_json
        def lose_ack(path, value):
            write(path, value)
            if path.name == "restore.json" and value["state"] == "completed":
                raise OSError("Lost acknowledgement")
        with mock.patch.object(core, "write_json", side_effect=lose_ack):
            with self.assertRaises(OSError):
                restoration.continue_restore(self.root, switching=True)
        self.cli("switch", "--continue")
        self.assertEqual(inventory(self.root), later)
        self.assert_context(core.MAIN, self.first)
        self.assertFalse((self.root / ".git/index.lock").exists())

    def test_real_killed_switch_keeps_recovery_and_blocks_git_writer(self):
        self.two_branches()
        before = self.unfinished()
        script = '''
import os, signal, sys
from pathlib import Path
from pvm import branches
root = Path(sys.argv[1]); replace = os.replace
def kill(source, target):
    replace(source, target)
    if root in Path(target).parents and root / '.git' not in Path(target).parents:
        os.kill(os.getpid(), signal.SIGKILL)
os.replace = kill
branches.switch(root, 'main', leave_work=True)
'''
        result = subprocess.run([sys.executable, "-c", script, str(self.root)], cwd=CHECKOUT, capture_output=True)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        operation = restoration.read_operation(self.root)
        self.retained(operation["protection"], before, "Killed switch recovery")
        self.assertNotEqual(core.git(self.root, "add", "-A", check=False).returncode, 0)
        self.cli("switch", "--continue")
        self.assert_context(core.MAIN, self.first)
        self.assertEqual(inventory(self.root), self.original)

    def test_outside_branch_changes_and_pending_record_are_not_adopted(self):
        second = self.two_branches()
        with mock.patch.object(restoration, "apply_contents", side_effect=OSError("Before working writes")):
            with self.assertRaises(OSError):
                branches.switch(self.root, "main")
        core.git(self.root, "update-ref", core.MAIN, second)
        before = inventory(self.root)
        self.cli("switch", "--continue", ok=False)
        self.assertEqual(inventory(self.root), before)
        core.git(self.root, "update-ref", core.MAIN, self.first)
        self.cli("switch", "--stop")
        branches.create(self.root, "Same position", stay=True)
        core.git(self.root, "symbolic-ref", "HEAD", branches.ref_for("Same position"))
        self.cli("record", ok=False)
        self.cli("switch", "main", ok=False)
        core.git(self.root, "symbolic-ref", "HEAD", self.alt)
        (self.root / "intro.txt").write_text("New alternative work")
        with mock.patch.object(core, "finish_record", side_effect=OSError("Record prepared")):
            with self.assertRaises(OSError):
                core.record(self.root)
        self.cli("branch", "Blocked", ok=False)
        self.cli("switch", "main", "--leave-work", ok=False)
        self.cli("record")
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)
        self.assertNotEqual(core.reference(self.root, self.alt), second)

    def test_pending_restore_blocks_branch_actions_and_creation_failure_is_not_partial(self):
        self.two_branches()
        with mock.patch.object(restoration, "apply_contents", side_effect=OSError("Paused restore")):
            with self.assertRaises(OSError):
                restoration.restore(self.root, self.first)
        self.cli("branch", "Blocked", ok=False)
        self.cli("switch", "main", ok=False)
        self.cli("switch", "--continue", ok=False)
        self.cli("restore", "--stop")
        old = branches.current(self.root)
        before = inventory(self.root)
        with mock.patch.object(branches, "transaction", side_effect=core.Error("Publication failed")):
            with self.assertRaises(core.Error):
                branches.create(self.root, "Failed creation")
        self.assertIsNone(core.reference(self.root, branches.ref_for("Failed creation")))
        self.assertEqual(branches.current(self.root), old)
        self.assertEqual(inventory(self.root), before)

    def test_two_branches_can_record_the_same_git_version_identity(self):
        branches.create(self.root, "Alternative ending")
        run = subprocess.run
        def fixed_date(command, **kwargs):
            if "commit-tree" in command:
                kwargs["env"] = dict(kwargs["env"], GIT_AUTHOR_DATE="1700000000 +0000", GIT_COMMITTER_DATE="1700000000 +0000")
            return run(command, **kwargs)
        with mock.patch.object(core.subprocess, "run", side_effect=fixed_date):
            (self.root / "intro.txt").write_text("Same edit on both branches")
            first_result = core.record(self.root, "Same description")[0]
            seal = core.reference(self.root, core.VERSIONS + first_result)
            branches.switch(self.root, "main")
            (self.root / "intro.txt").write_text("Same edit on both branches")
            second_result = core.record(self.root, "Same description")[0]
        self.assertEqual(first_result, second_result)
        self.assertEqual(core.reference(self.root, core.VERSIONS + first_result), seal)
        self.assertEqual(core.reference(self.root, core.MAIN), first_result)
        self.assertEqual(core.reference(self.root, self.alt), first_result)
        self.assertEqual(core.baseline(self.root)[0], first_result)
        self.assertFalse((self.root / ".git/pvm/record.json").exists())
