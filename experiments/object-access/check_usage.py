"""CLI preservation/compatibility and repeated read timings on an ordinary booklet.

Arguments: output.json preceding-checkout. Uses the two explicit environments;
never an independently installed command. All projects/copies are disposable.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
CURRENT = ROOT / '.venv/bin/pvm'
OLD = Path(sys.argv[2]).resolve() / '.venv/bin/pvm'
report = {'commands': [], 'timings': [], 'formats_compared': []}


def inventory(root, management=False):
    result = {}
    for path in root.rglob('*'):
        if not management and '.git' in path.relative_to(root).parts:
            continue
        result[path.relative_to(root).as_posix()] = ('folder',) if path.is_dir() else ('file', hashlib.sha256(path.read_bytes()).hexdigest(), bool(path.stat().st_mode & 0o111))
    return result


def run(root, *args, executable=CURRENT, ok=True):
    start = time.monotonic()
    result = subprocess.run([str(executable), *args], cwd=root, capture_output=True, text=True)
    elapsed = time.monotonic()-start
    assert (result.returncode == 0) == ok, result.stdout + result.stderr
    report['commands'].append({'implementation': 'preceding' if executable == OLD else 'current',
                               'args': args, 'exit': result.returncode, 'seconds': round(elapsed,6),
                               'stdout': result.stdout, 'stderr': result.stderr})
    return result.stdout, elapsed


def agree(root, version):
    before = inventory(root, management=True)
    for args in (('retention',), ('history', '--all'), ('show', '--id', version),
                 ('branch', 'Another direction', '--stay', '--id', version, '--preview')):
        old, _ = run(root, *args, executable=OLD)
        new, _ = run(root, *args)
        assert old == new, args
    assert inventory(root, management=True) == before
    report['formats_compared'].append(json.loads((root/'.git/pvm/project.json').read_text())['format'])


with tempfile.TemporaryDirectory(prefix='pvm-object-usage-') as folder:
    base = Path(folder).resolve()
    original = base/'Original booklet'; original.mkdir()
    (original/'Opening.txt').write_bytes(b'First opening.\r\n')
    (original/'Research.txt').write_bytes(b'Research\n')
    (original/'Cover.bin').write_bytes(bytes(range(256))*4)
    (original/'Empty').mkdir()
    (original/'Exports').mkdir(); (original/'Exports/Preview.bin').write_bytes(b'excluded preview\0')
    original_files = inventory(original)
    project = base/'Working booklet'; shutil.copytree(original, project)
    run(project, 'init')
    run(project, 'record', '--description', 'First draft', executable=OLD)
    first = run(project, 'history')[0].splitlines()[2].split()[0]
    agree(project, first)  # format 1, captures written by actual preceding client
    run(project, 'branch', 'Long opening', '--stay')
    agree(project, first)  # format 2
    run(project, 'name', 'First draft', '--id', first)
    agree(project, first)  # format 3
    run(project, 'exclude', 'Exports')
    (project/'Opening.txt').write_bytes(b'Finished opening.\n')
    (project/'Research.txt').write_bytes(b'Unfinished research.\n')
    run(project, 'compare', '--only', 'Opening.txt')
    run(project, 'record', '--only', 'Opening.txt', '--description', 'Opening ready')
    run(project, 'record', '--description', 'Research and scope ready')
    agree(project, first)  # format 4; fixed historical scope survives current policy
    before_restore = inventory(project)
    run(project, 'restore', '--from', 'First draft', '--only', 'Opening.txt')
    run(project, 'record', '--description', 'Return to earlier wording')
    (project/'Opening.txt').write_bytes(b'Unfinished alternative wording.\n')
    protected_work = inventory(project)
    run(project, 'restore', '--from', 'First draft', '--only', 'Opening.txt')
    recovery = json.loads((project/'.git/pvm/restore.json').read_text())['protection']
    run(project, 'name', 'Unfinished wording', '--id', recovery)
    output, _ = run(project, 'retention', '--id', recovery)
    reason = next(line.split()[1] for line in output.splitlines() if line.startswith('  Reason: recovery:'))
    run(project, 'release', '--reason', reason, '--preview')
    run(project, 'release', '--reason', reason)
    agree(project, first)  # format 5; ended commitment and surviving name are separate
    run(project, 'copy', '--from', 'Unfinished wording', '--to', '../Recovery copy', executable=OLD)
    expected = {k:v for k,v in protected_work.items() if k != 'Exports' and not k.startswith('Exports/')}
    assert inventory(base/'Recovery copy') == expected
    run(project, 'copy', '--from', 'First draft', '--to', '../First copy')
    assert inventory(base/'First copy') == original_files
    assert (project/'Exports/Preview.bin').read_bytes() == b'excluded preview\0'
    # A larger ordinary history, mostly shared bytes; exact output agreement and
    # three serial real-CLI timings per implementation on the SAME project.
    for number in range(8):
        (project/'Opening.txt').write_text(f'Opening revision {number}\n')
        run(project, 'record', '--description', f'Revision {number}')
    stable = inventory(project, management=True)
    for args in (('retention',), ('branch','Another direction','--stay','--preview')):
        observations = {'preceding': [], 'current': []}
        for _ in range(3):
            old, elapsed = run(project, *args, executable=OLD); observations['preceding'].append(elapsed)
            new, elapsed = run(project, *args); observations['current'].append(elapsed)
            assert old == new
        report['timings'].append({'args': args, 'seconds': observations,
                                  'median': {k:statistics.median(v) for k,v in observations.items()}})
    assert inventory(project, management=True) == stable
    assert inventory(original) == original_files
    report.update(original_unchanged=True, read_inventory_unchanged=True, exact_copies=True)
report['fixtures_removed'] = True
report['runner_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'commands':len(report['commands']),'formats':report['formats_compared'],'verified':True}))
