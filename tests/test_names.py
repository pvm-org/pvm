"""Fixed names through the real CLI, with independent copies and fault boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, merging, names, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class NameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-names-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "Opening.txt").write_bytes(b"Original opening\r\n")
        (self.root / "Notes.txt").write_text("Original notes\n")
        (self.root / "Empty folder").mkdir()
        self.first = core.record(self.root, "First draft")[0]
        self.original = inventory(self.root)

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def management(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in (self.root / ".git").rglob("*") if p.is_file()}

    def second(self):
        (self.root / "Opening.txt").write_text("Revised opening\n")
        return core.record(self.root, "Revised draft")[0]

    def test_named_inspection_copy_and_protected_selected_restoration(self):
        before = self.management()
        self.cli("name", "First draft", "--from", "main", "--preview")
        self.assertEqual(self.management(), before)
        self.cli("name", "First draft", "--from", "main")
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json"), core.NAMED_FORMAT)
        second = self.second()
        self.assertEqual(names.resolve(self.root, "FIRST DRAFT"), self.first)
        self.assertEqual(names.resolve(self.root, "main"), second)
        self.assertIn("Original opening", self.cli("show", "--from", "First draft", "--only", "Opening.txt").stdout)
        self.cli("copy", "--from", "First draft", "--to", "../Earlier")
        self.assertEqual(inventory(self.base / "Earlier"), self.original)
        (self.root / "Opening.txt").write_text("Unfinished opening")
        (self.root / "Notes.txt").write_text("Independent unfinished research")
        unfinished = inventory(self.root)
        before = self.management()
        self.cli("restore", "--from", "First draft", "--only", "Opening.txt", "--preview")
        self.assertEqual(self.management(), before)
        self.assertEqual(inventory(self.root), unfinished)
        self.cli("restore", "--from", "First draft", "--only", "Opening.txt")
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"Original opening\r\n")
        self.assertEqual(inventory(self.root)["Notes.txt"], unfinished["Notes.txt"])
        self.assertEqual(core.reference(self.root, core.CURRENT), second)
        recovery = restoration.read_operation(self.root)["protection"]
        self.cli("name", "Unfinished research", "--id", recovery)
        self.cli("copy", "--from", "Unfinished research", "--to", "../Recovery")
        self.assertEqual(inventory(self.base / "Recovery"), unfinished)

    def test_shared_scope_equivalence_aliases_and_no_retarget(self):
        self.cli("name", "  Café   draft  ", "--id", self.first)
        stored = self.management()
        self.cli("name", "CAFE\u0301 DRAFT", "--id", self.first)
        self.assertEqual(self.management(), stored)
        self.cli("branch", "café draft", ok=False)
        self.cli("name", " MAIN ", "--id", self.first, ok=False)
        self.cli("branch", "Alternate")
        self.cli("name", "alternate", "--id", self.first, ok=False)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json"), core.NAMED_FORMAT)
        self.cli("name", "Another label", "--from", "Café draft")
        second = self.second()
        self.cli("name", "Café draft", "--id", second, ok=False)
        self.assertEqual(names.resolve(self.root, "Café draft"), self.first)
        self.assertEqual(names.resolve(self.root, "Another label"), self.first)
        self.cli("name", "--rename", "Café draft", "--to", "Another label", ok=False)

    def test_rename_remove_reuse_keep_independent_retention(self):
        self.cli("name", "Milestone", "--id", self.first)
        self.cli("name", "Keep too", "--from", "Milestone")
        before = self.management()
        self.cli("name", "--rename", "Milestone", "--to", "milestone", "--preview")
        self.assertEqual(self.management(), before)
        self.cli("name", "--rename", "Milestone", "--to", "milestone")
        self.assertEqual(names.listing(self.root)[1][0], "milestone")
        self.cli("name", "--remove", "milestone")
        self.cli("show", "--from", "milestone", ok=False)
        second = self.second()
        self.cli("name", "milestone", "--id", second)
        self.assertEqual(names.resolve(self.root, "Keep too"), self.first)
        self.cli("name", "--remove", "Keep too")
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        self.cli("copy", "--id", self.first, "--to", "../Still retained")
        self.assertEqual(inventory(self.base / "Still retained"), self.original)
        self.assertEqual(names.resolve(self.root, "milestone"), second)

    def test_restore_continuation_keeps_id_after_name_reuse(self):
        self.cli("name", "Earlier", "--id", self.first)
        second = self.second()
        apply = restoration.apply_contents
        def interrupt(*args):
            apply(*args)
            raise OSError("Lost working acknowledgement")
        with mock.patch.object(restoration, "apply_contents", side_effect=interrupt):
            with self.assertRaises(OSError):
                restoration.restore(self.root, names.resolve(self.root, "Earlier"))
        receipt = restoration.receipt_path(self.root).read_bytes()
        self.cli("name", "--rename", "Earlier", "--to", "Original")
        self.cli("name", "Earlier", "--id", second)
        self.assertEqual(restoration.receipt_path(self.root).read_bytes(), receipt)
        (self.root / "Opening.txt").write_text("Later save after interruption")
        self.cli("restore", "--continue")
        self.assertEqual(inventory(self.root), self.original)
        self.assertEqual(restoration.read_operation(self.root)["source"], self.first)
        self.assertEqual(names.resolve(self.root, "Earlier"), second)

    def test_names_during_merge_target_recorded_input_not_candidate(self):
        self.cli("branch", "Alternative")
        source = self.second()
        self.cli("switch", "main")
        self.cli("merge", "Alternative")
        receipt = merging.receipt(self.root).read_bytes()
        guard = (self.root / ".git/index.lock").read_bytes()
        candidate = inventory(self.root)
        self.cli("name", "Before integration", "--from", "main")
        self.assertEqual(names.resolve(self.root, "Before integration"), self.first)
        self.assertEqual(merging.receipt(self.root).read_bytes(), receipt)
        self.assertEqual((self.root / ".git/index.lock").read_bytes(), guard)
        self.assertEqual(inventory(self.root), candidate)
        self.cli("merge", "--complete")
        self.assertEqual(core.reference(self.root, core.CURRENT), source)
        self.cli("name", "--remove", "Before integration")

    def test_failed_publication_and_atomic_rename_acknowledgement(self):
        before = inventory(self.root)
        with mock.patch.object(branches, "transaction", side_effect=core.Error("Unavailable ref transaction")):
            with self.assertRaises(core.Error):
                names.mutate(self.root, "assign", "First", identity=self.first)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json"), core.NAMED_FORMAT)
        self.assertEqual(names.listing(self.root), [])
        self.assertEqual(inventory(self.root), before)
        self.cli("name", "First", "--id", self.first)
        locked = self.root / ".git" / (names.ref_for("Renamed") + ".lock")
        locked.write_text("Outside reference writer")
        self.cli("name", "--rename", "First", "--to", "Renamed", ok=False)
        self.assertEqual(names.resolve(self.root, "First"), self.first)
        locked.unlink()
        transaction = branches.transaction
        def lost_ack(*args):
            transaction(*args)
            raise OSError("Lost transaction acknowledgement")
        with mock.patch.object(branches, "transaction", side_effect=lost_ack):
            with self.assertRaises(OSError):
                names.mutate(self.root, "rename", "First", to="Renamed")
        self.assertEqual(names.listing(self.root), [("Renamed", self.first, None)])
        self.cli("name", "Renamed", "--id", self.first)  # Acknowledged same fixed assignment.
        self.assertEqual(inventory(self.root), before)

    def test_missing_payload_keeps_name_and_refuses_copy_restore_and_removal(self):
        self.cli("name", "First", "--id", self.first)
        entries, _ = core.snapshot(self.root, self.first)
        blob = entries["Opening.txt"][1]
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        before = self.management()
        result = self.cli("name")
        self.assertIn("unavailable; naming commitment remains", result.stdout)
        self.assertIn(self.first, result.stdout)
        for args in (("show", "--from", "First"), ("copy", "--from", "First", "--to", "../Missing"),
                     ("restore", "--from", "First", "--all"), ("name", "--remove", "First"),
                     ("name", "--rename", "First", "--to", "New")):
            self.cli(*args, ok=False)
        self.assertEqual(self.management(), before)
        self.assertFalse((self.base / "Missing").exists())

    def test_invalid_requests_unborn_branch_and_ambiguous_outside_names_refuse(self):
        for args in (("name", "Untargeted"), ("name", "X", "--id", self.first, "--from", "main"),
                     ("name", "--remove", "X", "--to", "Y"), ("name", "--rename", "X"),
                     ("show", "--from", "Unknown"), ("restore", "--id", "", "--all"),
                     ("copy", "--id", self.first, "--from", "main", "--to", "../Bad")):
            self.cli(*args, ok=False)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json"), core.FORMAT)
        empty = self.base / "Unrecorded"
        empty.mkdir()
        core.init(empty)
        with self.assertRaises(core.Error):
            names.mutate(empty, "assign", "First", source="main", preview=True)
        self.assertEqual(core.read_json(empty / ".git/pvm/project.json"), core.FORMAT)
        self.cli("name", "Chosen", "--id", self.first)
        core.git(self.root, "update-ref", branches.ref_for("chosen"), self.first)
        self.cli("show", "--from", "Chosen", ok=False)
        self.cli("name", ok=False)
        self.cli("branch", "New", ok=False)
        self.cli("show", "--id", self.first)  # Explicit identity is still inspectable.

    def test_naming_preserves_outside_staging_and_work(self):
        (self.root / "Opening.txt").write_text("Unrecorded and staged")
        core.git(self.root, "add", "Opening.txt")
        index = (self.root / ".git/index").read_bytes()
        before = inventory(self.root)
        self.cli("name", "Recorded only", "--from", "main")
        self.assertEqual(names.resolve(self.root, "Recorded only"), self.first)
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(core.reference(self.root, core.CURRENT), self.first)

    def test_assignment_does_not_follow_a_source_that_moves_during_publication(self):
        second = self.second()
        core.git(self.root, "update-ref", core.MAIN, self.first)
        transaction = branches.transaction
        def moved_source(*args):
            core.git(self.root, "update-ref", core.MAIN, second)
            return transaction(*args)
        before = inventory(self.root)
        with mock.patch.object(branches, "transaction", side_effect=moved_source):
            with self.assertRaises(core.Error):
                names.mutate(self.root, "assign", "Fixed input", source="main")
        self.assertEqual(names.listing(self.root), [])
        self.assertEqual(core.reference(self.root, core.MAIN), second)
        self.assertEqual(inventory(self.root), before)


if __name__ == "__main__":
    unittest.main()
