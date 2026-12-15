"""Disposable restoration exercises with independent byte/structure inventories."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import core, restoration
from test_loop import inventory


CHECKOUT = Path(__file__).resolve().parents[1]


class RestorationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-restore-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "chapter").mkdir()
        (self.root / "chapter/intro.txt").write_bytes(b"Original\r\n")
        (self.root / "chapter/outline.txt").write_bytes(b"Plan\n")
        (self.root / "chapter/empty folder").mkdir()
        (self.root / "outside.txt").write_bytes(b"Outside first\n")
        self.original = inventory(self.root)
        self.first = core.record(self.root, "First draft")[0]
        (self.root / "chapter/intro.txt").write_bytes(b"Recorded revision\n")
        (self.root / "outside.txt").write_bytes(b"Outside recorded\n")
        self.latest = core.record(self.root, "Latest draft")[0]
        self.index = (self.root / ".git/index").read_bytes()

    def edit(self):
        (self.root / "chapter/intro.txt").write_bytes(b"Unfinished\0binary\xff")
        (self.root / "chapter/intro.txt").chmod(0o755)
        (self.root / "chapter/outline.txt").unlink()
        (self.root / "chapter/new.txt").write_bytes(b"New unrecorded notes\n")
        (self.root / "chapter/new empty folder").mkdir()
        (self.root / "outside.txt").write_bytes(b"Unrelated unfinished work\n")
        return inventory(self.root)

    def cli(self, *args, ok=True, cwd=None):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=cwd or self.root,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def unchanged_context(self):
        self.assertEqual(core.reference(self.root, core.CURRENT), self.latest)
        self.assertEqual(core.reference(self.root, core.MAIN), self.latest)
        self.assertEqual((self.root / ".git/index").read_bytes(), self.index)
        self.assertEqual([i for i, _ in core.history(self.root)], [self.latest, self.first])

    def retained(self, identity, expected, name="recovered"):
        target = core.copy_version(self.root, identity, self.base / name)
        self.assertEqual(inventory(target), expected)

    def fail_after_first_replacement(self):
        replace = os.replace
        def fail(source, destination):
            replace(source, destination)
            if self.root in Path(destination).parents and self.root / ".git" not in Path(destination).parents:
                raise core.Error("Injected failure after working replacement")
        return mock.patch.object(restoration.os, "replace", side_effect=fail)

    def test_selected_restore_preserves_unrelated_work_and_recovery_round_trip(self):
        before = self.edit()
        result = self.cli("restore", "--id", self.first, "--only", "chapter", cwd=self.root / "chapter")
        self.assertIn("Result remains unrecorded", result.stdout)
        expected = {p: v for p, v in before.items() if not (p == "chapter" or p.startswith("chapter/"))}
        expected.update({p: v for p, v in self.original.items() if p == "chapter" or p.startswith("chapter/")})
        self.assertEqual(inventory(self.root), expected)
        operation = restoration.read_operation(self.root)
        recovery = operation["protection"]
        self.unchanged_context()
        self.retained(recovery, before)
        self.assertNotIn(recovery, self.cli("history").stdout)
        self.assertIn(recovery, self.cli("history", "--all").stdout)
        self.assertIn("Kind: recovery", self.cli("show", "--id", recovery).stdout)
        self.cli("restore", "--id", recovery, "--only", "chapter")
        self.assertEqual(inventory(self.root), before)
        self.assertIsNotNone(core.reference(self.root, core.RECOVERIES + recovery))
        self.unchanged_context()

    def test_clean_protection_reuse_noop_and_deliberate_development_record(self):
        (self.root / "outside.txt").write_bytes(b"Unrelated work remains\n")
        operation = restoration.restore(self.root, self.first, ["chapter/intro.txt"])
        self.assertEqual(operation["protection"], self.latest)
        self.assertEqual(operation["recoveries"], [])
        self.assertEqual((self.root / "outside.txt").read_bytes(), b"Unrelated work remains\n")
        self.assertIsNone(restoration.restore(self.root, self.first, ["chapter/intro.txt"]))
        self.assertEqual(core.recovery_history(self.root), [])
        self.unchanged_context()
        recorded = core.record(self.root, "Keep the earlier introduction")[0]
        self.assertEqual(core.text(core.git(self.root, "rev-parse", recorded + "^")), self.latest)

    def test_preview_is_read_only_and_execution_rechecks_actual_contents(self):
        before = self.edit()
        def all_files():
            return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        files = all_files()
        preview = self.cli("restore", "--id", self.first, "--only", "chapter", "--preview")
        self.assertIn('removed "chapter/new.txt"', preview.stdout)
        self.assertIn('added "chapter/outline.txt"', preview.stdout)
        self.assertIn("recovery of covered project contents", preview.stdout)
        self.assertEqual(all_files(), files)
        self.assertEqual(inventory(self.root), before)
        (self.root / "chapter/new.txt").write_text("Edited after preview\n")
        actual = inventory(self.root)
        operation = restoration.restore(self.root, self.first, ["chapter"])
        self.retained(operation["protection"], actual)

    def test_whole_restore_captures_file_directory_changes_and_absence(self):
        self.edit()
        (self.root / "chapter/intro.txt").unlink()
        (self.root / "chapter/intro.txt").mkdir()
        (self.root / "chapter/intro.txt/nested.bin").write_bytes(bytes(range(256)))
        (self.root / "chapter/empty folder").rmdir()
        (self.root / "chapter/empty folder").write_text("Now a file")
        before = inventory(self.root)
        operation = restoration.restore(self.root, self.first)
        self.assertEqual(inventory(self.root), self.original)
        self.retained(operation["protection"], before)
        restoration.restore(self.root, operation["protection"])
        self.assertEqual(inventory(self.root), before)
        self.unchanged_context()

    def test_selected_known_absence_and_repeatable_scopes(self):
        before = self.edit()
        self.cli("restore", "--id", self.first, "--only", "chapter/new.txt", "--only", "chapter/intro.txt")
        self.assertFalse((self.root / "chapter/new.txt").exists())
        self.assertFalse((self.root / "chapter/outline.txt").exists())
        recovery = restoration.read_operation(self.root)["protection"]
        self.retained(recovery, before)
        self.cli("restore", "--id", recovery, "--only", "chapter/outline.txt")
        self.assertFalse((self.root / "chapter/outline.txt").exists())

    def test_invalid_scope_parent_obstruction_and_outside_staging_do_not_write(self):
        self.edit()
        before = inventory(self.root)
        for args in (("--id", self.first), ("--id", self.first, "--all", "--only", "chapter"),
                     ("--id", self.first, "--only", "../outside"), ("--id", self.first, "--only", ".git"),
                     ("--id", self.first, "--only", "unknown"), ("--continue", "--all")):
            self.cli("restore", *args, ok=False)
            self.assertEqual(inventory(self.root), before)
        for child in (self.root / "chapter").iterdir():
            child.rmdir() if child.is_dir() else child.unlink()
        (self.root / "chapter").rmdir()
        (self.root / "chapter").write_text("Unselected parent is a file")
        blocked = inventory(self.root)
        self.assertIn("unselected parent", self.cli("restore", "--id", self.first, "--only", "chapter/intro.txt", ok=False).stderr)
        self.assertEqual(inventory(self.root), blocked)
        core.git(self.root, "add", "outside.txt")
        index = (self.root / ".git/index").read_bytes()
        self.cli("restore", "--id", self.first, "--all", ok=False)
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(core.recovery_history(self.root), [])

    def test_failed_source_and_protection_prevent_working_writes(self):
        before = self.edit()
        with mock.patch.object(core, "verify_payloads", side_effect=core.Error("Source unavailable")):
            with self.assertRaisesRegex(core.Error, "Source unavailable"):
                restoration.restore(self.root, self.first)
        git = core.git
        def reject(root, *args, **kwargs):
            if args[0] == "update-ref" and args[1].startswith(core.RECOVERIES):
                raise core.Error("Protection publication failed")
            return git(root, *args, **kwargs)
        with mock.patch.object(core, "git", side_effect=reject):
            with self.assertRaisesRegex(core.Error, "Protection publication failed"):
                restoration.restore(self.root, self.first)
        self.assertEqual(inventory(self.root), before)
        self.assertIsNone(restoration.read_operation(self.root))
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.unchanged_context()

    def test_partial_failure_continue_protects_later_edits_separately(self):
        before = self.edit()
        with self.fail_after_first_replacement():
            with self.assertRaisesRegex(core.Error, "Injected"):
                restoration.restore(self.root, self.first, ["chapter"])
        pending = restoration.read_operation(self.root)
        self.assertEqual(pending["state"], "active")
        self.assertEqual(core.capture(self.root, pending["protection"])[2]["purpose"], "before-restore")
        self.retained(pending["protection"], before, "original protection")
        self.cli("record", ok=False)
        status = self.cli("status", ok=False)
        self.assertIn("partly applied", status.stdout)
        self.cli("history", "--all")
        (self.root / "chapter/intro.txt").write_text("Later edit after interruption")
        (self.root / "chapter/later.txt").write_text("New after interruption")
        later = inventory(self.root)
        self.cli("restore", "--continue")
        completed = restoration.read_operation(self.root)
        self.assertEqual(completed["protection"], pending["protection"])
        self.assertEqual(len(completed["recoveries"]), 2)
        self.assertEqual(core.capture(self.root, completed["recoveries"][-1])[2]["purpose"], "before-continue")
        self.retained(completed["recoveries"][-1], later, "later protection")
        self.assertEqual((self.root / "chapter/intro.txt").read_bytes(), b"Original\r\n")
        self.assertFalse((self.root / "chapter/later.txt").exists())
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.unchanged_context()

    def test_stop_keeps_partial_state_and_protection_then_allows_record(self):
        before = self.edit()
        with self.fail_after_first_replacement():
            with self.assertRaises(core.Error):
                restoration.restore(self.root, self.first)
        partial = inventory(self.root)
        self.assertIn("no rollback", self.cli("restore", "--stop").stdout)
        self.assertEqual(inventory(self.root), partial)
        self.retained(restoration.read_operation(self.root)["protection"], before)
        self.cli("restore", "--stop")
        self.assertEqual(inventory(self.root), partial)
        self.cli("record", "--description", "Keep the inspected partial result")

    def test_lost_acknowledgement_does_not_reapply_over_later_edits(self):
        self.edit()
        write = core.write_json
        def fail(path, value):
            write(path, value)
            if path.name == "restore.json" and value["state"] == "completed":
                raise core.Error("Lost acknowledgement")
        with mock.patch.object(core, "write_json", side_effect=fail):
            with self.assertRaisesRegex(core.Error, "Lost acknowledgement"):
                restoration.restore(self.root, self.first)
        (self.root / "chapter/intro.txt").write_text("Later work after completion")
        later = inventory(self.root)
        self.assertIn("already completed", self.cli("restore", "--continue").stdout)
        self.assertEqual(inventory(self.root), later)
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.unchanged_context()

    def test_guard_publication_failure_can_resume_without_unknown_empty_lock(self):
        before = self.edit()
        link = os.link
        def fail(source, destination):
            link(source, destination)
            raise core.Error("Interrupted after guard publication")
        with mock.patch.object(restoration.os, "link", side_effect=fail):
            with self.assertRaises(core.Error):
                restoration.restore(self.root, self.first)
        operation = restoration.read_operation(self.root)
        self.assertEqual((self.root / ".git/index.lock").read_bytes(), restoration.guard_bytes(operation))
        self.assertEqual(inventory(self.root), before)
        self.cli("restore", "--continue")
        self.assertEqual(inventory(self.root), self.original)
        self.assertEqual(len(restoration.read_operation(self.root)["recoveries"]), 1)

    def test_process_kill_after_a_working_write_and_git_writer_refusal(self):
        before = self.edit()
        script = '''
import os, signal, sys
from pathlib import Path
from pvm import restoration
root = Path(sys.argv[1])
replace = os.replace
def kill(source, destination):
    replace(source, destination)
    if root in Path(destination).parents and root / '.git' not in Path(destination).parents:
        os.kill(os.getpid(), signal.SIGKILL)
os.replace = kill
restoration.restore(root, sys.argv[2])
'''
        result = subprocess.run([sys.executable, "-c", script, str(self.root), self.first], cwd=CHECKOUT,
                                capture_output=True, env=dict(os.environ, PYTHONPATH=str(CHECKOUT)))
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        protection = restoration.read_operation(self.root)["protection"]
        self.retained(protection, before)
        git_add = core.git(self.root, "add", "-A", check=False)
        self.assertNotEqual(git_add.returncode, 0)
        self.assertIn(b"index.lock", git_add.stderr)
        self.cli("restore", "--continue")
        self.assertEqual(inventory(self.root), self.original)
        self.unchanged_context()

    def test_recovery_retention_survives_gc_and_new_recording(self):
        before = self.edit()
        operation = restoration.restore(self.root, self.first)
        core.record(self.root, "Keep restoration")
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        self.retained(operation["protection"], before)

    def test_unsupported_links_and_foreign_lock_are_never_followed_or_removed(self):
        self.edit()
        outside = self.base / "outside target"
        outside.write_text("Do not touch")
        (self.root / "linked").symlink_to(outside)
        self.cli("restore", "--id", self.first, "--all", ok=False)
        self.assertEqual(outside.read_text(), "Do not touch")
        self.assertTrue((self.root / "linked").is_symlink())
        (self.root / "linked").unlink()
        guard = self.root / ".git/index.lock"
        guard.write_bytes(b"Foreign writer")
        before = inventory(self.root)
        self.cli("restore", "--id", self.first, "--all", ok=False)
        self.assertEqual(guard.read_bytes(), b"Foreign writer")
        self.assertEqual(inventory(self.root), before)

    def test_edits_after_protection_are_not_overwritten_by_the_initial_attempt(self):
        self.edit()
        capture = restoration.capture_recovery
        def change_after_capture(*args):
            result = capture(*args)
            (self.root / "chapter/intro.txt").write_bytes(b"Saved during preparation")
            return result
        with mock.patch.object(restoration, "capture_recovery", side_effect=change_after_capture):
            with self.assertRaisesRegex(core.Error, "changed during preparation"):
                restoration.restore(self.root, self.first)
        self.assertEqual((self.root / "chapter/intro.txt").read_bytes(), b"Saved during preparation")
        self.assertTrue((self.root / "chapter/new.txt").exists())
        saved = inventory(self.root)
        self.cli("restore", "--continue")
        self.retained(restoration.read_operation(self.root)["recoveries"][-1], saved)

    def test_missing_recovery_or_corrupt_receipt_blocks_continuation_and_recording(self):
        before = self.edit()
        with mock.patch.object(restoration, "apply_contents", side_effect=OSError("Stage unavailable")):
            with self.assertRaises(OSError):
                restoration.restore(self.root, self.first)
        operation = restoration.read_operation(self.root)
        self.assertEqual(inventory(self.root), before)
        core.git(self.root, "update-ref", "-d", core.RECOVERIES + operation["protection"])
        self.cli("restore", "--continue", ok=False)
        self.assertEqual(inventory(self.root), before)
        restoration.receipt_path(self.root).write_text('{"state":"completed"}')
        self.cli("record", ok=False)
        self.cli("restore", "--stop", ok=False)
        self.assertTrue((self.root / ".git/index.lock").exists())
        self.assertEqual(inventory(self.root), before)

    def test_case_alias_collision_refuses_selected_widening_but_whole_restore_works(self):
        (self.root / "Case.txt").write_text("Earlier spelling")
        source = core.record(self.root)[0]
        (self.root / "Case.txt").unlink()
        (self.root / "case.txt").write_text("Different working spelling")
        before = inventory(self.root)
        self.cli("restore", "--id", source, "--only", "Case.txt", ok=False)
        self.assertEqual(inventory(self.root), before)
        result = restoration.restore(self.root, source)
        self.assertIn("Case.txt", {p.name for p in self.root.iterdir()})
        self.assertNotIn("case.txt", {p.name for p in self.root.iterdir()})
        self.assertEqual((self.root / "Case.txt").read_text(), "Earlier spelling")
        self.retained(result["protection"], before)
