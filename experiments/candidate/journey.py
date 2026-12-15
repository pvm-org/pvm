"""Optional macOS candidate journey. Uses TextEdit only for its own disposable documents."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASELINE = 'e1c84be95993c8abe5b888efa44f9f8e4a2f09b5'
OLDER = 'e2723811d1183f716c29fe38540c4b265bbbab0f'


def inventory(root, management=False):
    result = {}
    for folder, dirs, files in os.walk(root):
        if not management and Path(folder) == root and '.git' in dirs:
            dirs.remove('.git')
        for name in dirs + files:
            path = Path(folder) / name
            result[str(path.relative_to(root))] = ({'kind': 'folder'} if path.is_dir() else
                {'kind': 'file', 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                 'bytes': path.stat().st_size, 'executable': bool(path.stat().st_mode & 0o111)})
    return result


def run(bundle, report_path):
    manifest = json.loads((bundle / 'manifest.json').read_text())
    report = {'run_utc': datetime.now(timezone.utc).isoformat(), 'candidate': manifest,
              'baseline': BASELINE, 'older': OLDER, 'commands': [], 'checks': [], 'passed': False}
    native = json.loads((ROOT / 'experiments/applications/textedit-2026-12-13.json').read_text())['native_script']
    report['native_script'] = native
    report['driver_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    existing = Path.home() / '.local/bin/pvm'
    report['existing_before'] = json.loads(subprocess.check_output([existing, '--diagnostics'], text=True))
    try:
        with tempfile.TemporaryDirectory(prefix='pvm-candidate-journey-') as temporary:
            base = Path(temporary).resolve()
            report['fixture'] = str(base)
            env = {k: v for k, v in os.environ.items() if not k.startswith(('UV_', 'PVM_', 'GIT_'))
                   and k not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')}
            env.update(UV_TOOL_DIR=str(base / 'evaluation/tools'), UV_TOOL_BIN_DIR=str(base / 'evaluation/bin'),
                       UV_CACHE_DIR=str(base / 'cache'), UV_PYTHON=sys._base_executable,
                       UV_PYTHON_DOWNLOADS='never', UV_NO_CONFIG='1', UV_OFFLINE='1')

            def command(label, *args, cwd=base, success=True):
                result = subprocess.run([str(a) for a in args], cwd=cwd, env=env,
                                        capture_output=True, text=True, timeout=120)
                report['commands'].append({'label': label, 'argv': [str(a) for a in args], 'cwd': str(cwd),
                                          'exit': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr})
                assert (result.returncode == 0) == success, (label, result.stdout, result.stderr)
                return result.stdout

            def check(label, condition):
                assert condition, label
                report['checks'].append(label)

            def historical(revision, label):
                source = base / (label + ' source')
                names = ['pyproject.toml'] + command(label + ' files', 'git', 'ls-tree', '-r', '--name-only',
                                                       revision, '--', 'pvm', cwd=ROOT).splitlines()
                for name in names:
                    path = source / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(subprocess.check_output(['git', 'show', revision + ':' + name], cwd=ROOT))
                out = base / (label + ' wheel')
                command(label + ' build', 'uv', 'build', '--wheel', '--no-sources', '--out-dir', out, source)
                shutil.rmtree(source)
                return next(out.glob('*.whl'))

            def install(wheel, label):
                command(label, 'uv', 'tool', 'install', '--reinstall', '--no-cache', '--link-mode', 'copy', wheel)

            pvm = base / 'evaluation/bin/pvm'
            project = base / 'Community exhibition'
            project.mkdir()
            saved = base / 'existing saved project'
            saved.mkdir()
            previous = historical(BASELINE, 'preceding')
            older = historical(OLDER, 'older')
            install(previous, 'install preceding application')
            command('init preceding project', pvm, 'init', cwd=saved)
            (saved / 'notes.txt').write_text('Existing saved work\n')
            command('record preceding project', pvm, 'record', '--description', 'Existing saved work', cwd=saved)
            saved_inventory = inventory(saved)
            prior = json.loads(command('preceding identity', pvm, '--diagnostics'))
            command('verify bundle checksums', 'shasum', '-a', '256', '-c', 'SHA256SUMS', cwd=bundle)
            install(bundle / manifest['wheel']['file'], 'replace with candidate')
            candidate = json.loads(command('candidate identity', pvm, '--diagnostics'))
            check('version replacement is separate from implementation identity',
                  prior['application_version'] != candidate['application_version'] and
                  prior['implementation'] == candidate['implementation'])
            check('installed identity matches artifact manifest', all(candidate[k] == manifest[k] for k in
                  ('application_version', 'implementation', 'identity_scheme', 'storage_format')))
            check('independent non-editable installed package', candidate['context'] == 'installed' and
                  candidate['checkout'] is None and str(base / 'evaluation/tools') in candidate['package'])
            command('retrieve preceding project with candidate', pvm, 'copy', '--from', 'main', '--to', base / 'preceding copy', cwd=saved)
            check('preceding recorded contents exactly retrievable', inventory(base / 'preceding copy') == saved_inventory)
            script = base / 'native.js'
            script.write_text(native)

            def app(action, path='', revision=0):
                return json.loads(command('TextEdit ' + action, 'osascript', '-l', 'JavaScript', script, action, path, revision))

            report['native_before'] = app('context')
            command('initialize ordinary folder', pvm, 'init', cwd=project)
            command('initial status', pvm, 'status', cwd=project)
            document = project / 'Invitation.rtf'
            first_native = app('create', document, 1)
            (project / 'Resources/empty').mkdir(parents=True)
            (project / 'Resources/notes.txt').write_text('Bring sketchbooks and pencils.\n')
            first = inventory(project)
            first_out = command('record first saved invitation', pvm, 'record', '--description', 'First invitation', cwd=project)
            first_id = re.search(r'\b[0-9a-f]{40}\b', first_out).group()
            command('name fixed first invitation', pvm, 'name', 'First invitation', '--from', 'main', cwd=project)
            second_native = app('revise', document, 2)
            second = inventory(project)
            command('compare saved revision', pvm, 'compare', cwd=project)
            command('record revised invitation', pvm, 'record', '--description', 'Revised invitation', cwd=project)
            command('inspect history', pvm, 'history', cwd=project)
            command('inspect fixed first invitation', pvm, 'show', '--from', 'First invitation', cwd=project)
            for label, selector, expected, native_expected in (
                ('First invitation copy', 'First invitation', first, first_native),
                ('Revised invitation copy', 'main', second, second_native)):
                target = base / label
                command(label, pvm, 'copy', '--from', selector, '--to', target, cwd=project)
                check(label + ' exact inventory', inventory(target) == expected)
                reopened = app('inspect', target / 'Invitation.rtf')
                check(label + ' native wording and formatting', all(reopened[k] == native_expected[k] for k in ('text', 'font', 'size')))
            later_native = app('revise', document, 3)
            displaced = inventory(project)
            untouched = inventory(project, management=True)
            command('preview protected restoration', pvm, 'restore', '--from', 'First invitation', '--only', 'Invitation.rtf', '--preview', cwd=project)
            check('preview leaves project and management bytes unchanged', inventory(project, management=True) == untouched)
            head = command('branch before restore', 'git', 'rev-parse', 'HEAD', cwd=project)
            restore_output = command('protected restoration', pvm, 'restore', '--from', 'First invitation', '--only', 'Invitation.rtf', cwd=project)
            check('restoration exact supported contents', inventory(project) == first)
            check('restoration keeps branch position', command('branch after restore', 'git', 'rev-parse', 'HEAD', cwd=project) == head)
            reopened = app('inspect', document)
            check('restored document native wording and formatting', all(reopened[k] == first_native[k] for k in ('text', 'font', 'size')))
            command('status after restoration', pvm, 'status', cwd=project)
            command('find displaced saved work', pvm, 'history', '--all', cwd=project)
            recovery = re.search(r'Recovery version: ([0-9a-f]{40})', restore_output).group(1)
            check('one original recovery', len(recovery) == 40)
            command('inspect recovery', pvm, 'show', '--id', recovery, cwd=project)
            command('understand preservation', pvm, 'retention', '--id', recovery, cwd=project)
            recovered = base / 'Saved working invitation'
            command('retrieve displaced work', pvm, 'copy', '--id', recovery, '--to', recovered, cwd=project)
            check('displaced working version exact inventory', inventory(recovered) == displaced)
            reopened = app('inspect', recovered / 'Invitation.rtf')
            check('displaced document native wording and formatting', all(reopened[k] == later_native[k] for k in ('text', 'font', 'size')))
            report['inventories'] = {'first': first, 'second': second, 'displaced': displaced}
            report['versions'] = {'first': first_id, 'recovery': recovery}
            command('general help', pvm, '--help')
            command('restoration help', pvm, 'restore', '--help')
            frozen = inventory(project, management=True)
            install(older, 'deliberately replace isolated tool with older reader')
            command('older status refuses promoted format', pvm, 'status', cwd=project, success=False)
            command('older record refuses promoted format', pvm, 'record', cwd=project, success=False)
            check('older application neither downgrades nor changes project', inventory(project, management=True) == frozen)
            install(bundle / manifest['wheel']['file'], 'restore candidate application')
            command('retrieve first after application replacement', pvm, 'copy', '--id', first_id, '--to', base / 'After replacement', cwd=project)
            check('original fixed version survives replacements', inventory(base / 'After replacement') == first)
            before_remove = inventory(project, management=True)
            command('uninstall evaluation tool', 'uv', 'tool', 'uninstall', 'pvm')
            check('uninstall removes only evaluation launcher', not os.path.lexists(pvm))
            check('uninstall preserves project and recovered contents', inventory(project, management=True) == before_remove and inventory(recovered) == displaced)
            report['native_after'] = app('context')
            check('native document count restored', report['native_after'] == report['native_before'])
            report['passed'] = True
    finally:
        report['existing_after'] = json.loads(subprocess.check_output([existing, '--diagnostics'], text=True))
        report['existing_unchanged'] = report['existing_before'] == report['existing_after']
        report_path.write_text(json.dumps(report, indent=2) + '\n')
    assert report['existing_unchanged']
    print(f'{len(report["commands"])} interactions, {len(report["checks"])} checks; report: {report_path}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    run(args.bundle.resolve(), args.report.resolve())
