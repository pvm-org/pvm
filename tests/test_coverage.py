"""Coverage across captures and protected working operations, with independent inventories."""
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, coverage, merging, restoration
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-coverage-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)

    def write(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def cli(self, *args, ok=True, folder=None):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=folder or self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def management(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in (self.root / ".git").rglob("*") if p.is_file()}

    def test_default_visibility_rules_exceptions_prospective_paths_and_atomic_preview(self):
        self.write("Notes/Draft.txt", b"draft")
        self.write("Notes/Ready.txt", b"ready")
        self.write(".gitignore", b"Notes/\n")
        before = self.management()
        self.cli("coverage", "--only", "Notes/Draft.txt")
        self.cli("exclude", "Notes", "--preview")
        self.assertEqual(before, self.management())
        self.cli("include", "Notes/Ready.txt")
        self.cli("exclude", "Notes", folder=self.root / "Notes")
        self.assertEqual(set(core.scan(self.root)), {".gitignore", "Notes", "Notes/Ready.txt"})
        self.cli("exclude", "Future exports")
        self.write("Future exports/New.bin", b"future excluded")
        self.assertNotIn("Future exports", core.scan(self.root))
        output = self.cli("coverage", "--only", "Notes")
        self.assertIn('More specific choice: include "Notes/Ready.txt"', output)
        self.cli("coverage", "--inherit", "Notes")
        self.assertEqual(coverage.current(self.root)["Notes/Ready.txt"], "include")
        self.assertIn("Notes/Draft.txt", core.scan(self.root))
        before = self.management()
        self.cli("include", "Notes/Ready.txt")
        self.cli("coverage", "--inherit", "No rule")
        self.assertEqual(before, self.management())
        self.cli("exclude", "notes", ok=False)
        self.cli("exclude", ok=False)
        self.cli("exclude", "../Outside", ok=False)
        self.cli("exclude", ".git", ok=False)
        policy = coverage.current(self.root)
        with mock.patch.object(core.os, "replace", side_effect=OSError("atomic publication failed")):
            with self.assertRaises(OSError):
                coverage.mutate(self.root, "Notes", "exclude")
        self.assertEqual(coverage.current(self.root), policy)

    def test_selective_inheritance_pending_omissions_reinclude_and_fixed_named_history(self):
        self.write("Opening.txt", b"original")
        self.write("Research.txt", b"previous research")
        first = core.record(self.root)[0]
        self.cli("name", "Original", "--from", "main")
        self.write("Research.txt", b"SECRET unfinished not to capture")
        self.write("Opening.txt", b"ready opening")
        work = inventory(self.root)
        self.cli("exclude", "Research.txt")
        self.assertEqual(inventory(self.root), work)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertIn("pending coverage omission", self.cli("status"))
        self.assertIn("pending coverage omission", self.cli("compare", "--only", "Opening.txt"))
        selected = core.record(self.root, paths=["Opening.txt"])[0]
        self.assertTrue(coverage.included("Research.txt", coverage.recorded(self.root, selected)))
        core.copy_version(self.root, selected, self.base / "Inherited")
        self.assertEqual((self.base / "Inherited/Research.txt").read_bytes(), b"previous research")
        omitted = core.record(self.root, paths=["Research.txt"])[0]
        self.assertNotIn("Research.txt", core.snapshot(self.root, omitted)[0])
        self.assertFalse(coverage.included("Research.txt", coverage.recorded(self.root, omitted)))
        self.assertIn("Known coverage omission", self.cli("show", "--id", omitted, "--only", "Research.txt"))
        self.assertEqual(inventory(self.root), work)
        self.assertNotEqual(core.git(self.root, "cat-file", "-e", core.blob_id(b"SECRET unfinished not to capture"), check=False).returncode, 0)
        self.cli("copy", "--from", "Original", "--to", "../Original")
        self.assertEqual((self.base / "Original/Research.txt").read_bytes(), b"previous research")
        self.cli("include", "Research.txt")
        self.write("Opening.txt", b"another completed edit")
        inherited = core.record(self.root, paths=["Opening.txt"])[0]
        self.assertFalse(coverage.included("Research.txt", coverage.recorded(self.root, inherited)))
        final = core.record(self.root)[0]
        core.copy_version(self.root, final, self.base / "Reincluded")
        self.assertEqual(inventory(self.base / "Reincluded"), inventory(self.root))

    def test_excluded_bytes_are_never_read_and_covered_capture_has_required_containers(self):
        self.write("Private/Secrets.bin", b"must never be read")
        self.write("Private/Ready.txt", b"ready")
        (self.root / "Private/Link").symlink_to("Secrets.bin")
        self.cli("exclude", "Private")
        self.cli("include", "Private/Ready.txt")
        original = core.file_bytes

        def guarded(p):
            if Path(p) in (self.root / "Private/Secrets.bin", self.root / "Private/Link"):
                raise AssertionError("Excluded bytes were read")
            return original(p)

        with mock.patch.object(core, "file_bytes", side_effect=guarded):
            identity = core.record(self.root)[0]
            self.assertEqual(set(core.snapshot(self.root, identity)[0]), {"Private", "Private/Ready.txt"})
        self.cli("record", "--only", "Private/Secrets.bin", ok=False)
        self.cli("include", "Private/Link")
        with self.assertRaisesRegex(core.Error, "Symbolic links"):
            core.record(self.root)

    def test_whole_omission_context_only_record_and_retention_survives_gc(self):
        self.write("Notes.txt", b"old notes")
        old = core.record(self.root)[0]
        self.cli("exclude", "Notes.txt")
        self.cli("exclude", "Prospective")
        omitted = core.record(self.root)[0]
        self.assertEqual(core.snapshot(self.root, omitted)[0], {})
        self.assertEqual(core.record(self.root), (None, False))
        self.cli("include", "Prospective")
        context_only = core.record(self.root)[0]
        self.assertNotEqual(context_only, omitted)
        self.assertEqual(core.snapshot(self.root, context_only)[0], {})
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        core.copy_version(self.root, old, self.base / "Retained")
        self.assertEqual((self.base / "Retained/Notes.txt").read_bytes(), b"old notes")
        self.assertEqual((self.root / "Notes.txt").read_bytes(), b"old notes")

    def test_restore_protects_only_covered_work_and_refuses_excluded_or_historical_omission(self):
        self.write("Opening.txt", b"first")
        self.write("Private.txt", b"retained before exclusion")
        first = core.record(self.root)[0]
        self.cli("exclude", "Private.txt")
        omitted = core.record(self.root)[0]
        self.write("Private.txt", b"excluded session")
        self.write("Opening.txt", b"unfinished opening")
        before = inventory(self.root)
        self.cli("restore", "--id", first, "--all", ok=False)
        self.assertEqual(inventory(self.root), before)
        self.cli("restore", "--id", first, "--only", "Opening.txt")
        recovery = restoration.read_operation(self.root)["protection"]
        core.copy_version(self.root, recovery, self.base / "Recovery")
        self.assertEqual((self.base / "Recovery/Opening.txt").read_bytes(), b"unfinished opening")
        self.assertFalse((self.base / "Recovery/Private.txt").exists())
        self.assertEqual((self.root / "Private.txt").read_bytes(), b"excluded session")
        self.cli("include", "Private.txt")
        before = inventory(self.root)
        output = self.cli("restore", "--id", omitted, "--all", ok=False)
        self.assertIn("not permission to delete", output)
        self.assertEqual(inventory(self.root), before)
        self.cli("restore", "--id", first, "--only", "Private.txt")
        self.assertEqual((self.root / "Private.txt").read_bytes(), b"retained before exclusion")

    def test_structural_obstruction_and_new_excluded_extra_block_no_unrelated_writes(self):
        self.write("Opening.txt", b"old")
        first = core.record(self.root)[0]
        self.write("Opening.txt", b"new")
        self.write("Research/Private.txt", b"private")
        self.cli("exclude", "Research/Private.txt")
        core.record(self.root)
        before = inventory(self.root)
        self.cli("restore", "--id", first, "--all", ok=False)
        self.assertEqual(inventory(self.root), before)
        self.cli("restore", "--id", first, "--only", "Opening.txt")
        self.assertEqual((self.root / "Research/Private.txt").read_bytes(), b"private")

    def test_branch_switch_merge_conflicts_and_cancellation_preserve_excluded_work(self):
        self.write("Opening.txt", b"first\n")
        self.write("Private.bin", b"private initial")
        self.cli("exclude", "Private.bin")
        first = core.record(self.root)[0]
        self.cli("branch", "Alternative")
        self.write("Opening.txt", b"alternative\n")
        core.record(self.root)
        self.write("Private.bin", b"private later")
        self.cli("switch", "main")  # Excluded edits do not demand leave-work or recovery.
        self.assertEqual((self.root / "Private.bin").read_bytes(), b"private later")
        self.write("Opening.txt", b"main\n")
        core.record(self.root)
        self.cli("merge", "Alternative")
        before = inventory(self.root)
        self.cli("include", "Private.bin", ok=False)
        self.assertEqual(inventory(self.root), before)
        self.cli("resolve", "--only", "Opening.txt", "--use", "source")
        self.cli("merge", "--cancel")
        self.assertEqual((self.root / "Private.bin").read_bytes(), b"private later")
        self.cli("merge", "Alternative")
        self.cli("resolve", "--only", "Opening.txt", "--use", "source")
        self.cli("merge", "--complete")
        identity = core.reference(self.root, core.CURRENT)
        core.copy_version(self.root, identity, self.base / "Merged")
        self.assertFalse((self.base / "Merged/Private.bin").exists())
        self.assertEqual((self.base / "Merged/Opening.txt").read_bytes(), b"alternative\n")
        self.cli("name", "Ready", "--id", identity)
        self.cli("branch", "Another", "--stay")
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json")["format"], 4)
        self.assertNotEqual(core.git(self.root, "cat-file", "-e", core.blob_id(b"private later"), check=False).returncode, 0)

    def test_material_historical_merge_scope_mismatch_refuses_before_capture_or_writes(self):
        self.write("Opening.txt", b"original")
        self.write("Notes.txt", b"original notes")
        core.record(self.root)
        branches.create(self.root, "Alternative")
        coverage.mutate(self.root, "Notes.txt", "exclude")
        core.record(self.root)
        coverage.mutate(self.root, "Notes.txt", "include")
        branches.switch(self.root, "main", leave_work=True)
        before = inventory(self.root)
        self.assertIn("disagree about coverage", self.cli("merge", "Alternative", ok=False))
        self.assertEqual(inventory(self.root), before)
        self.assertIsNone(merging.read(self.root))

    def test_matching_omissions_merge_without_deleting_excluded_work(self):
        self.write("Opening.txt", b"original")
        self.write("Notes.txt", b"retained notes")
        core.record(self.root)
        branches.create(self.root, "Alternative")
        coverage.mutate(self.root, "Notes.txt", "exclude")
        self.write("Opening.txt", b"alternative")
        core.record(self.root)
        coverage.mutate(self.root, "Notes.txt", "include")
        branches.switch(self.root, "main", leave_work=True)
        coverage.mutate(self.root, "Notes.txt", "exclude")
        core.record(self.root)
        self.write("Notes.txt", b"later excluded notes")
        self.cli("merge", "Alternative")
        self.cli("merge", "--complete")
        self.assertEqual((self.root / "Notes.txt").read_bytes(), b"later excluded notes")
        self.assertNotIn("Notes.txt", core.snapshot(self.root, core.reference(self.root, core.CURRENT))[0])
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"alternative")

    def test_initial_scope_only_versions_can_switch_and_complete_a_merge(self):
        coverage.mutate(self.root, "Previews", "exclude")
        first = core.record(self.root)[0]
        self.assertEqual(core.snapshot(self.root, first)[0], {})
        branches.create(self.root, "Alternative")
        coverage.mutate(self.root, "Exports", "exclude")
        second = core.record(self.root)[0]
        branches.switch(self.root, "main")
        self.cli("merge", "Alternative")
        self.cli("status")
        self.cli("merge", "--complete")
        self.assertEqual(core.reference(self.root, core.CURRENT), second)
        self.assertEqual(inventory(self.root), {})

    def test_interrupted_record_policy_is_fixed_and_excluded_edits_stay_uncaptured(self):
        self.write("Opening.txt", b"first")
        self.write("Private.txt", b"secret")
        coverage.mutate(self.root, "Private.txt", "exclude")
        with mock.patch.object(core, "finish_record", side_effect=core.Error("publication interrupted")):
            with self.assertRaises(core.Error):
                core.record(self.root)
        fixed = core.read_json(self.root / ".git/pvm/record.json")["new"]
        self.cli("include", "Private.txt", ok=False)
        self.write("Opening.txt", b"later edit")
        self.write("Private.txt", b"later secret")
        self.cli("record")
        self.assertEqual(core.reference(self.root, core.CURRENT), fixed)
        core.copy_version(self.root, fixed, self.base / "Fixed")
        self.assertEqual((self.base / "Fixed/Opening.txt").read_bytes(), b"first")
        self.assertFalse((self.base / "Fixed/Private.txt").exists())
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"later edit")

    def test_interrupted_restore_policy_binding_and_later_excluded_edits(self):
        self.write("Opening.txt", b"first")
        self.write("Private.txt", b"secret")
        coverage.mutate(self.root, "Private.txt", "exclude")
        first = core.record(self.root)[0]
        self.write("Opening.txt", b"unfinished")
        with mock.patch.object(restoration, "apply_contents", side_effect=core.Error("write interrupted")):
            with self.assertRaises(core.Error):
                restoration.restore(self.root, first)
        self.cli("coverage", "--inherit", "Private.txt", ok=False)
        marker = core.read_json(self.root / ".git/pvm/project.json")
        core.write_json(self.root / ".git/pvm/project.json", {**marker, "rules": {}})
        self.cli("restore", "--continue", ok=False)
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"unfinished")
        core.write_json(self.root / ".git/pvm/project.json", marker)
        self.write("Private.txt", b"later private")
        self.cli("restore", "--continue")
        self.assertEqual((self.root / "Private.txt").read_bytes(), b"later private")
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"first")

    def test_real_killed_switch_retains_covered_recovery_and_leaves_excluded_bytes(self):
        self.write("Opening.txt", b"first")
        self.write("Private.txt", b"never capture")
        coverage.mutate(self.root, "Private.txt", "exclude")
        core.record(self.root)
        branches.create(self.root, "Alternative")
        self.write("Opening.txt", b"alternative")
        core.record(self.root)
        self.write("Opening.txt", b"unfinished alternative")
        script = '''import os, signal, sys
from pathlib import Path
from pvm import branches
root = Path(sys.argv[1])
replace = os.replace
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
        recovery = operation["protection"]
        core.copy_version(self.root, recovery, self.base / "Killed recovery")
        self.assertEqual((self.base / "Killed recovery/Opening.txt").read_bytes(), b"unfinished alternative")
        self.assertFalse((self.base / "Killed recovery/Private.txt").exists())
        self.assertNotEqual(core.git(self.root, "add", "-A", check=False).returncode, 0)
        self.cli("include", "Private.txt", ok=False)
        self.write("Private.txt", b"private after interruption")
        self.cli("switch", "--continue")
        self.assertEqual((self.root / "Private.txt").read_bytes(), b"private after interruption")
        self.assertEqual((self.root / "Opening.txt").read_bytes(), b"first")

    def test_structure_changes_and_scope_identity_do_not_reinterpret_previous_versions(self):
        self.write("Thing", b"file")
        coverage.mutate(self.root, "Thing", "exclude")
        first = core.record(self.root)[0]
        (self.root / "Thing").unlink()
        self.write("Thing/Child.txt", b"child")
        self.assertEqual(core.record(self.root), (None, False))
        coverage.mutate(self.root, "Thing/Child.txt", "include")
        second = core.record(self.root)[0]
        self.assertEqual(set(core.snapshot(self.root, second)[0]), {"Thing", "Thing/Child.txt"})
        self.assertEqual(core.snapshot(self.root, first)[0], {})
        self.assertNotEqual(coverage.recorded(self.root, first), coverage.recorded(self.root, second))
        # Editing a scope tag alone cannot reinterpret a fixed commit's meaning.
        seal = core.reference(self.root, core.VERSIONS + second)
        metadata = core.capture(self.root, second)[2]
        altered = core.make_seal(self.root, second, {**metadata, "coverage": {}})
        core.git(self.root, "update-ref", core.VERSIONS + second, altered, seal)
        with self.assertRaisesRegex(core.Error, "scope is unknown"):
            core.capture(self.root, second)
        malformed = core.make_seal(self.root, second, [])
        core.git(self.root, "update-ref", core.VERSIONS + second, malformed, altered)
        output = self.cli("copy", "--id", second, "--to", "../Malformed", ok=False)
        self.assertIn("scope is unknown", output)
        self.assertNotIn("Traceback", output)
        self.assertFalse((self.base / "Malformed").exists())
