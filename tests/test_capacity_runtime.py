"""Resource corrections retain exact identities, fresh evidence and strict read boundaries."""
import contextlib
import io
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest import mock
import zlib

from pvm import cli, core, coverage, objects
from test_loop import inventory


class CapacityRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="pvm-capacity-runtime-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "Project"
        self.root.mkdir()
        (self.root / "Assets/Empty").mkdir(parents=True)
        (self.root / "Assets/Illustration.bin").write_bytes(b"\0\xff" * (512*1024))
        (self.root / "Draft.txt").write_bytes(b"Draft\r\n")
        (self.root / "Draft.txt").chmod(0o755)
        core.init(self.root)
        coverage.mutate(self.root, "Excluded", "exclude")
        self.expected = inventory(self.root)
        self.first = core.record(self.root, "First")[0]
        (self.root / "Excluded").write_bytes(b"Excluded working contents")
        self.entries = core.snapshot(self.root, self.first)[0]
        self.blob = self.entries["Assets/Illustration.bin"][1]

    def damage_payload(self):
        data = b"z" * (1024*1024)
        path = self.root / ".git/objects" / self.blob[:2] / self.blob[2:]
        path.unlink()
        path.write_bytes(zlib.compress(b"blob " + str(len(data)).encode() + b"\0" + data))

    def test_blob_identity_matches_git_without_a_payload_sized_hashing_copy(self):
        for data in (b"", b"CRLF\r\n\0\xff", b"asset data" * (2*1024*1024)):
            expected = core.text(core.git(self.root, "hash-object", "--stdin", data=data))
            self.assertEqual(core.blob_id(data), expected)
        tracemalloc.start()
        try:
            actual = core.blob_id(data)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(actual, expected)
        self.assertLess(peak, len(data)//4)  # Detect a second full payload, not a timing target.

    def test_capture_batches_immutable_trees_but_rechecks_primary_protection(self):
        original = core.git
        with mock.patch.object(core, "git", wraps=original) as calls:
            entries, description, metadata = core.capture(self.root, self.first)
        self.assertEqual(entries, self.entries)
        self.assertEqual(description, "First")
        self.assertEqual(metadata["coverage"], {"Excluded": "exclude"})
        self.assertFalse(any(c.args[1] == "ls-tree" for c in calls.call_args_list))
        core.git(self.root, "update-ref", "-d", core.VERSIONS + self.first)
        with self.assertRaises(core.Error):
            core.capture(self.root, self.first)
        self.assertEqual((self.root / "Excluded").read_bytes(), b"Excluded working contents")

    def test_identical_subtrees_are_built_once_per_call_using_native_git(self):
        entries = {"A": ("040000", ""), "A/Empty": ("040000", ""),
                   "B": ("040000", ""), "B/Empty": ("040000", ""),
                   "Draft": ("100644", self.blob)}
        native = core.git
        with mock.patch.object(core, "git", wraps=native) as calls:
            first = core.make_tree(self.root, entries)
        writes = [c.kwargs["data"] for c in calls.call_args_list if c.args[1] == "mktree"]
        self.assertEqual(len(writes), len(set(writes)))
        self.assertEqual(len(writes), 3)  # Empty, repeated parent, project root.
        self.assertEqual(core.tree_entries(self.root, first), entries)
        with mock.patch.object(core, "git", wraps=native) as calls:
            self.assertEqual(core.make_tree(self.root, entries), first)
        self.assertEqual(sum(c.args[1] == "mktree" for c in calls.call_args_list), 3)

    def test_payload_verification_streams_deduplicates_and_rechecks_a_later_pass(self):
        repeated = {"A": ("100644", self.blob), "B": ("100755", self.blob)}
        request = objects.Reader._request
        reads = []
        def observed(reader, identity, kind, keep):
            reads.append((identity, kind, keep))
            return request(reader, identity, kind, keep)
        with mock.patch.object(core, "read_blob", side_effect=AssertionError("Full payload materialized")), \
                mock.patch.object(objects.Reader, "_request", observed):
            core.verify_payloads(self.root, repeated)
        self.assertEqual(reads, [(self.blob, "blob", False)])
        self.damage_payload()
        before = inventory(self.root)
        with self.assertRaises(core.Error):
            core.verify_payloads(self.root, repeated)
        self.assertEqual(inventory(self.root), before)

    def test_copy_validates_all_source_payloads_before_destination_then_reads_exact_bytes(self):
        target = self.base / "Copy"
        read = core.read_blob
        def materialize(root, identity):
            self.assertTrue(target.exists(), "Preflight unnecessarily materialized a full payload")
            return read(root, identity)
        with mock.patch.object(core, "read_blob", side_effect=materialize):
            core.copy_version(self.root, self.first, target)
        self.assertEqual(inventory(target), self.expected)
        self.damage_payload()
        with self.assertRaises(core.Error):
            core.copy_version(self.root, self.first, self.base / "Bad copy")
        self.assertFalse((self.base / "Bad copy").exists())

    def test_large_selected_inspection_verifies_bytes_without_materialization(self):
        args = cli.parser().parse_args(["show", "--id", self.first, "--only", "Assets/Illustration.bin"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(core, "read_blob", side_effect=AssertionError("Full preview payload materialized")):
            cli.show_version(self.root, args)
        self.assertIn("Binary/non-UTF-8 or large file: 1048576 bytes", output.getvalue())
        args.only = "Draft.txt"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cli.show_version(self.root, args)
        self.assertIn("Draft\\u000d\n", output.getvalue())
        self.damage_payload()
        args.only = "Assets/Illustration.bin"
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(core.Error):
            cli.show_version(self.root, args)
        self.assertNotIn("Binary/non-UTF-8 or large file:", output.getvalue())
