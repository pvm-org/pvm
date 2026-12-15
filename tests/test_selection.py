"""Selective recording preserves complete states and leaves unfinished work intact."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, cli, core, merging, names, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-selection-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)

    def write(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def cli(self, *args, ok=True, folder=None):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args],
                                cwd=folder or self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def management(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in (self.root / ".git").rglob("*") if p.is_file()}

    def test_complete_inheritance_and_unfinished_work_through_real_cli(self):
        for name in ("Opening.txt", "Notes.txt", "Old.txt", "Keep.txt"):
            self.write(name, (name + " original\r\n").encode())
        core.record(self.root)
        original = inventory(self.root)
        self.write("Opening.txt", b"Completed opening\n")
        self.write("Notes.txt", b"Unique unfinished research never captured\n")
        self.write("Addition.txt", b"Completed addition\n")
        self.write("Unfinished.txt", b"Unique unfinished addition\n")
        (self.root / "Old.txt").unlink()
        (self.root / "Keep.txt").unlink()
        working = inventory(self.root)
        scope = ("--only", "Opening.txt", "--only", "Addition.txt", "--only", "Old.txt")
        before = self.management()
        preview = self.cli("compare", *scope)
        self.assertEqual(self.management(), before)
        self.assertIn('removed "Keep.txt"', preview.split("Would remain unrecorded:")[1])
        output = self.cli("record", *scope, "--description", "Ready opening")
        identity = output.splitlines()[0].split()[-1]
        self.assertIn('changed "Opening.txt"', output)
        remaining = output.split("Remaining unrecorded work (checked now):")[1]
        for path in ("Notes.txt", "Keep.txt", "Unfinished.txt"):
            self.assertIn(path, remaining)
        self.assertNotIn("Opening.txt", remaining)
        self.assertEqual(inventory(self.root), working)
        expected = dict(original, **{p: working[p] for p in ("Opening.txt", "Addition.txt")})
        del expected["Old.txt"]
        self.cli("copy", "--id", identity, "--to", "../Recorded")
        self.assertEqual(inventory(self.base / "Recorded"), expected)
        self.assertEqual(core.index_entries(self.root), core.files_only(core.snapshot(self.root, identity)[0]))
        for path in ("Notes.txt", "Unfinished.txt"):
            blob = core.blob_id((self.root / path).read_bytes())
            self.assertNotEqual(core.git(self.root, "cat-file", "-e", blob, check=False).returncode, 0)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json"), core.FORMAT)
        self.cli("record")
        core.copy_version(self.root, core.reference(self.root, core.CURRENT), self.base / "All")
        self.assertEqual(inventory(self.base / "All"), working)

    def test_folder_scope_deletions_structure_binary_modes_and_root_relative_paths(self):
        self.write("Chapters/Old.txt", b"old")
        self.write("Notes.txt", b"original")
        core.record(self.root)
        (self.root / "Chapters/Old.txt").unlink()
        (self.root / "Chapters/Empty").mkdir()
        self.write("Chapters/Art.bin", bytes(range(256)))
        (self.root / "Chapters/Art.bin").chmod(0o755)
        self.write("Notes.txt", b"unfinished")
        working = inventory(self.root)
        output = self.cli("record", "--only", "Chapters/", "--only", "Chapters/Art.bin", folder=self.root / "Chapters")
        identity = output.splitlines()[0].split()[-1]
        core.copy_version(self.root, identity, self.base / "Folder")
        expected = dict(working)
        expected["Notes.txt"] = ("file", b"original", False)
        self.assertEqual(inventory(self.base / "Folder"), expected)
        self.assertEqual(inventory(self.root), working)
        (self.root / "Chapters/Art.bin").unlink()
        (self.root / "Chapters/Empty").rmdir()
        (self.root / "Chapters").rmdir()
        identity = core.record(self.root, paths=["Chapters"])[0]
        self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"Notes.txt"})

    def test_initial_nested_selection_adds_only_necessary_parents_and_empty_folders(self):
        self.write("Book/Chapters/Opening.txt", b"Ready")
        self.write("Book/Chapters/Notes.txt", b"Not ready")
        (self.root / "Empty").mkdir()
        output = self.cli("compare", "--only", "Book/Chapters/Opening.txt", "--only", "Empty")
        self.assertIn('added "Book"', output)
        identity = core.record(self.root, paths=["Book/Chapters/Opening.txt", "Empty"])[0]
        self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"Book", "Book/Chapters", "Book/Chapters/Opening.txt", "Empty"})
        self.assertIn("Not ready", (self.root / "Book/Chapters/Notes.txt").read_text())
        core.copy_version(self.root, identity, self.base / "Initial")
        self.assertEqual((self.base / "Initial/Book/Chapters/Opening.txt").read_bytes(), b"Ready")
        self.assertFalse((self.base / "Initial/Book/Chapters/Notes.txt").exists())

    def test_unknown_invalid_and_unchanged_selections_never_fall_back_to_whole(self):
        self.write("Ready.txt", b"ready")
        first = core.record(self.root)[0]
        self.write("Unfinished.txt", b"unfinished")
        before = self.management()
        for paths in (["Ready.txt", "Typo"], ["../Ready.txt"], ["/Ready.txt"], [".git"], ["Ready.txt/*"]):
            args = [part for path in paths for part in ("--only", path)]
            self.cli("record", *args, ok=False)
            self.cli("compare", *args, ok=False)
            self.assertEqual(self.management(), before)
        self.assertIn("No selected changes", self.cli("record", "--only", "Ready.txt"))
        self.assertEqual(self.management(), before)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertNotEqual(core.record(self.root, paths=["."])[0], first)
        self.assertEqual(core.record(self.root, paths=["Ready.txt"]), (None, False))

    def test_structure_replacement_and_mixed_spelling_collisions(self):
        self.write("Chapter", b"A file")
        core.record(self.root)
        (self.root / "Chapter").unlink()
        self.write("Chapter/Opening.txt", b"Now a folder")
        with self.assertRaisesRegex(core.Error, "unselected parent"):
            core.record(self.root, paths=["Chapter/Opening.txt"])
        identity = core.record(self.root, paths=["Chapter"])[0]
        self.assertIn("Chapter/Opening.txt", core.snapshot(self.root, identity)[0])
        (self.root / "Chapter/Opening.txt").unlink()
        (self.root / "Chapter").rmdir()
        self.write("Chapter", b"Back to file")
        core.record(self.root, paths=["Chapter"])
        (self.root / "Chapter").rename(self.root / "chapter")
        before = self.management()
        with self.assertRaises(core.Error):
            core.record(self.root, paths=["chapter"])
        self.assertEqual(self.management(), before)
        identity = core.record(self.root, paths=["Chapter", "chapter"])[0]
        self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"chapter"})

    def test_one_move_endpoint_means_addition_then_deletion(self):
        self.write("Opening.txt", b"opening")
        core.record(self.root)
        (self.root / "Opening.txt").rename(self.root / "Chapter.txt")
        identity = core.record(self.root, paths=["Chapter.txt"])[0]
        self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"Opening.txt", "Chapter.txt"})
        identity = core.record(self.root, paths=["Opening.txt"])[0]
        self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"Chapter.txt"})

    def test_interrupted_capture_retries_fixed_full_state_without_later_edits(self):
        self.write("Opening.txt", b"original")
        self.write("Notes.txt", b"original notes")
        first = core.record(self.root)[0]
        self.write("Opening.txt", b"completed")
        self.write("Notes.txt", b"unfinished")
        with mock.patch.object(core, "finish_record", side_effect=core.Error("stop before publication")):
            with self.assertRaises(core.Error):
                core.record(self.root, paths=["Opening.txt"])
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        fixed = core.read_json(self.root / ".git/pvm/record.json")["new"]
        self.write("Opening.txt", b"later editing")
        working = inventory(self.root)
        for paths in (["Opening.txt"], ["."]):
            with self.assertRaisesRegex(core.Error, "Retry bare record"):
                core.record(self.root, paths=paths)
        with mock.patch.object(core, "reconcile_index", side_effect=core.Error("stop after publication")):
            with self.assertRaises(core.Error):
                core.record(self.root)
        self.assertEqual(core.reference(self.root, core.CURRENT), fixed)
        output = self.cli("record")
        self.assertIn("Completed interrupted recording: " + fixed, output)
        core.copy_version(self.root, fixed, self.base / "Fixed")
        self.assertEqual((self.base / "Fixed/Opening.txt").read_bytes(), b"completed")
        self.assertEqual((self.base / "Fixed/Notes.txt").read_bytes(), b"original notes")
        self.assertEqual(inventory(self.root), working)

    def test_whole_project_validation_and_inherited_payloads_remain_required(self):
        self.write("Opening.txt", b"original")
        self.write("Notes.txt", b"inherited unique")
        first = core.record(self.root)[0]
        self.write("Opening.txt", b"completed")
        (self.root / "Link").symlink_to("Notes.txt")
        with self.assertRaisesRegex(core.Error, "Symbolic links"):
            core.record(self.root, paths=["Opening.txt"])
        (self.root / "Link").unlink()
        inherited = core.snapshot(self.root, first)[0]["Notes.txt"][1]
        (self.root / ".git/objects" / inherited[:2] / inherited[2:]).unlink()
        with self.assertRaises(core.Error):
            core.record(self.root, paths=["Opening.txt"])
        self.assertEqual(core.reference(self.root, core.CURRENT), first)

    def test_changed_unselected_contents_during_capture_refuse_publication(self):
        self.write("Opening.txt", b"original")
        first = core.record(self.root)[0]
        self.write("Opening.txt", b"completed")
        scan = core.scan

        def changing(root, store=False, paths=None):
            observed = scan(root, store=store, paths=paths)
            if store:
                self.write("Notes.txt", b"arrived during capture")
            return observed

        with mock.patch.object(core, "scan", side_effect=changing):
            with self.assertRaisesRegex(core.Error, "changed during capture"):
                core.record(self.root, paths=["Opening.txt"])
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertFalse((self.root / ".git/pvm/record.json").exists())

    def test_post_record_observation_failure_does_not_negate_success(self):
        self.write("Opening.txt", b"ready")
        scan = core.scan
        calls = 0

        def failing(root, store=False, paths=None):
            nonlocal calls
            calls += 1
            if calls == 4:
                raise core.Error("file unavailable during later observation")
            return scan(root, store=store, paths=paths)

        output = io.StringIO()
        args = cli.parser().parse_args(["record", "--only", "Opening.txt"])
        with mock.patch.object(core, "scan", side_effect=failing), redirect_stdout(output):
            cli.record_command(self.root, args)
        self.assertIn("Recorded:", output.getvalue())
        self.assertIn("Remaining work could not be checked", output.getvalue())
        self.assertNotIn("None.", output.getvalue())
        self.assertTrue(core.reference(self.root, core.CURRENT))

    def test_named_state_restore_switch_recovery_and_recorded_only_merge(self):
        self.write("Opening.txt", b"original opening\n")
        self.write("Notes.txt", b"original notes\n")
        core.record(self.root)
        self.write("Opening.txt", b"completed opening\n")
        self.write("Notes.txt", b"unfinished research\n")
        unfinished = inventory(self.root)
        self.cli("branch", "Shorter opening")
        self.assertEqual(inventory(self.root), unfinished)
        selected = core.record(self.root, paths=["Opening.txt"])[0]
        self.cli("name", "Ready opening", "--from", "Shorter opening")
        self.cli("copy", "--from", "Ready opening", "--to", "../Ready")
        ready = inventory(self.base / "Ready")
        self.assertEqual((self.base / "Ready/Notes.txt").read_bytes(), b"original notes\n")
        self.cli("switch", "main", ok=False)
        self.assertEqual(inventory(self.root), unfinished)
        self.cli("switch", "main", "--leave-work")
        recovery = restoration.read_operation(self.root)["protection"]
        core.copy_version(self.root, recovery, self.base / "Unfinished")
        self.assertEqual(inventory(self.base / "Unfinished"), unfinished)
        self.cli("merge", "Shorter opening")
        self.cli("compare", "--only", "Opening.txt")
        self.cli("record", "--only", "Opening.txt", ok=False)
        self.cli("merge", "--complete")
        self.assertEqual(inventory(self.root), ready)
        self.assertEqual(names.resolve(self.root, "Ready opening"), selected)
        self.write("Opening.txt", b"new unfinished opening\n")
        self.write("Notes.txt", b"new unfinished research\n")
        before_restore = inventory(self.root)
        self.cli("restore", "--from", "Ready opening", "--only", "Opening.txt")
        recovery = restoration.read_operation(self.root)["protection"]
        core.copy_version(self.root, recovery, self.base / "Before restore")
        self.assertEqual(inventory(self.base / "Before restore"), before_restore)
        self.assertEqual((self.root / "Notes.txt").read_bytes(), b"new unfinished research\n")
        self.assertEqual(core.record(self.root, paths=["Opening.txt"]), (None, False))
