"""Bounded diagnostic for this assessment, not a benchmark gate or PVM implementation.

Run with this checkout's Python: uv run python experiments/consolidation/profile_reads.py OUTPUT.json
Only disposable projects are created. Measures existing CLI handlers in-process so
Git calls can be counted; timings exclude Python startup and terminal rendering.
"""
import contextlib
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pvm import cli, core, identity, restoration


def inventory(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mode, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob('*') if p.is_file()}


def measure(root, label, action):
    original = core.git
    calls = []
    def traced(location, *args, **kwargs):
        start = time.monotonic()
        result = original(location, *args, **kwargs)
        calls.append((args, time.monotonic() - start, len(result.stdout)))
        return result
    before = inventory(root)
    output = io.StringIO()
    core.git = traced
    start = time.monotonic()
    try:
        with contextlib.redirect_stdout(output):
            result = action()
            if isinstance(result, int):
                assert result == 0, label
    finally:
        elapsed = time.monotonic() - start
        core.git = original
    assert inventory(root) == before, label + ' changed project contents or management files'
    blobs = [call for call in calls if call[0][:2] == ('cat-file', 'blob')]
    commands = Counter(call[0][0] for call in calls)
    exact = Counter(call[0] for call in calls)
    return {'label': label, 'seconds': round(elapsed, 6), 'git_seconds': round(sum(c[1] for c in calls), 6),
            'git_calls': len(calls), 'commands': dict(commands),
            'repeated_identical_arguments': sum(n-1 for n in exact.values()),
            'blob_reads': len(blobs), 'unique_blob_reads': len({c[0][2] for c in blobs}),
            'blob_bytes_read': sum(c[2] for c in blobs), 'unchanged_inventory': True}


def main():
    output = Path(sys.argv[1]).resolve()
    report = {'implementation': identity.describe(), 'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'method': __doc__, 'samples': []}
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='pvm-consolidation-') as temporary:
        root = Path(temporary).resolve() / 'Booklet'
        root.mkdir()
        core.init(root)
        (root / 'Empty folder').mkdir()
        (root / 'Chapters').mkdir()
        for number in range(20):
            name = 'Cover.bin' if number == 19 else f'Chapter {number:02}.txt'
            data = bytes(range(256)) * 16 if number == 19 else b'' if number == 18 else (f'Chapter {number}\n' + 'Saved research.\n' * 256).encode()
            (root / 'Chapters' / name).write_bytes(data)
        os.chdir(root)
        versions = []
        try:
            for count in range(1, 13):
                (root / 'Chapters/Chapter 00.txt').write_text(f'Opening revision {count}\n')
                versions.append(core.record(root, f'Draft {count}')[0])
                if count in (1, 4, 12):
                    for args in (['status'], ['history'], ['retention'], ['branch', 'Alternative', '--id', versions[-1], '--stay', '--preview']):
                        report['samples'].append(measure(root, f'{count} versions: ' + ' '.join(args[:2]), lambda args=args: cli.main(args)))
            for args in (['show', '--id', versions[0]], ['compare', '--from-id', versions[0], '--to-id', versions[-1]]):
                report['samples'].append(measure(root, '12 versions: ' + args[0], lambda args=args: cli.main(args)))
            # Isolate the object-reader opportunity. Same verified blob sequence,
            # once using the existing helper, once using Git's batch protocol.
            entries = [core.snapshot(root, version)[0] for version in versions]
            wanted = sorted({obj for state in entries for _, obj in core.files_only(state).values()})
            def repeated():
                for state in entries:
                    restoration.verify_payloads(root, state)
            def batch():
                raw = core.git(root, 'cat-file', '--batch', data=('\n'.join(wanted)+'\n').encode()).stdout
                offset = 0
                for obj in wanted:
                    end = raw.index(b'\n', offset)
                    found, kind, size = raw[offset:end].decode().split()
                    assert (found, kind) == (obj, 'blob')
                    size = int(size)
                    data = raw[end+1:end+1+size]
                    assert len(data) == size and core.blob_id(data) == obj
                    offset = end+1+size
                    assert raw[offset:offset+1] == b'\n'
                    offset += 1
                assert offset == len(raw)
            report['batch_experiment'] = {'versions': 12, 'files_per_version': 20, 'unique_blobs': len(wanted),
                'existing': measure(root, 'Existing repeated payload verification', repeated),
                'batch': measure(root, 'One batch of unique payloads, same bytes/identity checks', batch),
                'limitation': 'Mechanism experiment only. Buffers batch output and assumes an immutable fixture; not a replacement for capture/ref/coverage validation or phase-boundary rechecks.'}
        finally:
            os.chdir(previous)
    # Fixture preparation in isolation, three fresh instances per representative
    # class. No test body is skipped in the gate; this only measures setup cost.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests'))
    from test_dev import DeveloperTests
    from test_release import ReleaseTests
    from test_selection import SelectionTests
    report['fixture_setup'] = {}
    for case in (DeveloperTests, ReleaseTests, SelectionTests):
        samples = []
        for _ in range(3):
            test = case()
            start = time.monotonic()
            try:
                test.setUp()
                samples.append(round(time.monotonic() - start, 6))
            finally:
                test.doCleanups()
        report['fixture_setup'][case.__name__] = samples
    report['disposable_projects_removed'] = True
    output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(output), 'samples': len(report['samples']), 'removed': True}))


if __name__ == '__main__':
    main()
