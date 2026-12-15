"""Scoped batch reads: exact bytes, corruption/refusal, process cleanup, and reuse boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
from unittest import mock
import zlib

from pvm import branches, core, coverage, names, objects, retention


class ObjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pvm-objects-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        core.init(self.root)

    def blob(self, data):
        return core.text(core.git(self.root, 'hash-object', '-w', '--stdin', data=data))

    def first(self):
        (self.root / 'Opening.txt').write_bytes(b'first\r\n')
        (self.root / 'Empty folder').mkdir()
        return core.record(self.root, 'First')[0]

    def fake(self, response, suffix=''):
        original = subprocess.Popen
        processes = []
        code = 'import sys\nsys.stdin.buffer.readline()\nsys.stdout.buffer.write(%r)\nsys.stdout.buffer.flush()\n%s' % (response, suffix)
        def launch(command, **kwargs):
            process = original([sys.executable, '-c', code], **kwargs)
            processes.append(process)
            return process
        return mock.patch.object(objects.subprocess, 'Popen', launch), processes

    def test_streams_large_and_empty_binary_payloads_once_without_retaining_bytes(self):
        data = bytes(range(256)) * (128 * 1024)  # 32 MiB, prepared outside measured allocation.
        blob = self.blob(data)
        del data
        empty = self.blob(b'')
        entries = {'Cover.bin': ('100644', blob), 'Alias.bin': ('100755', blob), 'Empty': ('100644', empty)}
        with objects.Reader(self.root) as reader, mock.patch.object(reader, '_request', wraps=reader._request) as requests:
            tracemalloc.start()
            try:
                reader.verify_payloads(entries)
                reader.verify_payloads(entries)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 2 * 1024 * 1024)  # Detect payload-sized buffering, not a speed target.
            self.assertEqual(requests.call_count, 2)
            self.assertEqual(reader.cache_bytes, 0)
            process = reader.process
        self.assertIsNotNone(process.returncode)
        self.assertTrue(process.stdout.closed)
        self.assertEqual(reader.verified, set())
        with self.assertRaises(core.Error): reader.verify_payloads(entries)

    def test_metadata_cache_is_byte_bounded_and_tree_interpretation_matches_git(self):
        first = self.first()
        (self.root / 'Nested').mkdir()
        (self.root / 'Nested/Empty').mkdir()
        (self.root / 'Nested/Unicode é\tname').write_bytes(b'\0opaque\xff')
        (self.root / 'Nested/Unicode é\tname').chmod(0o755)
        second = core.record(self.root, 'Second')[0]
        tree = core.commit_info(self.root, second)[0]
        expected = {}
        for item in core.git(self.root, 'ls-tree', '-r', '-t', '-z', tree).stdout.split(b'\0'):
            if item:
                header, name = item.split(b'\t', 1)
                mode, kind, identity = header.decode().split()
                expected[name.decode()] = (mode, '' if kind == 'tree' else identity)
        with objects.Reader(self.root) as reader:
            self.assertEqual(core.tree_entries(self.root, tree, reader), expected)
            self.assertEqual(core.tree_entries(self.root, tree), expected)
            self.assertEqual(core.commit_info(self.root, first, reader), core.commit_info(self.root, first))
        raw = core.git(self.root, 'cat-file', 'commit', second).stdout
        with mock.patch.object(objects, 'CACHE_BYTES', len(raw)), objects.Reader(self.root) as reader:
            reader.read(first, 'commit')
            reader.read(second, 'commit')
            self.assertLessEqual(reader.cache_bytes, len(raw))
            self.assertNotIn((first, 'commit'), reader.cache)
            self.assertEqual(reader.read(second, 'commit'), raw)

    def test_bad_frames_hashes_types_and_exits_refuse_and_reap(self):
        data = b'abc\0\n'
        identity = core.blob_id(data)
        header = (identity + ' blob ' + str(len(data)) + '\n').encode()
        valid = header + data + b'\n'
        cases = [b'', (identity+' missing\n').encode(), b'bad header\n',
                 header.replace(b'blob', b'tree') + data + b'\n',
                 header.replace(b'5\n', b'-1\n'), header+data[:-1], header+data+b'x',
                 header+b'wrong'+b'\n', valid+b'unexpected']
        for response in cases:
            with self.subTest(response=response):
                patch, processes = self.fake(response)
                with patch, self.assertRaises(core.Error):
                    with objects.Reader(self.root) as reader:
                        reader.verify_payloads({'File': ('100644', identity)})
                self.assertTrue(all(p.poll() is not None and p.stdout.closed and p.stdin.closed for p in processes))
        patch, processes = self.fake(valid, 'sys.stderr.write("x" * 131072);sys.exit(3)')
        with patch, self.assertRaises(core.Error):
            with objects.Reader(self.root) as reader:
                reader.verify_payloads({'File': ('100644', identity)})
        self.assertIsNotNone(processes[0].returncode)
        patch, processes = self.fake(valid, 'sys.stdin.buffer.read();import time;time.sleep(60)')
        with patch, self.assertRaises(core.Error):
            with objects.Reader(self.root) as reader:
                reader.verify_payloads({'File': ('100644', identity)})
                wait = reader.process.wait
                def timeout_once(timeout=None):
                    if timeout is not None:
                        raise subprocess.TimeoutExpired('batch reader', timeout)
                    return wait()
                reader.process.wait = timeout_once
        self.assertIsNotNone(processes[0].returncode)

    def test_interrupt_and_launch_failure_close_resources(self):
        identity = core.blob_id(b'abc')
        patch, processes = self.fake((identity+' blob 3\n').encode(), 'sys.stdin.buffer.read()')
        start = objects.Reader._start
        def interrupted(reader):
            start(reader)
            reader.process.stdout.read = mock.Mock(side_effect=KeyboardInterrupt)
        with patch, mock.patch.object(objects.Reader, '_start', interrupted), self.assertRaises(KeyboardInterrupt):
            with objects.Reader(self.root) as reader:
                reader.verify_payloads({'File': ('100644', identity)})
        self.assertIsNotNone(processes[0].returncode)
        temporary = tempfile.TemporaryFile()
        with mock.patch.object(objects.tempfile, 'TemporaryFile', return_value=temporary), mock.patch.object(objects.subprocess, 'Popen', side_effect=OSError('cannot launch')):
            with self.assertRaises(OSError), objects.Reader(self.root) as reader:
                reader.verify_payloads({'File': ('100644', identity)})
        self.assertTrue(temporary.closed)

    def test_missing_and_corrupt_objects_do_not_poison_other_diagnostics_or_later_passes(self):
        first = self.first()
        blob = core.snapshot(self.root, first)[0]['Opening.txt'][1]
        (self.root / 'Opening.txt').write_bytes(b'second')
        second = core.record(self.root)[0]
        path = self.root / '.git/objects' / blob[:2] / blob[2:]
        original = path.read_bytes()
        # A valid zlib object at the wrong identity must fail streaming hash verification.
        path.unlink()
        path.write_bytes(zlib.compress(b'blob 7\0damaged'))
        data = retention.Inventory(self.root)
        self.assertEqual(data.versions[first]['availability'], 'unavailable')
        self.assertEqual(data.versions[second]['availability'], 'available')
        self.assertIsNone(data.reader)
        with self.assertRaises(core.Error): branches.lineage(self.root, second)
        path.write_bytes(b'not a compressed Git object')
        damaged = retention.Inventory(self.root)
        self.assertEqual(damaged.versions[first]['availability'], 'unavailable')
        self.assertEqual(damaged.versions[second]['availability'], 'available')
        path.unlink()
        data = retention.Inventory(self.root)
        self.assertEqual(data.versions[first]['availability'], 'unavailable')
        self.assertEqual(data.versions[second]['availability'], 'available')
        path.write_bytes(original)
        self.assertEqual(retention.Inventory(self.root).versions[first]['availability'], 'available')
        self.assertEqual(len(branches.lineage(self.root, second)), 2)

    def test_malformed_tree_is_not_empty_scope(self):
        raw = b'100644 Broken\0short'
        tree = core.text(core.git(self.root, 'hash-object', '-t', 'tree', '--literally', '-w', '--stdin', data=raw))
        with objects.Reader(self.root) as reader, self.assertRaises(core.Error):
            core.tree_entries(self.root, tree, reader)

    def test_metadata_binding_conflicts_and_historical_scope_remain_distinct(self):
        first = self.first()
        coverage.mutate(self.root, 'Opening.txt', 'exclude')
        second = core.record(self.root)[0]
        seal = core.reference(self.root, core.VERSIONS + second)
        with objects.Reader(self.root) as reader:
            tree, description, metadata = core.sealed_capture(self.root, second, seal, reader=reader)
            self.assertEqual(core.capture_entries(self.root, tree, metadata, reader), core.capture(self.root, second)[0])
            self.assertEqual(metadata['coverage'], {'Opening.txt': 'exclude'})
            with self.assertRaises(core.Error): core.sealed_capture(self.root, first, seal, reader=reader)
            with self.assertRaises(core.Error): core.sealed_capture(self.root, second, seal, 'recovery', reader=reader)
        # An alternative valid recovery interpretation of the SAME format-1 commit
        # must not disappear behind a cache keyed only by version identity.
        tree = core.commit_info(self.root, first)[0]
        recovery = {'format': 1, 'kind': 'recovery', 'scope': 'whole', 'tree': tree,
                    'source': first, 'base': first, 'paths': None, 'operation': 'a'*32, 'purpose': 'before-restore'}
        other = core.make_seal(self.root, first, recovery)
        core.git(self.root, 'update-ref', names.ref_for('Conflicting evidence'), other)
        observed = retention.Inventory(self.root)
        self.assertEqual(observed.versions[first]['availability'], 'unknown')
        self.assertIsNone(observed.versions[first]['metadata'])
        self.assertTrue(any('Conflicting' in issue for issue in observed.versions[first]['issues']))

    def test_fresh_ref_observations_and_expected_values_are_not_cached(self):
        first = self.first()
        seal = core.reference(self.root, core.VERSIONS + first)
        original = objects.Reader.verify_payloads
        def change(reader, entries):
            original(reader, entries)
            core.git(self.root, 'update-ref', '-d', core.VERSIONS + first)
        with mock.patch.object(objects.Reader, 'verify_payloads', change):
            with self.assertRaisesRegex(core.Error, 'changed during inspection'):
                retention.Inventory(self.root)
        core.git(self.root, 'update-ref', core.VERSIONS + first, seal)
        with mock.patch.object(objects.Reader, 'verify_payloads', change):
            checks = branches.lineage(self.root, first)
        self.assertEqual(checks, [(core.VERSIONS + first, seal)])
        with self.assertRaises(core.Error):
            branches.transaction(self.root, ['verify %s %s' % pair for pair in checks])
        with self.assertRaises(core.Error): branches.lineage(self.root, first)


if __name__ == '__main__':
    unittest.main()
