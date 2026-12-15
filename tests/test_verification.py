"""Verification tooling contracts; tiny fixtures do not repeat the product demonstration."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


verify = module('pvm_verification', 'scripts/verify.py')
example = module('pvm_example', 'examples/first_loop.py')


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pvm-verification-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def command(self, *args):
        return subprocess.run(args, cwd=self.root, text=True, capture_output=True)

    def git(self, *args):
        result = self.command('git', *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def repository(self):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Verification fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        for path in ('README.md', 'docs/guide.md', 'pvm/code.py', 'scripts/verify.py', 'Makefile'):
            target = self.root / path
            target.parent.mkdir(exist_ok=True)
            target.write_text('baseline\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'Fixture baseline')
        return self.git('rev-parse', 'HEAD')

    def test_focused_runner_refuses_empty_selection_and_propagates_failures(self):
        (self.root / 'scripts').mkdir()
        shutil.copy2(ROOT / 'scripts/verify.py', self.root / 'scripts/verify.py')
        tests = self.root / 'tests'
        tests.mkdir()
        test = tests / 'test_small.py'
        test.write_text('import unittest\nclass Tiny(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n')
        for match in ('test_ok', '*Tiny.test_ok'):
            result = self.command(sys.executable, 'scripts/verify.py', 'tests', '--match', match)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Ran 1 test', result.stderr)
        result = self.command(sys.executable, 'scripts/verify.py', 'tests', '--match', 'typo_no_match')
        self.assertEqual(result.returncode, 2)
        self.assertIn('No tests matched', result.stderr)
        self.assertNotIn('\nOK', result.stderr)
        test.write_text(test.read_text().replace('assertTrue(True)', 'assertTrue(False)'))
        self.assertNotEqual(self.command(sys.executable, 'scripts/verify.py', 'tests').returncode, 0)
        test.write_text('raise RuntimeError("Discovery must fail")\n')
        self.assertNotEqual(self.command(sys.executable, 'scripts/verify.py', 'tests').returncode, 0)
        test.unlink()
        self.assertEqual(self.command(sys.executable, 'scripts/verify.py', 'tests').returncode, 2)

    def test_docs_boundary_includes_commits_index_work_and_ignored_untracked_inputs(self):
        baseline = self.repository()
        with mock.patch.object(verify, 'ROOT', self.root), redirect_stdout(io.StringIO()):
            for base in ('', 'missing-commit'):
                with self.assertRaises(ValueError): verify.docs(base)
            (self.root / 'docs/guide.md').write_text('revised\n')
            self.git('add', 'docs/guide.md')
            self.git('commit', '-qm', 'Docs only')
            (self.root / 'docs/new.md').write_text('untracked documentation\n')
            self.assertEqual(verify.docs(baseline), 0)
            runtime = self.root / 'pvm/code.py'
            runtime.write_text('changed\n')
            with self.assertRaisesRegex(ValueError, 'Non-documentation'): verify.docs(baseline)
            self.git('add', 'pvm/code.py')
            runtime.write_text('baseline\n')  # A clean-looking working file must not hide staged code.
            with self.assertRaisesRegex(ValueError, 'Non-documentation'): verify.docs(baseline)
            self.git('reset', '-q', 'HEAD', '--', 'pvm/code.py')
            self.git('config', 'core.fileMode', 'false')
            runtime.chmod(0o755)
            with self.assertRaisesRegex(ValueError, 'Non-documentation'): verify.docs(baseline)
            runtime.chmod(0o644)
            for flag in ('assume-unchanged', 'skip-worktree'):
                self.git('update-index', '--' + flag, 'pvm/code.py')
                runtime.write_text('hidden tracked change\n')
                with self.assertRaisesRegex(ValueError, 'hide tracked changes'): verify.docs(baseline)
                self.git('update-index', '--no-' + flag, 'pvm/code.py')
                runtime.write_text('baseline\n')
            (self.root / '.git/info/exclude').write_text('pvm/hidden.bin\n')
            hidden = self.root / 'pvm/hidden.bin'
            hidden.write_bytes(b'ignored runtime resource\0')
            with self.assertRaisesRegex(ValueError, 'hidden.bin'): verify.docs(baseline)
            hidden.unlink()
            (self.root / '.DS_Store').write_bytes(b'finder metadata')
            (self.root / '.venv').mkdir()
            (self.root / '.venv/generated').write_text('environment')
            self.assertEqual(verify.docs(baseline), 0)
            runtime.write_text('committed runtime change\n')
            self.git('add', 'pvm/code.py')
            self.git('commit', '-qm', 'Runtime changed')
            with self.assertRaisesRegex(ValueError, 'Non-documentation'): verify.docs(baseline)

    def test_docs_refuses_modes_symlinks_whitespace_and_unknown_files(self):
        baseline = self.repository()
        with mock.patch.object(verify, 'ROOT', self.root), redirect_stdout(io.StringIO()):
            doc = self.root / 'docs/guide.md'
            doc.chmod(0o755)
            with self.assertRaisesRegex(ValueError, 'executable'): verify.docs(baseline)
            self.git('add', 'docs/guide.md')
            doc.chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'staged'): verify.docs(baseline)
            self.git('reset', '-q', 'HEAD', '--', 'docs/guide.md')
            doc.unlink()
            doc.symlink_to(self.root / 'README.md')
            with self.assertRaisesRegex(ValueError, 'Non-regular'): verify.docs(baseline)
            doc.unlink()
            doc.write_text('trailing whitespace \n')
            with self.assertRaisesRegex(ValueError, 'Trailing whitespace'): verify.docs(baseline)
            doc.unlink()  # Deliberate document removal is in scope.
            self.assertEqual(verify.docs(baseline), 0)
            self.git('mv', 'pvm/code.py', 'docs/moved.md')
            with self.assertRaisesRegex(ValueError, 'pvm/code.py'): verify.docs(baseline)
            self.git('mv', 'docs/moved.md', 'pvm/code.py')
            (self.root / 'unknown.cfg').write_text('not assumed harmless')
            with self.assertRaisesRegex(ValueError, 'unknown.cfg'): verify.docs(baseline)

    def test_demo_lifecycle_placement_output_cleanup_and_failures(self):
        # The complete exercise runs once in DeveloperTests. Here only its lifecycle is replaced.
        for keep in (False, True):
            for human in (False, True):
                for failure in (None, RuntimeError, KeyboardInterrupt):
                    with self.subTest(keep=keep, human=human, failure=failure):
                        seen = []
                        def exercise(base, report, readable):
                            seen.append(base)
                            (base / 'Book').mkdir()
                            (base / 'Book/notes.txt').write_bytes(b'fixture')
                            if failure:
                                raise failure('controlled exercise failure')
                            report['observations'] = {'lifecycle_fixture': True}
                        out, err = io.StringIO(), io.StringIO()
                        with mock.patch.dict(os.environ, TMPDIR=str(self.root)), \
                             mock.patch.object(tempfile, 'tempdir', None), \
                             mock.patch.object(example, 'exercise', exercise), \
                             redirect_stdout(out), redirect_stderr(err):
                            if failure:
                                with self.assertRaises(failure): example.run(keep=keep, human=human)
                            else:
                                example.run(keep=keep, human=human)
                        self.assertEqual(len(seen), 1)
                        base = seen[0]
                        self.assertEqual(base.parent, self.root)
                        self.assertEqual(base.exists(), keep)
                        if keep:
                            self.assertIn(str(base), err.getvalue())
                            self.assertEqual((base / 'Book/notes.txt').read_bytes(), b'fixture')
                        if failure:
                            self.assertNotIn('Verified:', out.getvalue())
                            self.assertNotIn('disposable_projects_removed', out.getvalue())
                        elif human:
                            self.assertIn('Verified:', out.getvalue())
                            self.assertIn('Continue exploring' if keep else 'Disposable example removed', out.getvalue())
                        else:
                            report = json.loads(out.getvalue())
                            self.assertEqual(report['disposable_projects_removed'], not keep)
                            if keep: self.assertEqual(Path(report['example_directory']), base)
                            else: self.assertNotIn('example_directory', report)
                        if keep: shutil.rmtree(base)
