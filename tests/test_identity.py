"""Identity invariants independent of packaging/install mechanics."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from pvm import identity


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-identity-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "pvm"
        self.root.mkdir()
        (self.root / "main.py").write_bytes(b"print('hello')\n")
        self.contract = {"entry_points": [["console_scripts", "pvm", "pvm.cli:main"]], "dependencies": []}

    def fingerprint(self):
        return identity.fingerprint(self.root, self.contract)

    def test_add_modify_rename_remove_resources_and_exact_reversion(self):
        original = self.fingerprint()
        resource = self.root / "nested/runtime.bin"
        resource.parent.mkdir()
        resource.write_bytes(b"one\0")
        added = self.fingerprint()
        resource.write_bytes(b"two\0")
        modified = self.fingerprint()
        renamed = resource.with_name("renamed.bin")
        resource.rename(renamed)
        moved = self.fingerprint()
        self.assertEqual(len({original, added, modified, moved}), 4)
        renamed.rename(resource)
        resource.write_bytes(b"one\0")
        self.assertEqual(self.fingerprint(), added)
        resource.unlink()
        self.assertEqual(self.fingerprint(), original)

    def test_location_timestamps_order_caches_and_nonruntime_files(self):
        (self.root / "z-resource.bin").write_bytes(b"A second file\0")
        (self.root / "nested").mkdir()
        (self.root / "nested/a.txt").write_text("A nested resource.")
        original = self.fingerprint()
        (self.base / "README.md").write_text("Documentation only.")
        (self.base / "test_new.py").write_text("Tests only.")
        (self.base / ".git").mkdir()
        (self.root / "__pycache__").mkdir()
        (self.root / "__pycache__/extra.pyc").write_bytes(b"cache")
        (self.root / ".DS_Store").touch()
        os.utime(self.root / "main.py", (1, 1))
        self.assertEqual(self.fingerprint(), original)
        copy = self.base / "different location"
        shutil.copytree(self.root, copy)
        self.assertEqual(identity.fingerprint(copy, self.contract), original)
        walk = os.walk
        def reverse(*args, **kwargs):
            for folder, dirs, files in walk(*args, **kwargs):
                yield folder, dirs[::-1], files[::-1]
        with mock.patch.object(identity.os, "walk", reverse):
            self.assertEqual(self.fingerprint(), original)

    def test_entry_points_and_dependency_declarations_affect_identity(self):
        original = self.fingerprint()
        self.contract["entry_points"][0][-1] = "pvm.cli:other"
        changed = self.fingerprint()
        self.assertNotEqual(changed, original)
        self.contract["dependencies"] = ["example>=1"]
        self.assertNotEqual(self.fingerprint(), changed)

    def test_unreadable_symlink_and_observed_concurrent_change_refuse_identity(self):
        with mock.patch.object(Path, "open", side_effect=PermissionError("cannot read")):
            with self.assertRaises(OSError):
                self.fingerprint()
        (self.root / "linked").symlink_to(self.root / "main.py")
        with self.assertRaises(identity.Error):
            self.fingerprint()
        (self.root / "linked").unlink()
        scan = identity.scan
        calls = []
        def changing(root):
            result = scan(root)
            calls.append(True)
            if len(calls) == 1:
                (self.root / "main.py").write_text("Changed during the examination.\n")
            return result
        with mock.patch.object(identity, "scan", changing):
            with self.assertRaisesRegex(identity.Error, "changed during examination"):
                self.fingerprint()
