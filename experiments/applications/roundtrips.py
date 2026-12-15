"""Optional native-application qualification on macOS; no installation or personal paths.

Run inside make dev: python experiments/applications/roundtrips.py OUTPUT.json
Requires Numbers automation consent and the installed Blender application.
Fresh private fixtures are removed on success, retained and reported on failure.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BLENDER = '/Applications/Blender.app/Contents/MacOS/Blender'
spec = importlib.util.spec_from_file_location('capacity_inventory', ROOT / 'experiments/capacity/measure.py')
inventory_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory_module)
inventory = inventory_module.inventory


def xattrs(path):
    names = subprocess.check_output(['xattr', str(path)], text=True).splitlines()
    return {n: subprocess.check_output(['xattr', '-px', n, str(path)], text=True).strip() for n in names}


def metadata(path):
    st = path.stat()
    return {'inode': st.st_ino, 'mode': oct(st.st_mode & 0o777), 'mtime_ns': st.st_mtime_ns,
            'xattrs': xattrs(path)}


def run(output):
    if sys.platform != 'darwin' or sys.flags.optimize:
        raise RuntimeError('Requires macOS and enabled assertions')
    pvm = ROOT / '.venv/bin/pvm'
    if not pvm.is_file() or not Path(BLENDER).is_file():
        raise RuntimeError('Prepare development with make setup; installed Numbers and Blender are required')
    base = Path(tempfile.mkdtemp(prefix='pvm-application-roundtrips-')).resolve()
    project = base / 'Exhibition'
    project.mkdir()
    report = {'baseline': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
              'host': platform.platform(), 'fixture': str(base), 'interactions': [], 'checks': [],
              'source_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((ROOT / 'pvm').glob('*.py')),
                                          *sorted(HERE.glob('*.py')), *sorted(HERE.glob('*.js')),
                                          ROOT / 'experiments/capacity/measure.py']}}

    def command(args, cwd=project):
        start = time.monotonic()
        result = subprocess.run(list(map(str, args)), cwd=cwd, text=True, capture_output=True, timeout=120)
        report['interactions'].append({'args': list(map(str, args)), 'exit': result.returncode,
                                       'seconds': round(time.monotonic() - start, 3),
                                       'stdout': result.stdout, 'stderr': result.stderr})
        assert result.returncode == 0, report['interactions'][-1]
        return result.stdout

    def cli(*args):
        return command([pvm, *args])

    def position():
        return command(['git', 'rev-parse', 'refs/pvm/current']).strip()

    def numbers(action, folder=project, revision=1):
        path = folder / 'Budget.numbers'
        return json.loads(command(['osascript', '-l', 'JavaScript', HERE / 'numbers.js', action, path, revision]))

    def blender(action, folder=project, revision=1):
        result_path = base / 'blender-result.json'
        result_path.unlink(missing_ok=True)
        command([BLENDER, '--background', '--factory-startup', '--disable-autoexec', '--threads', '1',
                 '--python-exit-code', '1', '--python', HERE / 'blender_document.py', '--', action,
                 folder / 'Visual/Scene.blend', revision, result_path])
        return json.loads(result_path.read_text())

    def covered(items):
        return {k: v for k, v in items.items() if k != 'Excluded scratch.txt'}

    def examine(folder, revision):
        before = inventory(folder)
        n, b = numbers('inspect', folder), blender('inspect', folder)
        assert n['item'] == 'Paper' and n['paper'] == 120 * revision and n['printing'] == 80
        assert n['formula'] == '=SUM(B2:B3)' and n['total'] == 120 * revision + 80
        assert n['fontSize'] == 16 + revision and n['rows'] == 5 and n['columns'] == 3
        assert b['title'] == 'Community exhibition' and b['edition'] == revision
        assert b['x'] == revision / 4 and b['vertices'] == 8 and b['material_image'] == 'Palette'
        assert b['image_path'] == '//Assets/Palette.png' and b['asset_exists'] and not b['packed']
        assert b['resolved_asset'] == str((folder / 'Visual/Assets/Palette.png').resolve())
        assert b['image_size'] == [16, 16]
        assert b['pixel'] == {1: [1, 0, 0, 1], 2: [0, 1, 0, 1], 3: [0, 0, 1, 1]}[revision]
        assert inventory(folder) == before, 'Reopening changed saved contents'
        report.setdefault('reopened', []).append({'folder': str(folder), 'revision': revision,
                                                 'numbers': n, 'blender': b, 'saved_contents_unchanged': True})

    try:
        report['identity'] = cli('--diagnostics')
        report['numbers_before'] = numbers('context')
        (project / 'Visual/Assets').mkdir(parents=True)
        (project / 'Visual/Empty output').mkdir()
        (project / 'Notes.txt').write_text('Community exhibition planning\n')
        (project / 'Excluded scratch.txt').write_text('Not managed\n')
        numbers('create'); blender('create')
        report['metadata_first_save'] = {p: metadata(project / p) for p in ('Budget.numbers', 'Visual/Scene.blend')}
        # Separate synthetic fidelity probe; not an application-generated metadata claim.
        probe = project / 'Private note.txt'
        probe.write_text('Synthetic filesystem metadata boundary\n')
        probe.chmod(0o600); os.utime(probe, (946684800, 946684800))
        command(['xattr', '-w', 'com.pvm.qualification', 'disposable', probe])
        report['metadata_probe_original'] = metadata(probe)
        executable = project / 'Executable flag.txt'
        executable.write_text('Synthetic executable status probe\n'); executable.chmod(0o700)
        cli('init'); cli('exclude', 'Excluded scratch.txt')
        first = covered(inventory(project))
        cli('record', '--description', 'Exhibition red concept and initial budget')
        v1 = position()
        numbers('revise', revision=2); blender('revise', revision=2)
        report['metadata_second_save'] = {p: metadata(project / p) for p in ('Budget.numbers', 'Visual/Scene.blend')}
        assert (project / 'Visual/Scene.blend1').is_file()
        second = covered(inventory(project))
        assert first['Budget.numbers'] != second['Budget.numbers']
        assert first['Visual/Scene.blend'] != second['Visual/Scene.blend']
        cli('compare'); cli('record', '--description', 'Green concept and revised budget')
        v2 = position()
        cli('compare', '--from-id', v1, '--to-id', v2)
        report['versions'] = {'first': v1, 'second': v2}
        report['inventories'] = {'first': first, 'second': second}
        for revision, identity, expected in ((1, v1, first), (2, v2, second)):
            destination = base / ('Copy ' + str(revision))
            cli('copy', '--id', identity, '--to', destination)
            assert inventory(destination) == expected, 'Copy differs from independent saved-state inventory'
            if revision == 1:
                report['metadata_probe_copy'] = metadata(destination / probe.name)
                assert 'com.pvm.qualification' not in xattrs(destination / probe.name)
                assert (destination / probe.name).stat().st_mode & 0o777 == 0o644
                assert (destination / executable.name).stat().st_mode & 0o777 == 0o755
            examine(destination, revision)
        report['checks'].append('Both complete recorded copies match independent paths, SHA256 bytes and executable flags before native reopening; native models and relative images verified')
        numbers('revise', revision=3); blender('revise', revision=3)
        (project / 'Notes.txt').write_text('Unrelated unfinished exhibition notes\n')
        (project / 'Excluded scratch.txt').write_text('Excluded later work\n')
        before = inventory(project)
        cli('restore', '--id', v1, '--only', 'Budget.numbers', '--only', 'Visual', '--preview')
        assert inventory(project) == before
        cli('restore', '--id', v1, '--only', 'Budget.numbers', '--only', 'Visual')
        selected = lambda p: p == 'Budget.numbers' or p == 'Visual' or p.startswith('Visual/')
        desired = {k: v for k, v in before.items() if not selected(k)}
        desired.update({k: v for k, v in first.items() if selected(k)})
        assert inventory(project) == desired, 'Selected restoration changed unrelated/excluded work'
        assert position() == v2
        receipt = json.loads((project / '.git/pvm/restore.json').read_text())
        assert receipt['state'] == 'completed'
        report['recovery'] = receipt['protection']
        destination = base / 'Displaced saved work'
        cli('copy', '--id', receipt['protection'], '--to', destination)
        assert inventory(destination) == covered(before)
        report['inventories']['recovery'] = covered(before)
        examine(destination, 3); examine(project, 1)
        report['checks'].append('Protected restoration returns complete document groups to first state, leaves branch and unrelated/excluded work unchanged, and recovery exactly retrieves/reopens third saved state')
        # Negative external-dependency control: only this independent copy is changed.
        broken = base / 'Missing asset control'
        cli('copy', '--id', v2, '--to', broken)
        (broken / 'Visual/Assets/Palette.png').unlink()
        missing = blender('inspect', broken)
        assert not missing['asset_exists'] and missing['pixel'] is None
        report['missing_asset_control'] = missing
        # Unpack an app-created ZIP as a synthetic package bootstrap. Observe native normalization.
        package = base / 'Package bootstrap'
        package.mkdir()
        package_path = package / 'Budget.numbers'
        package_path.mkdir()
        with zipfile.ZipFile(base / 'Copy 1/Budget.numbers') as archive:
            archive.extractall(package_path)
        report['package_bootstrap_entries'] = len(inventory(package))
        report['package_reopen'] = numbers('inspect', package)
        assert package_path.is_dir()
        report['package_native_save'] = numbers('revise', package, revision=2)
        report['package_after_save_is_directory'] = package_path.is_dir()
        assert package_path.is_file() and zipfile.is_zipfile(package_path)
        report['checks'].append('Native Numbers opens unpacked package bootstrap but subsequent native save normalizes it to one ZIP file; no directory-package round-trip compatibility claim')
        report['numbers_after'] = numbers('context')
        assert report['numbers_after'] == report['numbers_before'], 'Application document count changed; inspect fixture before cleanup'
        cli('history', '--all'); cli('status')
        report['passed'] = True
    except BaseException as error:
        report['passed'] = False
        report['failure'] = repr(error)
        print('Qualification stopped; own fixture retained for inspection: ' + str(base), file=sys.stderr)
        raise
    finally:
        output.write_text(json.dumps(report, indent=2) + '\n')
        if report.get('passed'):
            shutil.rmtree(base)
    print(json.dumps({'passed': True, 'interactions': len(report['interactions']), 'report': str(output)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    run(parser.parse_args().output.resolve())
