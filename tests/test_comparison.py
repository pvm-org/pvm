"""Recorded endpoints are read-only project states, not filtered working diffs."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, cli, comparison, core, merging, names, restoration

CHECKOUT = Path(__file__).resolve().parents[1]


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-comparison-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "Chapters").mkdir()
        (self.root / "Chapters/Opening.txt").write_bytes(b"First\r\n")
        (self.root / "Notes.txt").write_bytes(b"original notes\n")
        (self.root / "Cover.bin").write_bytes(b"cover\0\xff")
        (self.root / "Empty").mkdir()
        self.first = core.record(self.root, "First draft")[0]

    def inventory(self):
        result = {}
        for p in self.root.rglob("*"):
            stat = p.lstat()
            value = os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
            result[str(p.relative_to(self.root))] = (stat.st_mode, stat.st_mtime_ns, value)
        return result

    def cli(self, *args, ok=True):
        before = self.inventory() if args[0] == "compare" else None
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        if before is not None:
            self.assertEqual(self.inventory(), before, "comparison mutated working or management contents")
        if not ok:
            self.assertNotIn("No differences", result.stdout)
            self.assertNotIn("Recorded comparison:", result.stdout)
        return result.stdout + result.stderr

    def compare(self, target=None, *args, ok=True):
        return self.cli("compare", "--from-id", self.first, "--to-id", target or self.first, *args, ok=ok)

    def later(self):
        (self.root / "Chapters/Opening.txt").write_bytes(b"Second\n")
        return core.record(self.root, "Revised draft")[0]

    def test_explicit_endpoint_selection_direction_names_branches_and_no_fallback(self):
        names.mutate(self.root, "assign", "First draft", identity=self.first)
        second = self.later()
        output = self.cli("compare", "--from", "first DRAFT", "--to", "main")
        self.assertIn('(version name) -> ' + self.first, output)
        self.assertIn('(branch position) -> ' + second, output)
        self.assertIn('-First', output)
        self.assertIn('+Second', output)
        reverse = self.cli("compare", "--from-id", second, "--to", "First draft")
        self.assertIn('-Second', reverse)
        self.assertIn('+First', reverse)
        self.assertIn("No differences", self.compare())
        for args in (("--from", "main"), ("--to-id", second), ("--from", "main", "--from-id", self.first, "--to", "main"),
                     ("--from", self.first, "--to", "main"), ("--from-id", "main", "--to", "main"),
                     ("--from-id", self.first[:8], "--to", "main"), ("--from", "missing", "--to", "main")):
            self.cli("compare", *args, ok=False)

    def test_union_selection_deletions_additions_and_invalid_overlaps(self):
        (self.root / "Chapters/Opening.txt").unlink()
        (self.root / "Chapters/Ending.txt").write_text("Ending\n")
        second = core.record(self.root)[0]
        output = self.compare(second, "--only", "Chapters/")
        self.assertIn('removed "Chapters/Opening.txt"', output)
        self.assertIn('added "Chapters/Ending.txt"', output)
        self.assertNotIn('"Cover.bin"', output)
        self.compare(second, "--only", "Chapters/Opening.txt", "--only", "Chapters/Ending.txt")
        self.assertIn('removed "Chapters/Opening.txt"', self.compare(second, "--only", "."))
        for paths in (("typo",), (".", "typo"), ("Chapters", "Chapters/typo"), ("../Notes.txt",), ("Chapters/*",)):
            self.compare(second, *(arg for path in paths for arg in ("--only", path)), ok=False)

    def test_text_binary_empty_folders_properties_and_structural_replacement(self):
        (self.root / "Chapters/Opening.txt").write_bytes(b"No final newline")
        (self.root / "Cover.bin").chmod(0o755)
        (self.root / "Notes.txt").unlink()
        (self.root / "Notes.txt").mkdir()
        (self.root / "Notes.txt/Source").write_bytes(b"source\0\xff")
        (self.root / "Empty").rmdir()
        (self.root / "New empty folder").mkdir()
        (self.root / "Zero.txt").touch()
        second = core.record(self.root)[0]
        output = self.compare(second)
        for expected in ('changed "Notes.txt"', 'From: file; To: folder', '-original notes',
                         'removed "Empty"', 'added "New empty folder"', 'Empty file (0 bytes)',
                         'Executable status changed: no -> yes', 'File bytes unchanged.',
                         'preceding line has no final newline', 'internal comparison unavailable',
                         'pvm copy --id ' + second):
            self.assertIn(expected, output)
        mode = self.compare(second, "--only", "Cover.bin")
        self.assertNotIn("Byte difference", mode)
        self.assertNotIn("Executable status changed", self.compare(second, "--only", "Notes.txt"))

    def test_shared_byte_presentation_exact_bytes_and_existing_working_default(self):
        self.later()
        (self.root / "Chapters/Opening.txt").write_bytes(b"Third\n")
        output = self.cli("compare")
        self.assertIn('-Second', output)
        self.assertIn('+Third', output)
        self.assertNotIn("Recorded comparison:", output)
        self.assertIn('+Third', self.cli("compare", "--only", "Chapters"))
        lines, opaque = cli.byte_difference(b"a\r\n", b"a\\u000d\n", "From", "To")
        self.assertIn("escaped text views are identical", "\n".join(lines))
        self.assertFalse(opaque)
        self.assertTrue(cli.byte_difference(b"a" * (512 * 1024 + 1), b"b", "From", "To")[1])

    def test_fixed_coverage_inheritance_and_omissions_are_not_deletions(self):
        self.cli("exclude", "Notes.txt")
        (self.root / "Chapters/Opening.txt").write_text("finished\n")
        inherited = core.record(self.root, paths=["Chapters"])[0]
        self.assertIn("No differences", self.compare(inherited, "--only", "Notes.txt"))
        omitted = core.record(self.root)[0]
        self.cli("include", "Notes.txt")
        (self.root / "Notes.txt").write_text("private unfinished notes")
        self.cli("exclude", "Chapters")
        output = self.compare(omitted)
        self.assertIn('omitted in To by recorded coverage "Notes.txt"', output)
        self.assertIn('changed "Chapters/Opening.txt"', output)
        self.assertNotIn('-original notes', output)
        self.assertNotIn("private unfinished", output)
        self.assertIn("Recorded coverage differs", output)
        self.assertNotIn("Recorded coverage differs", self.compare(omitted, "--only", "Cover.bin"))
        self.cli("compare", "--from-id", omitted, "--to-id", omitted, "--only", "Notes.txt")

    def test_scope_only_and_nested_exceptions_selection(self):
        self.cli("exclude", "Future")
        self.cli("include", "Future/Handout.txt")
        second = core.record(self.root)[0]
        output = self.compare(second)
        self.assertIn("Recorded coverage differs", output)
        self.assertIn("No content, executable-status, or folder differences", output)
        self.assertNotIn("No differences in recorded", output)
        self.assertIn('exclude "Future/private"', self.compare(second, "--only", "Future/private"))
        self.assertIn("No differences in recorded", self.compare(second, "--only", "Future/Handout.txt"))
        self.assertIn("No differences in recorded", self.compare(second, "--only", "Notes.txt"))

    def test_recovery_full_capture_despite_selected_restore_and_removed_history(self):
        branches.create(self.root, "Alternative")
        second = self.later()
        branches.switch(self.root, "main")
        branches.mutate(self.root, "remove", "Alternative")
        self.assertIn('+Second', self.compare(second))
        (self.root / "Chapters/Opening.txt").write_text("unfinished opening")
        (self.root / "Notes.txt").write_text("unfinished notes")
        restoration.restore(self.root, self.first, ["Chapters"])
        recovery = restoration.read_operation(self.root)["protection"]
        names.mutate(self.root, "assign", "Saved work", identity=recovery)
        output = self.cli("compare", "--from", "main", "--to", "Saved work", "--only", "Notes.txt")
        self.assertIn("Kind: recovery", output)
        self.assertIn('+unfinished notes', output)
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        self.assertIn('+Second', self.compare(second))

    def test_readonly_during_pending_record_and_unsupported_working_contents(self):
        second = self.later()
        (self.root / "Notes.txt").write_text("unfinished")
        with mock.patch.object(core, "finish_record", side_effect=OSError("paused")):
            with self.assertRaises(OSError): core.record(self.root)
        (self.root / "link").symlink_to(self.root / "Notes.txt")
        self.assertIn('+Second', self.compare(second))
        self.cli("compare", ok=False)

    def test_readonly_during_pending_restore_switch_and_foreign_staging(self):
        second = self.later()
        (self.root / "Notes.txt").write_text("unfinished")
        with mock.patch.object(restoration, "finish", side_effect=OSError("paused")):
            with self.assertRaises(OSError): restoration.restore(self.root, self.first)
        self.compare(second)
        restoration.continue_restore(self.root)
        # The completed receipt stays untouched by comparison too.
        self.compare(second)
        branches.create(self.root, "Earlier", stay=True, identity=self.first)
        (self.root / "Notes.txt").write_text("more unfinished")
        with mock.patch.object(restoration, "finish", side_effect=OSError("paused switch")):
            with self.assertRaises(OSError): branches.switch(self.root, "Earlier", leave_work=True)
        self.compare(second)
        restoration.continue_restore(self.root, switching=True)
        core.git(self.root, "update-index", "--add", "--cacheinfo", "100644," + core.snapshot(self.root, self.first)[0]["Notes.txt"][1] + ",Foreign")
        self.compare(second)

    def test_readonly_pending_merge_conflicts_and_equivalent_name_rename(self):
        branches.create(self.root, "Alternative")
        second = self.later()
        branches.switch(self.root, "main")
        (self.root / "Chapters/Opening.txt").write_text("conflicting main")
        core.record(self.root)
        merging.prepare(self.root, "Alternative")
        output = self.cli("compare", "--from", "main", "--to", "Alternative")
        self.assertIn('merge-readiness', output)
        self.assertIn('+Second', output)
        merging.cancel(self.root)
        transaction = branches.transaction
        def interrupt(*args):
            transaction(*args)
            raise OSError("published, no acknowledgement")
        branches.create(self.root, "Essay")
        with mock.patch.object(branches, "transaction", side_effect=interrupt):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "Essay", "ESSAY")
        self.compare(second)
        self.cli("compare", "--from", "Essay", "--to", "main", ok=False)

    def test_unavailable_payload_seal_and_unknown_scope_never_mean_empty(self):
        second = self.later()
        seal_ref = core.VERSIONS + self.first
        seal = core.reference(self.root, seal_ref)
        core.git(self.root, "update-ref", "-d", seal_ref)
        self.compare(second, ok=False)
        core.git(self.root, "update-ref", seal_ref, seal)
        # Even an unselected missing payload prevents claiming a complete endpoint.
        blob = core.snapshot(self.root, self.first)[0]["Notes.txt"][1]
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.compare(second, "--only", "Chapters", ok=False)

    def test_unknown_scope_and_corrupt_payload_refuse_without_report(self):
        self.cli("exclude", "Future")
        second = core.record(self.root)[0]
        ref = core.VERSIONS + second
        seal = core.reference(self.root, ref)
        metadata = core.capture(self.root, second)[2]
        for altered in ({**metadata, "scope": "partial"}, {**metadata, "coverage": {}}, []):
            invalid = core.make_seal(self.root, second, altered)
            core.git(self.root, "update-ref", ref, invalid)
            self.compare(second, ok=False)
        core.git(self.root, "update-ref", ref, seal)
        blob = core.snapshot(self.root, self.first)[0]["Notes.txt"][1]
        path = self.root / ".git/objects" / blob[:2] / blob[2:]
        path.chmod(0o644)
        path.write_bytes(b"corrupted object")
        self.compare(second, "--only", "Chapters", ok=False)

    def test_observed_endpoint_movement_refuses_before_any_report(self):
        names.mutate(self.root, "assign", "Original", identity=self.first)
        second = self.later()
        observed = comparison.prepare(self.root, from_name="Original", to_name="main")
        core.git(self.root, "update-ref", core.MAIN, self.first)
        with self.assertRaises(core.Error): comparison.check(self.root, observed)
        args = cli.parser().parse_args(["compare", "--from-id", self.first, "--to-id", second])
        original_check = comparison.check
        count = 0
        def changed_after_render(root, observation):
            nonlocal count
            count += 1
            if count == 2:
                raise core.Error("retention changed while rendering")
            return original_check(root, observation)
        stdout = io.StringIO()
        before = self.inventory()
        with mock.patch.object(comparison, "check", side_effect=changed_after_render), contextlib.redirect_stdout(stdout):
            with self.assertRaises(core.Error): cli.recorded_comparison(self.root, args)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(self.inventory(), before)
