"""Journey guidance must identify pending state and supply safe, read-only actions."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, restoration
from test_loop import inventory

ROOT = Path(__file__).resolve().parents[1]


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pvm-experience-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        core.init(self.root)

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(ROOT/'bin/pvm'), *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def management(self):
        return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (self.root/'.git').rglob('*') if p.is_file()}

    def test_history_help_and_discovery_do_not_change_project(self):
        (self.root/'Notes.txt').write_text('Notes\n')
        core.record(self.root, 'First draft')
        files, management = inventory(self.root), self.management()
        help_text = ' '.join(self.cli('history','--help').split())
        self.assertIn('outside this branch', help_text)
        self.assertIn('recovery versions', help_text)
        self.assertIn('pvm history --all', self.cli('history'))
        self.assertNotIn('Other branches, removed development, and set-aside work:', self.cli('history','--all'))
        self.assertIn('pvm history --all', ' '.join(self.cli('restore','--help').split()))
        self.assertEqual(inventory(self.root), files)
        self.assertEqual(self.management(), management)

    def test_no_differences_does_not_hide_pending_restoration(self):
        (self.root/'Notes.txt').write_text('Original\n')
        first = core.record(self.root, 'First')[0]
        (self.root/'Notes.txt').write_text('Displaced work\n')
        replace = os.replace
        def interrupted(source, target):
            replace(source, target)
            if self.root in Path(target).parents and self.root/'.git' not in Path(target).parents:
                raise OSError('Interrupted after working replacement')
        with mock.patch.object(restoration.os, 'replace', side_effect=interrupted):
            with self.assertRaises(OSError):
                restoration.restore(self.root, first, ['Notes.txt'])
        files, management = inventory(self.root), self.management()
        for args in [('status',), ('compare','--only','Notes.txt')]:
            output = self.cli(*args, ok=False)
            self.assertIn('The working operation is still pending', output)
            self.assertNotIn('No included changes.', output)
            self.assertNotIn('No differences in the selected contents.', output)
        self.assertEqual(inventory(self.root), files)
        self.assertEqual(self.management(), management)
        self.cli('restore','--continue')
        self.assertIn('No included changes.', self.cli('status'))

    def test_conflict_inspection_commands_use_fixed_inputs_and_shell_safe_paths(self):
        path = "- Invitation ' $(touch SHOULD_NOT_EXIST).txt"
        (self.root/path).write_text('Original\n')
        core.record(self.root,'First')
        branches.create(self.root,'Alternative')
        (self.root/path).write_text('Source invitation\n')
        source = core.record(self.root,'Source')[0]
        branches.switch(self.root,'main')
        (self.root/path).write_text('Receiving invitation\n')
        receiving = core.record(self.root,'Receiving')[0]
        output = self.cli('merge','Alternative')
        commands = [line.split(': ',1)[1] for line in output.splitlines() if line.startswith('  Inspect ')]
        self.assertEqual(len(commands),2)
        self.assertIn(receiving, commands[0]); self.assertIn(source,commands[1])
        files, management = inventory(self.root), self.management()
        env = dict(os.environ, PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ['PATH'])
        # The printed command is exercised by a shell, not just parsed back into argv.
        for command, text in zip(commands, ('Receiving invitation','Source invitation')):
            result = subprocess.run(['/bin/sh','-c',command], cwd=self.root, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn(text,result.stdout)
        self.assertFalse((self.root/'SHOULD_NOT_EXIST').exists())
        self.assertEqual(inventory(self.root),files)
        self.assertEqual(self.management(),management)
        self.assertIn('Unresolved', self.cli('merge','--complete',ok=False))
