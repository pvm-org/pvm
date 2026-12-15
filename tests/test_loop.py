"""Disposable end-to-end preservation and refusal checks; no personal projects."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import core


CHECKOUT = Path(__file__).resolve().parents[1]
COMMAND = CHECKOUT / "bin" / "pvm"


def inventory(folder):
    """Independent filesystem oracle: bytes, folders, executable bit."""
    result = {}
    for directory, dirs, files in os.walk(folder):
        if Path(directory) == folder and ".git" in dirs:
            dirs.remove(".git")
        for name in dirs:
            path = Path(directory) / name
            result[path.relative_to(folder).as_posix()] = ("folder",)
        for name in files:
            path = Path(directory) / name
            result[path.relative_to(folder).as_posix()] = (
                "file", path.read_bytes(), bool(path.stat().st_mode & 0o111))
    return result


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "Book"
        self.root.mkdir()

    def cli(self, *args, cwd=None, ok=True, env=None):
        result = subprocess.run([sys.executable, str(COMMAND), *args], cwd=cwd or self.root,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def first(self):
        (self.root / "intro.txt").write_bytes(b"First\r\n")
        core.init(self.root)
        return core.record(self.root, "First draft")[0]

    def test_whole_loop_bytes_structure_git_access_and_noop(self):
        (self.root / "intro.txt").write_bytes(b"First\r\n")
        (self.root / "notes.txt").write_bytes(b"Notes\n")
        (self.root / "binary.dat").write_bytes(bytes(range(256)) * 4096)
        (self.root / "zero").touch()
        (self.root / "résumé folder").mkdir()
        (self.root / "résumé folder" / "empty folder").mkdir()
        executable = self.root / "script"
        executable.write_bytes(b"#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        original = inventory(self.root)
        self.cli("init")
        self.assertEqual(inventory(self.root), original)
        self.assertIn("No recorded versions", self.cli("history").stdout)
        self.cli("record", "--description", "First draft")
        first = core.reference(self.root, core.CURRENT)
        self.assertEqual(core.git(self.root, "show", first + ":intro.txt").stdout, b"First\r\n")
        (self.root / "intro.txt").write_bytes(b"Second\n")
        (self.root / "notes.txt").unlink()
        (self.root / "new.txt").write_bytes(b"New\n")
        executable.chmod(0o644)
        working = inventory(self.root)
        comparison = self.cli("compare").stdout
        self.assertIn('changed "intro.txt"', comparison)
        self.assertIn('removed "notes.txt"', comparison)
        self.assertIn('added "new.txt"', comparison)
        self.assertIn("Executable status changed", comparison)
        self.cli("record", "--description", "Second draft")
        second = core.reference(self.root, core.CURRENT)
        self.assertNotEqual(first, second)
        self.assertEqual(core.git(self.root, "rev-parse", second + "^").stdout.strip().decode(), first)
        self.assertEqual(core.git(self.root, "status", "--porcelain").stdout, b"")
        self.assertEqual(inventory(self.root), working)
        self.assertIn("no version created", self.cli("record").stdout)
        self.assertEqual(core.reference(self.root, core.CURRENT), second)
        self.assertIn("First", self.cli("show", "--id", first, "--only", "intro.txt").stdout)
        self.cli("copy", "--id", first, "--all", "--to", "../Retrieved")
        self.assertEqual(inventory(self.base / "Retrieved"), original)
        self.assertFalse((self.base / "Retrieved" / ".git").exists())
        self.assertEqual(inventory(self.root), working)
        self.assertEqual([i for i, _ in core.history(self.root)], [second, first])
        core.git(self.root, "fsck", "--full")

    def test_raw_bytes_despite_attributes_ignores_and_inherited_git_environment(self):
        (self.root / ".gitattributes").write_text("*.txt text eol=lf\n")
        (self.root / ".gitignore").write_text("ignored.txt\n")
        (self.root / "ignored.txt").write_bytes(b"Not excluded\r\n")
        env = dict(os.environ, GIT_DIR=str(self.base / "wrong"), GIT_WORK_TREE=str(self.base))
        self.cli("init", env=env)
        self.cli("record", env=env)
        identity = core.reference(self.root, core.CURRENT)
        out = core.copy_version(self.root, identity, self.base / "Raw")
        self.assertEqual((out / "ignored.txt").read_bytes(), b"Not excluded\r\n")
        self.assertEqual(inventory(out), inventory(self.root))

    def test_discovery_subfolders_and_nondestructive_initialization(self):
        identity = self.first()
        sub = self.root / "sub"
        sub.mkdir()
        self.assertIn(str(self.root), self.cli("status", cwd=sub).stdout)
        self.assertIn("Already managed", self.cli("init", cwd=sub).stdout)
        self.assertFalse((sub / ".git").exists())
        self.cli("copy", "--id", identity, "--all", "--to", "../../From sub", cwd=sub)
        self.assertTrue((self.base / "From sub" / "intro.txt").exists())
        self.cli("show", "--id", identity, "--only", "../intro.txt", cwd=sub, ok=False)
        self.cli("show", "--id", identity[:8], ok=False)
        self.cli("show", "--id", "HEAD", ok=False)

    def test_empty_project_and_structure_only_changes(self):
        core.init(self.root)
        self.assertEqual(core.record(self.root), (None, False))
        (self.root / "empty").mkdir()
        first = core.record(self.root)[0]
        (self.root / "empty").rmdir()
        second = core.record(self.root)[0]
        self.assertNotEqual(first, second)
        out = core.copy_version(self.root, first, self.base / "Empty folder copy")
        self.assertTrue((out / "empty").is_dir())
        out2 = core.copy_version(self.root, second, self.base / "Empty project copy")
        self.assertEqual(list(out2.iterdir()), [])

    def test_file_folder_type_change(self):
        first = self.first()
        (self.root / "intro.txt").unlink()
        (self.root / "intro.txt").mkdir()
        (self.root / "intro.txt" / "part").write_bytes(b"part")
        second = core.record(self.root)[0]
        old = core.copy_version(self.root, first, self.base / "Old")
        new = core.copy_version(self.root, second, self.base / "New")
        self.assertEqual((old / "intro.txt").read_bytes(), b"First\r\n")
        self.assertEqual((new / "intro.txt" / "part").read_bytes(), b"part")

    def test_unsupported_links_special_files_and_nested_git_stop_recording(self):
        first = self.first()
        outside = self.base / "outside"
        outside.write_bytes(b"Keep outside")
        link = self.root / "link"
        link.symlink_to(outside)
        self.cli("record", ok=False)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertEqual(outside.read_bytes(), b"Keep outside")
        link.unlink()
        fifo = self.root / "pipe"
        os.mkfifo(fifo)
        self.cli("record", ok=False)
        fifo.unlink()
        nested = self.root / "nested"
        nested.mkdir()
        (nested / ".git").mkdir()
        self.cli("record", ok=False)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)

    def test_foreign_git_is_not_adopted_and_help_does_not_initialize(self):
        self.cli("record", "--help")
        self.assertFalse((self.root / ".git").exists())
        core.git(self.root, "init", "--quiet", "--initial-branch=main")
        self.cli("init", ok=False)
        self.assertFalse((self.root / ".git" / "pvm").exists())
        missing = self.base / "missing"
        self.cli("init", str(missing), ok=False)
        self.assertFalse(missing.exists())

    def test_staged_intent_and_outside_commit_are_not_overwritten(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Staged")
        core.git(self.root, "add", "intro.txt")
        (self.root / "intro.txt").write_bytes(b"Working")
        index = (self.root / ".git" / "index").read_bytes()
        self.cli("record", ok=False)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        self.assertEqual((self.root / "intro.txt").read_bytes(), b"Working")
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        core.git(self.root, "commit", "-m", "Outside commit")
        outside = core.reference(self.root, core.MAIN)
        self.assertNotEqual(first, outside)
        self.cli("record", ok=False)
        self.assertEqual(core.reference(self.root, core.MAIN), outside)
        self.cli("copy", "--id", first, "--all", "--to", "../Still readable")
        self.assertEqual((self.base / "Still readable" / "intro.txt").read_bytes(), b"First\r\n")

    def test_copy_refuses_existing_inside_and_aliased_destinations(self):
        identity = self.first()
        existing = self.base / "Existing"
        existing.mkdir()
        (existing / "keep").write_bytes(b"Keep")
        for destination in (existing, self.root / "inside"):
            self.cli("copy", "--id", identity, "--all", "--to", str(destination), ok=False)
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.cli("copy", "--id", identity, "--all", "--to", str(alias / "inside"), ok=False)
        dangling = self.base / "dangling"
        dangling.symlink_to(self.base / "absent")
        self.cli("copy", "--id", identity, "--all", "--to", str(dangling), ok=False)
        self.assertEqual((existing / "keep").read_bytes(), b"Keep")
        self.assertFalse((self.root / "inside").exists())

    def test_missing_payload_or_capture_metadata_is_not_empty_scope(self):
        identity = self.first()
        tree, _ = core.commit_info(self.root, identity)
        blob = core.tree_entries(self.root, tree)["intro.txt"][1]
        object_path = self.root / ".git" / "objects" / blob[:2] / blob[2:]
        backup = object_path.read_bytes()
        object_path.unlink()
        self.cli("status", ok=False)
        self.cli("show", "--id", identity, ok=False)
        self.cli("copy", "--id", identity, "--all", "--to", "../Missing", ok=False)
        self.assertFalse((self.base / "Missing").exists())
        object_path.write_bytes(backup)
        core.git(self.root, "update-ref", "-d", core.VERSIONS + identity)
        self.cli("show", "--id", identity, ok=False)
        self.cli("copy", "--id", identity, "--all", "--to", "../Unknown", ok=False)
        self.assertFalse((self.base / "Unknown").exists())

    def test_retained_versions_and_metadata_survive_maintenance_and_branch_removal(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Second")
        second = core.record(self.root)[0]
        core.git(self.root, "update-ref", "-d", core.MAIN)
        core.git(self.root, "update-ref", "-d", core.CURRENT)
        core.git(self.root, "reflog", "expire", "--expire=now", "--all")
        core.git(self.root, "gc", "--prune=now")
        for n, identity in enumerate((first, second)):
            out = core.copy_version(self.root, identity, self.base / ("Retained%d" % n))
            self.assertEqual((out / "intro.txt").read_bytes(), b"First\r\n" if n == 0 else b"Second")

    def test_reading_does_not_change_refs_index_or_work(self):
        identity = self.first()
        (self.root / "intro.txt").write_bytes(b"Unrecorded\n")
        before = inventory(self.root)
        index = (self.root / ".git" / "index").read_bytes()
        refs = core.git(self.root, "show-ref").stdout
        for args in (("status",), ("compare",), ("history",), ("show", "--id", identity),
                     ("show", "--id", identity, "--only", "intro.txt")):
            self.cli(*args)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        self.assertEqual(core.git(self.root, "show-ref").stdout, refs)

    def test_default_whole_copy_keeps_source_and_destination_guards(self):
        identity = self.first()
        original = inventory(self.root)
        (self.root / "intro.txt").write_bytes(b"Unfinished current draft")
        before = inventory(self.root)
        refs = core.git(self.root, "show-ref").stdout
        index = (self.root / ".git/index").read_bytes()
        self.cli("copy", "--id", identity, "--to", "../Earlier")
        self.assertEqual(inventory(self.base / "Earlier"), original)
        self.assertFalse((self.base / "Earlier/.git").exists())
        self.cli("copy", "--id", identity, "--to", "../Earlier", ok=False)
        self.cli("copy", "--id", identity, "--to", "Inside", ok=False)
        self.cli("restore", "--id", identity, ok=False)
        self.assertEqual(inventory(self.root), before)
        self.assertEqual(inventory(self.base / "Earlier"), original)
        self.assertEqual(core.git(self.root, "show-ref").stdout, refs)
        self.assertEqual((self.root / ".git/index").read_bytes(), index)

    def test_failed_capture_does_not_publish_reduced_result(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Change")
        real = core.git

        def fail_write(root, *args, **kwargs):
            if args[0] == "hash-object":
                raise core.Error("Injected object write failure")
            return real(root, *args, **kwargs)

        before = inventory(self.root)
        with mock.patch.object(core, "git", side_effect=fail_write):
            with self.assertRaisesRegex(core.Error, "Injected"):
                core.record(self.root)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertEqual(inventory(self.root), before)

    def test_changed_capture_is_not_published(self):
        first = self.first()
        real = core.scan

        def changing(root, store=False):
            entries = real(root, store)
            if store:
                (root / "intro.txt").write_bytes(b"Edit during capture")
            return entries

        with mock.patch.object(core, "scan", side_effect=changing):
            with self.assertRaisesRegex(core.Error, "changed during capture"):
                core.record(self.root)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)

    def test_interrupted_publication_retry_finishes_original_capture_only(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Captured before interruption")
        real = core.git

        def interrupt_after_publish(root, *args, **kwargs):
            result = real(root, *args, **kwargs)
            if args[0] == "update-ref":
                raise core.Error("Injected interruption after reference publication")
            return result

        with mock.patch.object(core, "git", side_effect=interrupt_after_publish):
            with self.assertRaisesRegex(core.Error, "Injected"):
                core.record(self.root)
        published = core.reference(self.root, core.CURRENT)
        self.assertNotEqual(published, first)
        (self.root / "intro.txt").write_bytes(b"Later working edit")
        self.cli("status", ok=False)
        self.cli("show", "--id", published)
        resumed = self.cli("record").stdout
        self.assertIn("Completed interrupted recording", resumed)
        self.assertEqual((self.root / "intro.txt").read_bytes(), b"Later working edit")
        out = core.copy_version(self.root, published, self.base / "Captured")
        self.assertEqual((out / "intro.txt").read_bytes(), b"Captured before interruption")
        self.assertIn('changed "intro.txt"', self.cli("status").stdout)

    def test_corrupted_blob_bytes_do_not_produce_a_successful_copy(self):
        import zlib

        identity = self.first()
        entries, _ = core.snapshot(self.root, identity)
        blob = entries["intro.txt"][1]
        object_path = self.root / ".git" / "objects" / blob[:2] / blob[2:]
        object_path.chmod(0o600)
        object_path.write_bytes(zlib.compress(b"blob 7\0Corrupt"))
        self.cli("copy", "--id", identity, "--all", "--to", "../Corrupt", ok=False)
        self.assertFalse((self.base / "Corrupt").exists())

    def test_retry_does_not_clear_new_outside_staging(self):
        self.first()
        (self.root / "intro.txt").write_bytes(b"Captured")
        real = core.git

        def fail_index(root, *args, **kwargs):
            if args[0] == "read-tree":
                raise core.Error("Injected index failure")
            return real(root, *args, **kwargs)

        with mock.patch.object(core, "git", side_effect=fail_index):
            with self.assertRaises(core.Error):
                core.record(self.root)
        (self.root / "intro.txt").write_bytes(b"Outside staged")
        core.git(self.root, "add", "intro.txt")
        index = (self.root / ".git" / "index").read_bytes()
        self.cli("record", ok=False)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)
        self.assertTrue((self.root / ".git" / "pvm" / "record.json").exists())

    def test_process_kill_after_publication_is_discoverable_on_restart(self):
        self.first()
        (self.root / "intro.txt").write_bytes(b"Before kill")
        script = '''
import os, signal, sys
from pathlib import Path
from pvm import core
original = core.git
def interrupt(root, *args, **kwargs):
    result = original(root, *args, **kwargs)
    if args[0] == "update-ref":
        os.kill(os.getpid(), signal.SIGKILL)
    return result
core.git = interrupt
core.record(Path(sys.argv[1]))
'''
        env = dict(os.environ, PYTHONPATH=str(CHECKOUT))
        result = subprocess.run([sys.executable, "-c", script, str(self.root)], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)
        self.assertIn("Before kill", self.cli("show", "--id", core.reference(self.root, core.CURRENT),
                                              "--only", "intro.txt").stdout)
        self.cli("record")
        self.assertIn("No included changes", self.cli("status").stdout)

    def test_partial_copy_reports_failure_and_preserves_source(self):
        identity = self.first()
        source = inventory(self.root)
        with mock.patch.object(Path, "chmod", side_effect=OSError("Injected permission failure")):
            with self.assertRaisesRegex(core.Error, "Copy incomplete"):
                core.copy_version(self.root, identity, self.base / "Partial")
        self.assertTrue((self.base / "Partial").is_dir())
        self.assertEqual(inventory(self.root), source)

    def test_unsupported_options_do_not_mutate(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"New work")
        for args in (("record", "--exclude", "intro.txt"), ("restore", "--id", first),
                     ("branch", "Experiment", "--reset", first), ("exclude", "intro.txt", "--recursive")):
            self.cli(*args, ok=False)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertEqual((self.root / "intro.txt").read_bytes(), b"New work")

    def test_prepublication_failure_keeps_old_development_and_can_finish(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Prepared version")
        real = core.git

        def fail_publication(root, *args, **kwargs):
            if args[0] == "update-ref":
                raise core.Error("Injected publication failure")
            return real(root, *args, **kwargs)

        with mock.patch.object(core, "git", side_effect=fail_publication):
            with self.assertRaises(core.Error):
                core.record(self.root)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        (self.root / "intro.txt").write_bytes(b"Later work")
        self.cli("record")
        new = core.reference(self.root, core.CURRENT)
        self.assertNotEqual(new, first)
        out = core.copy_version(self.root, new, self.base / "Prepared")
        self.assertEqual((out / "intro.txt").read_bytes(), b"Prepared version")
        self.assertEqual((self.root / "intro.txt").read_bytes(), b"Later work")

    def test_mismatched_capture_binding_is_refused(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Second")
        second = core.record(self.root)[0]
        seal = core.reference(self.root, core.VERSIONS + second)
        core.git(self.root, "update-ref", core.VERSIONS + first, seal)
        self.cli("copy", "--id", first, "--all", "--to", "../Wrong binding", ok=False)
        self.assertFalse((self.base / "Wrong binding").exists())

    def test_retry_refuses_missing_prepared_payload_before_publication(self):
        first = self.first()
        (self.root / "intro.txt").write_bytes(b"Prepared payload")
        real = core.git

        def fail_publication(root, *args, **kwargs):
            if args[0] == "update-ref":
                raise core.Error("Injected publication failure")
            return real(root, *args, **kwargs)

        with mock.patch.object(core, "git", side_effect=fail_publication):
            with self.assertRaises(core.Error):
                core.record(self.root)
        pending = core.read_json(self.root / ".git" / "pvm" / "record.json")
        tree, _ = core.commit_info(self.root, pending["new"])
        blob = core.tree_entries(self.root, tree)["intro.txt"][1]
        (self.root / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        self.cli("record", ok=False)
        self.assertEqual(core.reference(self.root, core.CURRENT), first)
        self.assertEqual((self.root / "intro.txt").read_bytes(), b"Prepared payload")

    def test_missing_position_is_not_treated_as_new_project(self):
        first = self.first()
        core.git(self.root, "update-ref", "-d", core.MAIN)
        core.git(self.root, "update-ref", "-d", core.CURRENT)
        self.cli("record", ok=False)
        self.cli("history", ok=False)
        self.assertIsNone(core.reference(self.root, core.CURRENT))
        self.cli("show", "--id", first)

    def test_special_index_flags_are_not_cleared(self):
        self.first()
        core.git(self.root, "update-index", "--assume-unchanged", "intro.txt")
        index = (self.root / ".git" / "index").read_bytes()
        self.cli("record", ok=False)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index)

    def test_second_pvm_mutation_is_refused_while_lock_held(self):
        self.first()
        (self.root / "intro.txt").write_bytes(b"New")
        with core.locked(self.root):
            self.assertIn("Another PVM mutation", self.cli("record", ok=False).stderr)
        self.cli("record")


if __name__ == "__main__":
    unittest.main()
