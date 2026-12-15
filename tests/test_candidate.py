"""Candidate-specific evidence: wheel parity, independence and failed publication."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import candidate

ROOT = Path(__file__).resolve().parents[1]


class CandidateTests(unittest.TestCase):
    def test_wheel_reproducibility_independent_install_and_removal(self):
        with tempfile.TemporaryDirectory(prefix='pvm-candidate-test-') as temp:
            base = Path(temp).resolve()
            source = base / 'source with spaces'
            for name in candidate.inputs():
                target = source / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            env = {k: v for k, v in os.environ.items() if not k.startswith(('UV_', 'PVM_', 'GIT_'))
                   and k not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')}
            env.update(UV_TOOL_DIR=str(base / 'tools'), UV_TOOL_BIN_DIR=str(base / 'bin'),
                       UV_CACHE_DIR=str(base / 'cache'), UV_PYTHON=sys._base_executable,
                       UV_PYTHON_DOWNLOADS='never', UV_NO_CONFIG='1', UV_OFFLINE='1')

            def run(*args):
                result = subprocess.run([str(a) for a in args], cwd=base, env=env,
                                        capture_output=True, text=True, timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            bundles = [base / 'candidate one', base / 'candidate two']
            for bundle in bundles:
                run(sys.executable, source / 'scripts/candidate.py', '--to', bundle)
                for line in (bundle / 'SHA256SUMS').read_text().splitlines():
                    value, name = line.split('  ')
                    self.assertEqual(hashlib.sha256((bundle / name).read_bytes()).hexdigest(), value)
            first, second = [json.loads((b / 'manifest.json').read_text()) for b in bundles]
            self.assertEqual(first['wheel'], second['wheel'])
            wheel = bundles[0] / first['wheel']['file']
            run('uv', 'tool', 'install', '--reinstall', '--no-cache', '--link-mode', 'copy', wheel)
            # Source, other bundle and installing artifact all disappear. This
            # proves execution does not depend on any of them, or editable imports.
            shutil.rmtree(source)
            for bundle in bundles:
                shutil.rmtree(bundle)
            pvm = base / 'bin/pvm'
            info = json.loads(run(pvm, '--diagnostics'))
            for key in ('application_version', 'implementation', 'identity_scheme', 'storage_format'):
                self.assertEqual(info[key], first[key])
            self.assertEqual(info['context'], 'installed')
            self.assertIsNone(info['checkout'])
            project = base / 'kept project'
            project.mkdir()
            document = project / 'draft.txt'
            document.write_text('User work stays independent.\n')
            result = subprocess.run([str(pvm), 'init'], cwd=project, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            before = {str(p.relative_to(project)): p.read_bytes() for p in project.rglob('*') if p.is_file()}
            run('uv', 'tool', 'uninstall', 'pvm')
            self.assertFalse(os.path.lexists(pvm))
            self.assertEqual(before, {str(p.relative_to(project)): p.read_bytes()
                                      for p in project.rglob('*') if p.is_file()})

    def test_refuse_overwrite_failed_build_and_changing_inputs(self):
        with tempfile.TemporaryDirectory(prefix='pvm-candidate-refusal-') as temp:
            destination = Path(temp) / 'candidate'
            destination.mkdir()
            sentinel = destination / 'keep'
            sentinel.write_text('existing bundle')
            with self.assertRaisesRegex(ValueError, 'already exists'):
                candidate.build(destination)
            self.assertEqual(sentinel.read_text(), 'existing bundle')
            destination = Path(temp) / 'new candidate'
            with patch.object(candidate.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'uv')):
                with self.assertRaises(subprocess.CalledProcessError):
                    candidate.build(destination)
            self.assertFalse(destination.exists())
            self.assertFalse(list(Path(temp).glob('.pvm-candidate-*')))
            observed = candidate.inputs()
            with patch.object(candidate, 'inputs', side_effect=[observed, {}]):
                with self.assertRaisesRegex(ValueError, 'Source changed'):
                    candidate.build(destination)
            self.assertFalse(destination.exists())
            self.assertFalse(list(Path(temp).glob('.pvm-candidate-*')))
