"""Create interrupted fixtures using whichever independent PVM environment runs this file."""
import hashlib
import json
from pathlib import Path
import sys
from unittest import mock

from pvm import branches, core, coverage, merging, names, release, restoration, retention


def inventory(root, management=False):
    result = {}
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if not management and '.git' in relative.parts:
            continue
        result[str(relative)] = ('folder' if path.is_dir() else
                                [hashlib.sha256(path.read_bytes()).hexdigest(), bool(path.stat().st_mode & 0o111)])
    return result


def pause(module, name, action):
    with mock.patch.object(module, name, side_effect=OSError('controlled old-writer interruption')):
        try:
            action()
        except OSError:
            return
        raise AssertionError('Did not reach the intended interruption boundary')


def create(root, case):
    root.mkdir()
    core.init(root)
    (root / 'Intro.txt').write_bytes(b'First introduction.\r\n')
    (root / 'Notes.txt').write_bytes(b'Research notes.\n')
    (root / 'Cover.bin').write_bytes(bytes(range(256))*16)
    (root / 'Empty').mkdir()
    first = core.record(root, 'First booklet')[0]
    report = {'case': case, 'producer': str(Path(core.__file__).resolve()), 'first': first,
              'original': inventory(root)}
    if case in ('record-covered', 'merge-preparing-covered'):
        (root / 'Preview.bin').write_bytes(b'excluded preview\0')
        coverage.mutate(root, 'Preview.bin', 'exclude')
    if case.startswith('record'):
        (root / 'Intro.txt').write_bytes(b'Completed introduction.\n')
        (root / 'New.txt').write_bytes(b'New completed notes.\n')
        expected = inventory(root)
        expected.pop('Preview.bin', None)
        pause(core, 'finish_record', lambda: core.record(root, 'Fixed old capture'))
        receipt = core.read_json(root / '.git/pvm/record.json')
        report.update(expected=expected, receipt=receipt, retrieve=receipt['new'], resume=['record'])
        (root / 'Intro.txt').write_bytes(b'Later unrecorded edit.\n')
        report['working_after'] = inventory(root)
    elif case == 'restore':
        (root / 'Intro.txt').write_bytes(b'Unfinished introduction.\n')
        (root / 'Notes.txt').write_bytes(b'Unrelated unfinished notes.\n')
        report['protected'] = inventory(root)
        pause(restoration, 'finish', lambda: restoration.restore(root, first, ['Intro.txt']))
        receipt = restoration.read_operation(root)
        report.update(receipt=receipt, recovery=receipt['recoveries'][0], resume=['restore', '--continue'])
        (root / 'Intro.txt').write_bytes(b'Later edit after interruption.\n')
        report['later_protected'] = inventory(root)
        report['working_after'] = dict(inventory(root), **{'Intro.txt': report['original']['Intro.txt']})
    elif case == 'switch-applied':
        branches.create(root, 'Alternative')
        (root / 'Intro.txt').write_bytes(b'Alternative introduction.\n')
        target = core.record(root, 'Alternative')[0]
        branches.switch(root, 'main')
        (root / 'Intro.txt').write_bytes(b'Unfinished main.\n')
        report['protected'] = inventory(root)
        pause(branches, 'handoff', lambda: branches.switch(root, 'Alternative', leave_work=True))
        receipt = restoration.read_operation(root)
        assert receipt['state'] == 'applied'
        (root / 'Later.txt').write_bytes(b'Later edit must not be replayed.\n')
        report.update(receipt=receipt, resume=['switch', '--continue'], recovery=receipt['recoveries'][0],
                      target=target, working_after=inventory(root))
    elif case.startswith('merge'):
        branches.create(root, 'Alternative')
        (root / 'Alternative.txt').write_bytes(b'Alternative research.\n')
        source_entry = inventory(root)['Alternative.txt']
        source = core.record(root, 'Alternative')[0]
        branches.switch(root, 'main')
        (root / 'Intro.txt').write_bytes(b'Main introduction.\n')
        receiving = core.record(root, 'Main')[0]
        expected = dict(inventory(root), **{'Alternative.txt': source_entry})
        expected.pop('Preview.bin', None)
        if case == 'merge-preparing-covered':
            pause(merging, 'run_work', lambda: merging.prepare(root, 'Alternative'))
            resume = ['merge', '--continue']
        else:
            merging.prepare(root, 'Alternative')
            pause(core, 'finish_record', lambda: merging.complete(root, 'Reviewed old completion'))
            resume = ['merge', '--complete']
            (root / 'Intro.txt').write_bytes(b'Later unrecorded merge edit.\n')
        report.update(receipt=merging.read(root), resume=resume, expected=expected,
                      parents=[receiving, source], working_after=inventory(root) if case == 'merge-completing' else None)
    elif case == 'rename-active':
        original_transaction = branches.transaction
        def interrupted(*args):
            original_transaction(*args)
            raise OSError('lost acknowledgement after rename publication')
        with mock.patch.object(branches, 'transaction', side_effect=interrupted):
            try: branches.mutate(root, 'rename', 'main', to='Booklet')
            except OSError: pass
            else: raise AssertionError('Rename did not pause')
        receipt = branches.rename_pending(root)
        (root / 'Later.txt').write_bytes(b'Keep later rename work.\n')
        report.update(receipt=receipt, resume=['branch', '--rename', 'main', '--to', 'Booklet'], working_after=inventory(root))
    elif case == 'release-ending':
        names.mutate(root, 'assign', 'Original', identity=first)
        branches.create(root, 'Alternative')
        (root / 'Intro.txt').write_bytes(b'Unique removed development.\n')
        unique = core.record(root, 'Unique')[0]
        branches.switch(root, 'main')
        branches.mutate(root, 'remove', 'Alternative')
        reason = next(r['id'] for r in retention.Inventory(root).reasons if r['kind']=='removed')
        pause(release, 'finish', lambda: release.perform(root, reason))
        receipt = release.catalog(root)[reason][2]
        assert receipt['state']=='ending'
        report.update(receipt=receipt, resume=['release', '--reason', reason], reason=reason, unique=unique,
                      expected=report['original'], retrieve=first, working_after=inventory(root))
    else:
        raise ValueError(case)
    return report


if __name__ == '__main__':
    print(json.dumps(create(Path(sys.argv[1]), sys.argv[2]), indent=2))
