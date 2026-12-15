"""Specific release lifetimes, interrupted publication, and post-reclamation preservation."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from pvm import branches, core, coverage, merging, names, release, restoration, retention
from test_loop import inventory

CHECKOUT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-release-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()
        core.init(self.root)
        (self.root / "Opening.txt").write_bytes(b"first\r\n")
        (self.root / "Cover.bin").write_bytes(b"opaque\0\xff")
        (self.root / "Tool").write_bytes(b"executable")
        (self.root / "Tool").chmod(0o755)
        (self.root / "Empty").mkdir()
        self.first = core.record(self.root, "First")[0]
        self.original = inventory(self.root)

    def management(self):
        return {str(p.relative_to(self.root)): (p.lstat().st_mode, p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in (self.root / ".git").rglob("*")}

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CHECKOUT / "bin/pvm"), *args], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def recovery(self, text="unfinished"):
        (self.root / "Opening.txt").write_text(text)
        restoration.restore(self.root, self.first, ["Opening.txt"])
        version = restoration.read_operation(self.root)["protection"]
        reason = next(r for r in retention.Inventory(self.root).reasons if r["kind"] == "recovery" and r["version"] == version)
        return version, reason["id"]

    def alternative(self):
        branches.create(self.root, "Long ending")
        (self.root / "Opening.txt").write_text("middle")
        middle = core.record(self.root)[0]
        middle_files = inventory(self.root)
        (self.root / "Opening.txt").write_text("last")
        tip = core.record(self.root)[0]
        tip_files = inventory(self.root)
        branches.switch(self.root, "main")
        branches.mutate(self.root, "remove", "Long ending")
        reason = next(r for r in retention.Inventory(self.root).reasons if r["kind"] == "removed")
        return middle, tip, reason["id"], middle_files, tip_files

    def reclaim(self):
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")

    def copied(self, version, expected, name):
        destination = core.copy_version(self.root, version, self.base / name)
        self.assertEqual(inventory(destination), expected)

    def test_recovery_preview_final_release_and_real_reclamation(self):
        version, reason = self.recovery()
        (self.root / "Opening.txt").write_text("later unfinished work")
        before, management = inventory(self.root), self.management()
        text = self.cli("release", "--reason", reason, "--preview")
        self.assertIn("loses its final observed product commitment", text)
        self.assertIn("format 5", text)
        self.assertEqual(self.management(), management)
        self.cli("release", "--reason", reason)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(core.reference(self.root, core.MAIN), self.first)
        self.assertEqual(coverage.current(self.root), {})
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json")["format"], 5)
        self.assertIsNone(core.reference(self.root, core.RECOVERIES + version))
        # Logical release precedes physical collection; detached evidence does not pin the commit.
        self.assertEqual(core.git(self.root, "cat-file", "-e", version, check=False).returncode, 0)
        self.cli("copy", "--id", version, "--to", "../No undo", ok=False)
        self.assertIn("availability: available", self.cli("retention", "--id", version))
        self.reclaim()
        self.assertNotEqual(core.git(self.root, "cat-file", "-e", version, check=False).returncode, 0)
        self.assertIn("availability: unavailable", self.cli("retention", "--id", version))
        self.assertIn("ended", self.cli("retention", "--reason", reason))
        management = self.management()
        self.assertIn("already ended", self.cli("release", "--reason", reason))
        self.assertEqual(self.management(), management)
        self.copied(self.first, self.original, "Still exact")

    def test_named_recovery_keeps_exact_capture_and_does_not_restart_reason(self):
        version, reason = self.recovery()
        expected = dict(self.original, **{"Opening.txt": ("file", b"unfinished", False)})
        names.mutate(self.root, "assign", "Saved", identity=version)
        names.mutate(self.root, "assign", "Alias", identity=version)
        self.cli("release", "--reason", reason)
        self.reclaim()
        self.copied(version, expected, "Named recovery")
        data = retention.Inventory(self.root)
        self.assertFalse(any(r["kind"] == "recovery" and r["version"] == version for r in data.reasons))
        self.assertEqual(len([r for r in data.reasons if r["kind"] == "name" and r["version"] == version]), 2)
        self.assertIn("ended", self.cli("retention", "--id", version))
        newer, new_reason = self.recovery("different unfinished")
        self.assertNotEqual(reason, new_reason)
        self.assertEqual(len(new_reason.split(":")[1]), 32)
        self.cli("release", "--reason", reason)
        self.assertIsNotNone(core.reference(self.root, core.RECOVERIES + newer))

    def test_removed_lifetime_recreation_cannot_be_released_by_old_reference(self):
        middle, tip, old, middle_files, tip_files = self.alternative()
        names.mutate(self.root, "assign", "Long draft", identity=tip)
        output = self.cli("release", "--reason", old, "--preview")
        self.assertIn("kept as a required ancestry/dependency", output)
        self.cli("release", "--reason", old)
        self.reclaim()
        self.copied(middle, middle_files, "Intermediate dependency")
        self.copied(tip, tip_files, "Named tip")
        branches.create(self.root, "Long ending", stay=True, identity=tip)
        branches.mutate(self.root, "remove", "Long ending")
        new = next(r["id"] for r in retention.Inventory(self.root).reasons if r["kind"] == "removed")
        self.assertNotEqual(old, new)
        before = self.management()
        self.assertIn("already ended", self.cli("release", "--reason", old))
        self.assertEqual(self.management(), before)
        names.mutate(self.root, "remove", "Long draft")
        self.cli("release", "--reason", new)
        self.reclaim()
        for version in (middle, tip):
            self.assertNotEqual(core.git(self.root, "cat-file", "-e", version, check=False).returncode, 0)
        self.copied(self.first, self.original, "Main after two lifetimes")
        self.cli("history", "--all")

    def test_other_branch_and_recovery_protection_survive_removed_line_release(self):
        middle, tip, reason, middle_files, tip_files = self.alternative()
        branches.create(self.root, "Keep middle", stay=True, identity=middle)
        recovery, recovery_reason = self.recovery()
        self.cli("release", "--reason", reason)
        self.reclaim()
        self.assertNotEqual(core.git(self.root, "cat-file", "-e", tip, check=False).returncode, 0)
        self.copied(middle, middle_files, "Other branch")
        self.copied(self.first, self.original, "Shared root")
        self.assertTrue(any(r["id"] == recovery_reason for r in retention.Inventory(self.root).reasons))
        self.assertIsNotNone(core.reference(self.root, core.RECOVERIES + recovery))
        self.cli("release", "--reason", recovery_reason)

    def test_unavailable_payload_can_end_known_commitment_but_uncertain_evidence_refuses(self):
        version, reason = self.recovery()
        blob = core.snapshot(self.root, version)[0]["Opening.txt"][1]
        (self.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assertIn("unavailable", self.cli("release", "--reason", reason, "--preview"))
        self.cli("release", "--reason", reason)
        record = release.catalog(self.root)[reason][2]
        self.assertEqual(record["unavailable"], [version])
        second, second_reason = self.recovery("another")
        seal = core.reference(self.root, core.RECOVERIES + second)
        (self.root / ".git/objects" / seal[:2] / seal[2:]).unlink()
        before = self.management()
        self.cli("release", "--reason", second_reason, ok=False)
        self.assertEqual(self.management(), before)
        self.assertEqual((self.root / ".git" / (core.RECOVERIES + second)).read_text().strip(), seal)

    def test_pending_operations_wrong_references_and_external_changes_refuse(self):
        version, reason = self.recovery()
        before = self.management()
        for ref in (version, "missing", "", "branch:" + "a" * 64):
            self.cli("release", "--reason", ref, ok=False)
        self.assertEqual(self.management(), before)
        with mock.patch.object(restoration, "finish", side_effect=OSError("paused restore")):
            (self.root / "Opening.txt").write_text("work")
            with self.assertRaises(OSError): restoration.restore(self.root, self.first)
        before = self.management()
        self.cli("release", "--reason", reason, ok=False)
        self.assertEqual(self.management(), before)
        restoration.continue_restore(self.root)
        branches.create(self.root, "Alternative")
        (self.root / "Opening.txt").write_text("side")
        core.record(self.root)
        branches.switch(self.root, "main")
        merging.prepare(self.root, "Alternative")
        self.cli("release", "--reason", reason, ok=False)
        merging.cancel(self.root)
        core.git(self.root, "update-ref", "refs/pvm/unknown-obligation", self.first)
        before = self.management()
        self.cli("release", "--reason", reason, ok=False)
        self.assertEqual(self.management(), before)

    def test_interrupted_format_initialization_preserves_all_and_pauses_writers(self):
        version, reason = self.recovery()
        refs = core.git(self.root, "show-ref").stdout
        with mock.patch.object(branches, "transaction", side_effect=OSError("before bootstrap publication")):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json")["format"], 5)
        self.assertEqual(core.git(self.root, "show-ref").stdout, refs)
        self.assertFalse(release.ready(self.root))
        self.assertIn("initialization is pending", self.cli("retention"))
        self.cli("record", ok=False)
        self.cli("name", "Blocked", "--id", self.first, ok=False)
        self.cli("release", "--reason", reason)
        self.assertTrue(release.ready(self.root))
        self.copied(self.first, self.original, "After bootstrap continuation")

    def test_interrupted_release_has_durable_intent_and_rechecks_continuing_assignments(self):
        version, reason = self.recovery()
        with mock.patch.object(release, "finish", side_effect=OSError("after intent")):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        self.assertEqual(release.catalog(self.root)[reason][2]["state"], "ending")
        self.assertIsNotNone(core.reference(self.root, core.RECOVERIES + version))
        self.cli("record", ok=False)
        self.cli("exclude", "Cover.bin", ok=False)
        self.cli("release", "--reason", reason, "--preview")
        core.git(self.root, "update-ref", "refs/tags/Outside", self.first)
        self.cli("release", "--reason", reason, ok=False)
        self.assertIsNotNone(core.reference(self.root, core.RECOVERIES + version))
        core.git(self.root, "update-ref", "-d", "refs/tags/Outside")
        self.cli("release", "--reason", reason)
        self.copied(self.first, self.original, "After interrupted release")

    def test_lost_ack_after_deletion_and_partial_ref_removal_resume_without_payloads(self):
        middle, tip, reason, _, _ = self.alternative()
        with mock.patch.object(release, "finish", side_effect=OSError("prepared")):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        record = release.catalog(self.root)[reason][2]
        # Simulate a process dying during the deletion batch, after one authorized removal.
        core.git(self.root, "update-ref", "-d", core.VERSIONS + tip)
        transaction = branches.transaction
        def lose_ack(root, commands):
            result = transaction(root, commands)
            if any(c.startswith("delete ") for c in commands):
                raise OSError("deleted, acknowledgement lost")
            return result
        with mock.patch.object(branches, "transaction", side_effect=lose_ack):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        self.assertEqual(release.catalog(self.root)[reason][2]["state"], "ending")
        self.reclaim()
        self.cli("release", "--reason", reason)
        self.assertEqual(release.catalog(self.root)[reason][2]["state"], "ended")
        self.copied(self.first, self.original, "After partial deletion and reclamation")

    def test_real_killed_release_resumes_fixed_reason_without_working_changes(self):
        version, reason = self.recovery()
        before = inventory(self.root)
        flag = self.base / "At boundary"
        code = """from pathlib import Path
