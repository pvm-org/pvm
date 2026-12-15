"""Preservation reasons and availability remain separate, observable, and read-only."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, cli, core, merging, names, restoration, retention

CHECKOUT = Path(__file__).resolve().parents[1]


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-retention-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "Opening.txt").write_bytes(b"first\r\n")
        (self.root / "Research.bin").write_bytes(b"research\0\xff")
        (self.root / "Empty").mkdir()
        self.first = core.record(self.root, "First draft")[0]

    def inventory(self):
        return {str(p.relative_to(self.root)): (p.lstat().st_mode, p.lstat().st_mtime_ns,
                    os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def cli(self, *args, ok=True):
        before = self.inventory()
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        self.assertEqual(self.inventory(), before)
        return result.stdout + result.stderr

    def later(self, text="later"):
        (self.root / "Opening.txt").write_text(text)
        return core.record(self.root, text)[0]

    def test_overlapping_branch_ancestry_aliases_and_prototype_safeguards(self):
        branches.create(self.root, "Alternative", stay=True)
        names.mutate(self.root, "assign", "First draft", identity=self.first)
        names.mutate(self.root, "assign", "Original", identity=self.first)
        second = self.later()
        names.mutate(self.root, "assign", "Second", identity=second)
        data = retention.Inventory(self.root)
        covering = [r for r in data.reasons if self.first in r["scope"]]
        self.assertEqual(len(covering), 4)  # Two branches and two independent aliases, not name Second.
        self.assertEqual(data.versions[self.first]["availability"], "available")
        main = next(r for r in covering if r["kind"] == "branch" and r["label"] == "main")
        output = self.cli("retention", "--reason", main["id"])
        self.assertIn(self.first, output)
        self.assertIn(second, output)
        output = self.cli("retention", "--id", self.first)
        self.assertIn("Git ancestry dependency of name:", output)
        self.assertIn("Technical capture safeguard", output)
        self.assertIn("No automatic expiry", output)
        self.cli("retention", "--from", "First DRAFT")
        self.cli("retention", "--from", "Second", "--id", second, ok=False)
        self.cli("retention", "--id", self.first[:8], ok=False)
        self.cli("retention", "--reason", "missing", ok=False)
        self.cli("retention", "--reason", "", ok=False)
        self.cli("retention", "--id", "", ok=False)
        self.cli("release", "--reason", main["id"], ok=False)

    def test_removed_line_intermediates_reused_names_and_stable_observation_reference(self):
        branches.create(self.root, "Long ending")
        second = self.later("middle")
        third = self.later("last")
        branches.switch(self.root, "main")
        branches.mutate(self.root, "remove", "Long ending")
        data = retention.Inventory(self.root)
        removed = next(r for r in data.reasons if r["kind"] == "removed")
        self.assertEqual(removed["scope"], {self.first, second, third})
        branches.create(self.root, "Long ending", stay=True)
        names.mutate(self.root, "assign", "Retained middle", identity=second)
        self.assertEqual(next(r for r in retention.Inventory(self.root).reasons if r["kind"] == "removed")["id"], removed["id"])
        output = self.cli("retention", "--reason", removed["id"])
        self.assertIn("historical branch spelling, not a live alias", output)
        self.assertIn("Retained middle", output)
        self.assertEqual(retention.Inventory(self.root).select_name("Long ending"), self.first)
        # Re-removing the identical name/tip is an existing continuous marker, not a new event.
        branches.mutate(self.root, "remove", "Long ending")
        branches.create(self.root, "Long ending", stay=True, identity=third)
        branches.mutate(self.root, "remove", "Long ending")
        self.assertEqual(next(r for r in retention.Inventory(self.root).reasons if r["kind"] == "removed")["id"], removed["id"])

    def test_named_recovery_scope_is_full_capture_and_origins_stay_historical(self):
        (self.root / "Opening.txt").write_text("unfinished")
        (self.root / "Research.bin").write_bytes(b"unfinished\0")
        restoration.restore(self.root, self.first, ["Opening.txt"])
        recovery = restoration.read_operation(self.root)["protection"]
        names.mutate(self.root, "assign", "Saved work", identity=recovery)
        branches.mutate(self.root, "rename", "main", "Book")
        data = retention.Inventory(self.root)
        reason = next(r for r in data.reasons if r["kind"] == "recovery")
        self.assertEqual(reason["scope"], {recovery})
        output = self.cli("retention", "--reason", reason["id"])
        self.assertIn('Historical branch: "main"', output)
        self.assertIn('requested scope: "Opening.txt"', output)
        self.assertIn("Preserves the full covered capture", output)
        self.assertIn("Fixed version name", output)
        self.assertEqual(data.versions[recovery]["availability"], "available")

    def test_damage_keeps_reasons_and_other_versions_inspectable(self):
        second = self.later()
        names.mutate(self.root, "assign", "Original", identity=self.first)
        blob = core.snapshot(self.root, self.first)[0]["Opening.txt"][1]
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        data = retention.Inventory(self.root)
        self.assertEqual(data.versions[self.first]["availability"], "unavailable")
        self.assertEqual(data.versions[second]["availability"], "available")
        output = self.cli("retention", "--from", "Original")
        self.assertIn("Unmet preservation commitment", output)
        self.assertIn("Fixed version name", output)
        self.cli("retention")
        self.assertIn("pvm retention", self.cli("history", ok=False))

    def test_missing_capture_anchor_surviving_name_and_missing_name_payload(self):
        names.mutate(self.root, "assign", "Original", identity=self.first)
        seal = core.reference(self.root, core.VERSIONS + self.first)
        core.git(self.root, "update-ref", "-d", core.VERSIONS + self.first)
        data = retention.Inventory(self.root)
        self.assertEqual(data.versions[self.first]["availability"], "available")
        self.assertEqual(data.versions[self.first]["anchors"], [])
        self.assertIn("capture safeguard: not observed", self.cli("retention", "--from", "Original"))
        (self.root / ".git/objects" / seal[:2] / seal[2:]).unlink()
        data = retention.Inventory(self.root)
        named = next(r for r in data.reasons if r["kind"] == "name")
        self.assertIsNone(named["version"])
        self.assertIn("Target identity is unknown", self.cli("retention", "--reason", named["id"]))
        self.assertEqual(data.versions[self.first]["availability"], "unknown")
        self.cli("retention", "--from", "Original", ok=False)

    def test_missing_ancestor_partial_scope_and_physical_presence_not_commitment(self):
        second = self.later()
        seal = core.reference(self.root, core.VERSIONS + self.first)
        core.git(self.root, "update-ref", "-d", core.VERSIONS + self.first)
        (self.root / ".git/objects" / self.first[:2] / self.first[2:]).unlink()
        data = retention.Inventory(self.root)
        branch = next(r for r in data.reasons if r["kind"] == "branch")
        self.assertEqual(branch["scope"], {self.first, second})
        self.assertTrue(branch["issues"])
        self.assertIn("incomplete evidence", self.cli("retention", "--reason", branch["id"]))
        # A loose commit with the same tree has no PVM commitment or capture interpretation.
        tree = core.commit_info(self.root, second)[0]
        orphan = core.text(core.git(self.root, "commit-tree", tree, data=b"Outside Git\n"))
        output = self.cli("retention", "--id", orphan)
        self.assertIn("No product reason identified", output)
        self.assertIn("scope cannot be established", output)
        self.assertNotIn("eligible", output)

    def test_fixed_scope_availability_does_not_scan_excluded_or_dirty_work(self):
        # Coverage's existing writer is invoked only to prepare the fixture.
        subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), "exclude", "Research.bin"], cwd=self.root, check=True, capture_output=True)
        covered = core.record(self.root)[0]
        (self.root / "Research.bin").unlink()
        (self.root / "Research.bin").symlink_to(self.root / "Opening.txt")
        (self.root / "Opening.txt").write_text("unfinished")
        core.git(self.root, "update-index", "--add", "--cacheinfo", "100644," + core.snapshot(self.root, self.first)[0]["Opening.txt"][1] + ",Staged")
        output = self.cli("retention", "--id", covered)
        self.assertIn('exclude "Research.bin"', output)
        self.assertIn("availability: available", output)
        self.assertEqual(retention.Inventory(self.root).versions[self.first]["availability"], "available")

    def test_pending_record_restore_merge_and_rename_are_only_observed(self):
        self.later()
        with mock.patch.object(core, "finish_record", side_effect=OSError("paused")):
            (self.root / "Opening.txt").write_text("prepared")
            with self.assertRaises(OSError): core.record(self.root)
        self.assertIn("record.json: prepared", self.cli("retention"))
        core.record(self.root)
        with mock.patch.object(restoration, "finish", side_effect=OSError("paused")):
            with self.assertRaises(OSError): restoration.restore(self.root, self.first)
        self.assertIn("restore.json: active", self.cli("retention"))
        restoration.continue_restore(self.root)
        branches.create(self.root, "Alternative")
        self.later("alternative")
        branches.switch(self.root, "main")
        merging.prepare(self.root, "Alternative")
        self.assertIn("merge.json: review", self.cli("retention", "--storage"))
        merging.cancel(self.root)
        transaction = branches.transaction
        def interrupt(*args):
            transaction(*args)
            raise OSError("published rename")
        with mock.patch.object(branches, "transaction", side_effect=interrupt):
            with self.assertRaises(OSError): branches.mutate(self.root, "rename", "main", "Book")
        data = retention.Inventory(self.root)
        self.assertEqual(len([r for r in data.reasons if r["kind"] == "branch"]), 2)  # One renamed branch + Alternative.
        self.assertIn("rename pending", self.cli("retention", "--from", "Book"))
        self.cli("retention")

    def test_corrupt_receipts_and_symbolic_or_unknown_refs_disclose_uncertainty(self):
        (self.root / ".git/pvm/merge.json").write_text("bad json")
        core.git(self.root, "symbolic-ref", branches.ref_for("Unexpected"), core.MAIN)
        core.git(self.root, "update-ref", "refs/tags/External", self.first)
        output = self.cli("retention", "--id", self.first)
        self.assertIn("pending-operation evidence unreadable", output)
        self.assertIn("Unexpected symbolic preservation reference", output)
        self.assertIn("refs/tags/External", output)
        self.assertIn("other commitments/dependencies may exist", output)
        self.assertIn("availability: available", output)

    def test_unknown_scope_corrupt_metadata_and_storage_are_not_release_estimates(self):
        seal = core.make_seal(self.root, self.first, {"scope": "partial"})
        core.git(self.root, "update-ref", core.VERSIONS + self.first, seal)
        output = self.cli("retention", "--storage")
        self.assertIn("availability: unknown", output)
        self.assertIn("Recorded scope cannot be established", output)
        self.assertIn("size-pack:", output)
        self.assertIn("neither logical retained size nor reclaimable space", output)
        self.assertIn("no per-version estimate", output)

    def test_empty_initial_project_has_no_invented_capture_or_reason(self):
        self.root = Path(self.temp.name).resolve() / "Initial"
        self.root.mkdir()
        core.init(self.root)
        output = self.cli("retention", "--storage")
        self.assertIn("No recorded identities discovered", output)
        self.assertIn("No product reasons identified", output)
        self.cli("retention", "--from", "main", ok=False)

    def test_merged_history_follows_both_parents_even_with_shallow_git_hint(self):
        branches.create(self.root, "Alternative")
        second = self.later("side")
        branches.switch(self.root, "main")
        (self.root / "New.txt").write_text("main addition")
        third = core.record(self.root)[0]
        merging.prepare(self.root, "Alternative")
        merging.complete(self.root)
        tip = core.reference(self.root, core.MAIN)
        (self.root / ".git/shallow").write_text(tip + "\n")
        data = retention.Inventory(self.root)
        reason = next(r for r in data.reasons if r["kind"] == "branch" and r["label"] == "main")
        self.assertEqual(reason["scope"], {self.first, second, third, tip})
        self.assertFalse(reason["issues"])
        self.cli("retention", "--reason", reason["id"])

    def test_observation_changes_refuse_without_partial_report(self):
        data = retention.Inventory(self.root)
        branches.create(self.root, "Alternative", stay=True)
        with self.assertRaises(core.Error): data.check()
        args = cli.parser().parse_args(["retention"])
        original = retention.Inventory.check
        count = 0
        def changing(value):
            nonlocal count
            count += 1
            if count == 2: raise core.Error("changed during rendering")
            original(value)
        output = io.StringIO()
        before = self.inventory()
        with mock.patch.object(retention.Inventory, "check", autospec=True, side_effect=changing), contextlib.redirect_stdout(output):
            with self.assertRaises(core.Error): cli.retention_command(self.root, args)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(self.inventory(), before)
