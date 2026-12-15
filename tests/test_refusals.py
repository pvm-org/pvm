"""Actionable guidance must follow validated intent without authorizing unsafe retry."""
import contextlib
import hashlib
import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, cli, core, merging, restoration
from test_loop import inventory

ROOT = Path(__file__).resolve().parents[1]


class RefusalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='pvm-refusal-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / 'Booklet'
        self.root.mkdir(); core.init(self.root)
        (self.root / 'Intro.txt').write_bytes(b'Original\r\n')
        self.first = core.record(self.root, 'Original')[0]

    def cli(self, *args, ok=False):
        result = subprocess.run([sys.executable, str(ROOT / 'bin/pvm'), *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def evidence(self):
        return {str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob('*') if p.is_file()}

    def follow(self, output):
        command = next(line.split(': ', 1)[1] for line in output.splitlines() if line.startswith('Continue fixed operation: '))
        env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ['PATH'])
        result = subprocess.run(['/bin/sh', '-c', command], cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def pause(self, module, name, action):
        with mock.patch.object(module, name, side_effect=OSError('Controlled interruption')):
            with self.assertRaises(OSError):
                action()

    def test_input_source_and_partial_copy_failures_have_relevant_guidance(self):
        before = self.evidence()
        output = self.cli('show', '--id', self.first, '--only', 'Missing.txt')
        self.assertIn('List this version\'s recorded paths: pvm show --id ' + self.first, output)
        self.assertNotIn('pvm retention', output)
        (self.base / 'Existing').mkdir()
        self.assertNotIn('retention', self.cli('copy', '--id', self.first, '--to', '../Existing'))
        output = self.cli('branch', '--rename', 'Missing', '--to', 'New')
        self.assertNotIn('retention', output); self.assertNotIn('creation was published', output)
        self.assertEqual(self.evidence(), before)
        target = self.base / 'Partial'
        read = core.read_blob
        def fail(*args):
            if target.exists():
                raise OSError('Controlled copy failure')
            return read(*args)
        out, err = io.StringIO(), io.StringIO()
        cwd = Path.cwd(); os.chdir(self.root)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(core, 'read_blob', side_effect=fail):
                self.assertEqual(cli.main(['copy', '--id', self.first, '--to', str(target)]), 1)
        finally:
            os.chdir(cwd)
        self.assertTrue(target.is_dir()); self.assertIn('output is not verified', err.getvalue())
        self.assertIn('different new destination', err.getvalue()); self.assertEqual(self.evidence(), before)
        blob = core.snapshot(self.root, self.first)[0]['Intro.txt'][1]
        (self.root / '.git/objects' / blob[:2] / blob[2:]).unlink()
        damaged = self.evidence()
        for args in [('show', '--id', self.first), ('copy', '--id', self.first, '--to', '../Unavailable')]:
            self.assertIn('Inspect source evidence: pvm retention --id ' + self.first, self.cli(*args))
        self.assertFalse((self.base / 'Unavailable').exists()); self.assertEqual(self.evidence(), damaged)

    def test_restore_cleanup_and_foreign_lock_do_not_claim_work_will_be_replayed(self):
        (self.root / 'Intro.txt').write_bytes(b'Unfinished\n')
        self.pause(restoration, 'finish', lambda: restoration.restore(self.root, self.first))
        op = restoration.read_operation(self.root)
        evidence = self.evidence(); output = self.cli('record')
        self.assertIn('not rollback', output); self.assertIn(op['protection'], output)
        self.assertEqual(self.evidence(), evidence)
        self.pause(restoration, 'cleanup', lambda: restoration.continue_restore(self.root))
        (self.root / 'Intro.txt').write_bytes(b'Later edit\n')
        before = inventory(self.root); evidence = self.evidence()
        output = self.cli('status'); self.assertIn('retry only finishes owned cleanup', output)
        self.assertNotIn('--stop', output); self.assertEqual(self.evidence(), evidence)
        self.follow(output); self.assertEqual(inventory(self.root), before)
        # A stale completed receipt must not claim ownership of an unrelated Git lock.
        lock = self.root / '.git/index.lock'; lock.write_bytes(b'Foreign owner\n')
        evidence = self.evidence(); output = self.cli('status')
        self.assertNotIn('Continue fixed operation:', output)
        self.assertNotIn('Working operation:', output); self.assertEqual(self.evidence(), evidence)
        lock.unlink()

    def test_applied_switch_guidance_only_finishes_context_handoff(self):
        branches.create(self.root, 'Alternative')
        (self.root / 'Intro.txt').write_bytes(b'Alternative\n'); core.record(self.root, 'Alternative')
        branches.switch(self.root, 'main')
        (self.root / 'Intro.txt').write_bytes(b'Unfinished\n')
        self.pause(branches, 'handoff', lambda: branches.switch(self.root, 'Alternative', leave_work=True))
        (self.root / 'Later.txt').write_bytes(b'Later\n')
        before = inventory(self.root); evidence = self.evidence()
        for args in [('switch', '--stop'), ('record',), ('status',)]:
            output = self.cli(*args)
            self.assertIn('Continue fixed operation: pvm switch --continue', output)
            self.assertNotIn('--stop', output)
        self.assertEqual(self.evidence(), evidence)
        self.follow(output); self.assertEqual(inventory(self.root), before)

    def test_record_continuation_is_fixed_and_malformed_intent_cannot_supply_commands(self):
        (self.root / 'Intro.txt').write_bytes(b'Completed\n')
        self.pause(core, 'finish_record', lambda: core.record(self.root, 'Fixed'))
        new = core.read_json(self.root / '.git/pvm/record.json')['new']
        (self.root / 'Intro.txt').write_bytes(b'Later\n')
        evidence = self.evidence(); output = self.cli('record', '--only', 'Intro.txt')
        self.assertIn(new, output); self.assertIn('later edits will not be recaptured', output)
        self.assertEqual(self.evidence(), evidence); self.follow(output)
        self.assertEqual(core.reference(self.root, core.CURRENT), new)
        self.assertEqual((self.root / 'Intro.txt').read_bytes(), b'Later\n')
        (self.root / '.git/pvm/restore.json').write_bytes(b'{')
        evidence = self.evidence()
        for command in ('record', 'status'):
            output = self.cli(command)
            self.assertIn('no continuation is inferred', output)
            self.assertNotIn('Continue fixed operation:', output)
            self.assertNotIn('remain available', output)
        output = self.cli('compare', '--from-id', self.first, '--to-id', '0' * 40)
        self.assertNotIn('Saved operation evidence', output)
        self.assertNotIn('Continue fixed operation:', output)
        self.assertEqual(self.evidence(), evidence)

    def test_merge_completion_and_cleanup_keep_fixed_result_and_later_edits(self):
        branches.create(self.root, 'Alternative')
        (self.root / 'Extra.txt').write_bytes(b'Extra\n'); core.record(self.root, 'Extra')
        branches.switch(self.root, 'main')
        (self.root / 'Intro.txt').write_bytes(b'Main\n'); core.record(self.root, 'Main')
        merging.prepare(self.root, 'Alternative')
        self.pause(core, 'finish_record', lambda: merging.complete(self.root, 'Fixed merge'))
        fixed = merging.read(self.root)['completion']['new']
        (self.root / 'Intro.txt').write_bytes(b'Later\n')
        before = inventory(self.root); evidence = self.evidence()
        for args in [('merge', '--continue'), ('record',), ('status',)]:
            output = self.cli(*args)
            self.assertIn('Continue fixed operation: pvm merge --complete', output)
            self.assertNotIn('--cancel', output)
        self.assertEqual(self.evidence(), evidence)
        self.pause(merging, 'cleanup', lambda: merging.complete(self.root))
        self.assertEqual(core.reference(self.root, core.CURRENT), fixed)
        output = self.cli('status'); self.assertIn('retry only finishes owned cleanup', output)
        self.follow(output); self.assertEqual(inventory(self.root), before)
        self.assertEqual(core.reference(self.root, core.CURRENT), fixed)

    def test_interrupted_rename_command_is_exact_and_shell_safe(self):
        label = "- Booklet ' $(touch SHOULD_NOT_EXIST)"
        self.pause(branches, 'finish_rename', lambda: branches.mutate(self.root, 'rename', 'main', to=label))
        (self.root / 'Later.txt').write_bytes(b'Later\n')
        before = inventory(self.root); evidence = self.evidence()
        output = self.cli('record')
        self.assertIn(shlex.join(['pvm', 'branch', '--rename=main', '--to=' + label]), output)
        self.assertEqual(self.evidence(), evidence); self.follow(output)
        self.assertEqual(branches.display(branches.current(self.root)), label)
        self.assertEqual(inventory(self.root), before)
        self.assertFalse((self.root / 'SHOULD_NOT_EXIST').exists())