import time
from pvm import release
root=Path(%r)
original=release.finish
def pause(*args):
    Path(%r).write_text('ready')
    time.sleep(120)
    return original(*args)
release.finish=pause
release.perform(root,%r)
""" % (str(self.root), str(flag), reason)
        process = subprocess.Popen([sys.executable, "-c", code], cwd=CHECKOUT)
        try:
            deadline = time.monotonic() + 20
            while not flag.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(flag.exists())
            process.send_signal(signal.SIGKILL)
            process.wait(timeout=5)
        finally:
            if process.poll() is None: process.kill(); process.wait()
        self.assertEqual(inventory(self.root), before)
        self.cli("release", "--reason", reason)
        self.reclaim()
        self.copied(self.first, self.original, "After killed process")

    def test_partial_initialization_with_readiness_ref_resumes_without_reassignment(self):
        version, reason = self.recovery()
        middle, tip, removed, _, _ = self.alternative()
        transaction = branches.transaction
        def partial(root, commands):
            creates = [c for c in commands if c.startswith("create ")]
            transaction(root, [creates[0], next(c for c in creates if release.READY in c)])
            raise OSError("partial publication")
        with mock.patch.object(branches, "transaction", side_effect=partial):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        self.assertFalse(release.ready(self.root))
        self.cli("record", ok=False)
        self.cli("release", "--reason", reason)
        self.assertTrue(release.ready(self.root))
        self.assertEqual(release.catalog(self.root)[removed][2]["state"], "active")
        self.reclaim()
        self.copied(self.first, self.original, "Partial bootstrap root")
        self.assertEqual(core.git(self.root, "cat-file", "-e", tip, check=False).returncode, 0)

    def test_coverage_and_staged_work_unchanged_and_malformed_lifetimes_refuse(self):
        coverage.mutate(self.root, "Cover.bin", "exclude")
        core.record(self.root)
        version, reason = self.recovery()
        (self.root / "Opening.txt").write_text("new draft")
        core.git(self.root, "add", "Opening.txt")
        index = (self.root / ".git/index").read_bytes()
        before, rules = inventory(self.root), coverage.current(self.root)
        self.cli("release", "--reason", reason)
        self.assertEqual((self.root / ".git/index").read_bytes(), index)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(coverage.current(self.root), rules)
        core.git(self.root, "reset", "--mixed", "HEAD")
        coverage.mutate(self.root, "Cover.bin", "include")
        self.assertEqual(core.read_json(self.root / ".git/pvm/project.json")["format"], 5)
        version, reason = self.recovery("later recovery")
        ref, target, value = release.catalog(self.root)[reason]
        corrupt = dict(value, scope=[self.first, version])
        core.git(self.root, "update-ref", ref, release.blob(self.root, corrupt), target)
        before = self.management()
        self.cli("release", "--reason", reason, ok=False)
        self.assertEqual(self.management(), before)

    def test_named_merge_keeps_both_parent_captures_after_both_removal_releases(self):
        branches.create(self.root, "Text")
        (self.root / "Opening.txt").write_text("Text revised")
        left = core.record(self.root)[0]
        left_files = inventory(self.root)
        branches.create(self.root, "Cover", identity=self.first)
        (self.root / "Cover.bin").write_bytes(b"new opaque\0")
        right = core.record(self.root)[0]
        right_files = inventory(self.root)
        branches.switch(self.root, "Text")
        merging.prepare(self.root, "Cover")
        merging.complete(self.root)
        merged = core.reference(self.root, core.CURRENT)
        merged_files = inventory(self.root)
        names.mutate(self.root, "assign", "Integrated", identity=merged)
        branches.switch(self.root, "main")
        branches.mutate(self.root, "remove", "Text")
        branches.mutate(self.root, "remove", "Cover")
        for item in retention.Inventory(self.root).reasons:
            if item["kind"] == "removed":
                self.cli("release", "--reason", item["id"])
        self.reclaim()
        for version, expected in ((left, left_files), (right, right_files), (merged, merged_files)):
            self.copied(version, expected, version)
        self.copied(self.first, self.original, "Merge shared original")
        self.assertFalse(retention.Inventory(self.root).issues)

    def test_truncated_detached_evidence_and_missing_ready_record_refuse_safely(self):
        version, reason = self.recovery()
        with mock.patch.object(release, "finish", side_effect=OSError("after intent")):
            with self.assertRaises(OSError): release.perform(self.root, reason)
        ref, target, record = release.catalog(self.root)[reason]
        corrupt = dict(record, evidence={version: record["evidence"][version].split("\n\n")[0] + "\n"})
        core.git(self.root, "update-ref", ref, release.blob(self.root, corrupt), target)
        before = self.management()
        self.assertIn("unreadable or inconsistent", self.cli("retention"))
        self.cli("release", "--reason", reason, ok=False)
        self.assertEqual(self.management(), before)
        core.git(self.root, "update-ref", ref, target)
        self.cli("release", "--reason", reason)
        ready = core.reference(self.root, release.READY)
        core.git(self.root, "update-ref", "-d", release.READY)
        before = self.management()
        self.assertIn("no legacy commitments inferred", self.cli("retention"))
        self.cli("record", ok=False)
        self.cli("release", "--reason", reason, ok=False)
        self.assertEqual(self.management(), before)
        core.git(self.root, "update-ref", release.READY, ready)
        self.assertIn("already ended", self.cli("release", "--reason", reason))
