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
    import subprocess
    from unittest import mock
    original, popen = core.git, subprocess.Popen
    calls, starts, requests = [], [], []
    def traced(location, *args, **kwargs):
        start = time.monotonic()
        result = original(location, *args, **kwargs)
        calls.append((args, time.monotonic() - start, len(result.stdout)))
        return result
    def launch(command, *args, **kwargs):
        if isinstance(command, (list, tuple)) and Path(command[0]).name == 'git':
            starts.append(list(command))
        return popen(command, *args, **kwargs)
    before = inventory(root)
    output = io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(core, 'git', traced))
        stack.enter_context(mock.patch.object(subprocess, 'Popen', launch))
        try:
            from pvm import objects
        except ImportError:
            objects = None
        if objects:
            request = objects.Reader._request
            def read(reader, identity, kind, keep):
                started = time.monotonic()
                result = request(reader, identity, kind, keep)
                requests.append((identity, kind, time.monotonic()-started))
                return result
            stack.enter_context(mock.patch.object(objects.Reader, '_request', read))
        start = time.monotonic()
        with contextlib.redirect_stdout(output):
            result = action()
            if isinstance(result, int):
                assert result == 0, label
        elapsed = time.monotonic() - start
    assert inventory(root) == before, label + ' changed project contents or management files'
    blobs = [call[0][2] for call in calls if call[0][:2] == ('cat-file', 'blob')]
    blobs += [identity for identity, kind, _ in requests if kind == 'blob']
    commands = Counter(call[0][0] for call in calls)
    commands['cat-file batch process'] += len(starts)-len(calls)
    return {'label': label, 'seconds': round(elapsed, 6),
            'git_calls': len(starts), 'commands': dict(commands),
            'short_git_seconds': round(sum(c[1] for c in calls), 6),
            'batch_request_seconds': round(sum(r[2] for r in requests), 6),
            'batch_requests': dict(Counter(kind for _, kind, _ in requests)),
            'blob_reads': len(blobs), 'unique_blob_reads': len(set(blobs)),
            'unchanged_inventory': True}


def main():
    output = Path(sys.argv[1]).resolve()
    report = {'implementation': identity.describe(), 'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'method': 'Same booklet fixture, now 1/4/12/36 versions. Counts all Git process starts including batch; request counters include streamed blobs. CLI handlers exclude Python startup/terminal rendering. Short Git time and batch request time are separate; close overhead is in handler wall time.', 'samples': []}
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
            for count in range(1, 37):
                (root / 'Chapters/Chapter 00.txt').write_text(f'Opening revision {count}\n')
                versions.append(core.record(root, f'Draft {count}')[0])
                if count in (1, 4, 12, 36):
                    for args in (['status'], ['history'], ['retention'], ['branch', 'Alternative', '--id', versions[-1], '--stay', '--preview']):
                        report['samples'].append(measure(root, f'{count} versions: ' + ' '.join(args[:2]), lambda args=args: cli.main(args)))
            for args in (['show', '--id', versions[0]], ['compare', '--from-id', versions[0], '--to-id', versions[-1]]):
                report['samples'].append(measure(root, '36 versions: ' + args[0], lambda args=args: cli.main(args)))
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
            report['batch_experiment'] = {'versions': 36, 'files_per_version': 20, 'unique_blobs': len(wanted),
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
