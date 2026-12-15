"""Shared interpretation is pure; publication and protection still require fresh evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, coverage, merging, restoration, retention


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pvm-contract-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        core.init(self.root)
        (self.root / 'Intro.txt').write_bytes(b'first\r\n')
        (self.root / 'Empty').mkdir()
        self.first = core.record(self.root, 'First')[0]

    def inventory(self):
        return {str(p.relative_to(self.root)): (p.lstat().st_mode, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob('*')}

    def prepared(self):
        (self.root / 'Intro.txt').write_bytes(b'completed\n')
        with mock.patch.object(core, 'finish_record', side_effect=OSError('pause before publication')):
            with self.assertRaises(OSError): core.record(self.root, 'Prepared')
        return core.read_json(self.root / '.git/pvm/record.json')

    def merge(self, covered=False):
        if covered:
            coverage.mutate(self.root, 'Preview', 'exclude')
        branches.create(self.root, 'Alternative')
        (self.root / 'Notes.txt').write_bytes(b'alternative\n')
        core.record(self.root, 'Alternative')
        branches.switch(self.root, 'main')
        (self.root / 'Intro.txt').write_bytes(b'main\n')
        core.record(self.root, 'Main')
        with mock.patch.object(merging, 'run_work', side_effect=OSError('pause prepared merge')):
            with self.assertRaises(OSError): merging.prepare(self.root, 'Alternative')
        return merging.read(self.root)

    def test_prepared_record_is_pure_and_legacy_optional_fields_stay_valid(self):
        pending = self.prepared()
        legacy = {k: v for k, v in pending.items() if k != 'branch'}
        for value in (pending, legacy, dict(pending, coverage={})):
            with mock.patch.object(core, 'git', side_effect=AssertionError('not a pure validator')), \
                 mock.patch.object(core, 'read_json', side_effect=AssertionError('receipt reread')):
                self.assertIs(core.validate_prepared_record(value), value)
        (self.root / 'Intro.txt').write_bytes(b'later unfinished work\n')
        core.write_json(self.root / '.git/pvm/record.json', legacy)
        self.assertEqual(core.record(self.root)[0], pending['new'])
        self.assertEqual((self.root / 'Intro.txt').read_bytes(), b'later unfinished work\n')
        self.assertEqual(core.read_blob(self.root, core.snapshot(self.root, pending['new'])[0]['Intro.txt'][1]), b'completed\n')

    def test_malformed_prepared_record_has_one_strict_and_diagnostic_contract(self):
        pending = self.prepared()
        bad = [None, [], dict(pending, unknown=True), dict(pending, old=False),
               dict(pending, index_before='x'*64), dict(pending, branch='outside'),
               dict(pending, coverage=[]), dict(pending, seal='0'),
               {k:v for k,v in pending.items() if k != 'index_before'}]
        for value in bad:
            with self.subTest(value=value):
                core.write_json(self.root / '.git/pvm/record.json', value)
                before = self.inventory()
                with self.assertRaises(core.Error): core.record(self.root)
                observed = retention.Inventory(self.root)
                self.assertTrue(any('record.json' in issue for issue in observed.issues))
                self.assertEqual(self.inventory(), before)

    def test_receipt_and_capture_decoding_rejects_duplicate_and_truncated_evidence(self):
        pending = self.prepared()
        path = self.root / '.git/pvm/record.json'
        for raw in ('{', json.dumps(pending)[:-1] + ', "new": "' + self.first + '"}', '[]'):
            path.write_text(raw)
            before = self.inventory()
            with self.assertRaises(core.Error): core.record(self.root)
            self.assertTrue(retention.Inventory(self.root).issues)
            self.assertEqual(self.inventory(), before)
        seal = core.reference(self.root, core.VERSIONS + self.first)
        raw = core.git(self.root, 'cat-file', 'tag', seal).stdout
        tree, description = core.commit_info(self.root, self.first)
        with mock.patch.object(core, 'git', side_effect=AssertionError('pure capture binding')):
            self.assertEqual(core.interpret_capture(self.first, raw, tree, description)[0], tree)
            for corrupt in (raw.rstrip()[:-1] + b', "kind": "recovery"}\n', raw[:15],
                            raw.replace(b'"format": 1', b'"format": true')):
                with self.assertRaises(core.Error): core.interpret_capture(self.first, corrupt, tree, description)

    def test_fixed_scope_disagreement_cannot_publish_a_prepared_record(self):
        entries = core.scan(self.root, store=True)
        tree = core.make_tree(self.root, entries)
        metadata = {'format': 2, 'kind': 'development', 'scope': 'covered', 'tree': tree,
                    'coverage': {'Intro.txt': 'exclude'}}
        version = core.text(core.git(self.root, 'commit-tree', tree, '-p', self.first,
                                    data=coverage.message('Invalid fixed scope', metadata)))
        seal = core.make_seal(self.root, version, metadata)
        pending = dict(new=version, old=self.first, seal=seal, index_before=core.index_digest(self.root))
        core.write_json(self.root / '.git/pvm/record.json', pending)
        before = self.inventory()
        with self.assertRaisesRegex(core.Error, 'coverage interpretation'): core.record(self.root)
        observed = retention.Inventory(self.root)
        self.assertEqual(observed.versions[version]['availability'], 'unavailable')
        self.assertEqual(core.reference(self.root, core.CURRENT), self.first)
        self.assertEqual(self.inventory(), before)

    def test_merge_schema_is_pure_but_work_source_and_live_policy_are_separate_checks(self):
        operation = self.merge(covered=True)
        with mock.patch.object(core, 'git', side_effect=AssertionError('pure receipt validation')):
            self.assertIs(merging.validate_operation(operation), operation)
        bad = copy.deepcopy(operation)
        bad['work']['capture']['coverage'] = {'Elsewhere': 'exclude'}
        core.write_json(merging.receipt(self.root), bad)
        before = self.inventory()
        with self.assertRaises(core.Error): merging.continue_merge(self.root)
        self.assertEqual(self.inventory(), before)
        bad = copy.deepcopy(operation)
        bad['state'] = 'resolving'
        bad['conflicts'] = {'Intro.txt': 'content'}
        bad['work']['accept'] = bad['work']['capture']['paths'] = ['Intro.txt']
        bad['work']['tree'] = core.text(core.git(self.root, 'mktree', data=b''))
        self.assertIs(merging.validate_operation(bad), bad)
        with self.assertRaises(core.Error): merging.validate_work_source(self.root, bad)
        core.write_json(merging.receipt(self.root), operation)
        # Valid shape/source and an owned guard do not authorize a later policy change.
        restoration.acquire_guard(self.root, operation)
        marker = core.read_json(self.root / '.git/pvm/project.json')
        marker['rules']['New exclusion'] = 'exclude'
        core.write_json(self.root / '.git/pvm/project.json', marker)
        before = self.inventory()
        with self.assertRaisesRegex(core.Error, 'Coverage changed'): merging.continue_merge(self.root)
        self.assertEqual(self.inventory(), before)

    def test_diagnostics_interpret_observed_receipts_without_reopening_them(self):
        operation = self.merge()
        rename = dict(format=1, operation='a'*32, state='active', old=core.MAIN,
                      new=branches.ref_for('Renamed'), tip=self.first, index_before=None)
        # Isolate the observed-byte interpreter; real Inventory still rechecks its whole observation.
        value = retention.Inventory.__new__(retention.Inventory)
        value.root = self.root
        value.observed = (0, b'', b'', {name: None for name in retention.RECEIPTS})
        value.observed[3].update({'merge.json': json.dumps(operation).encode(),
                                  'branch-rename.json': json.dumps(rename).encode()})
        value.operations, value.issues, value.seals = [], [], {}
        with mock.patch.object(merging, 'read', side_effect=AssertionError('must use observed bytes')), \
             mock.patch.object(branches, 'rename_pending', side_effect=AssertionError('must use observed bytes')):
            value.read_operations()
        self.assertFalse(value.issues)
        self.assertEqual(len(value.operations), 2)
        for invalid in (dict(rename, format=True), dict(rename, new=core.MAIN)):
            with self.assertRaises(core.Error): branches.validate_rename(invalid)
        # Embedded completion uses the same prepared-record validator, plus merge-specific context.
        completing = copy.deepcopy(operation)
        completing.update(state='completing', work=None,
                          completion=dict(new=operation['source'], old=operation['receiving'],
                                          seal='a'*40, branch=operation['branch'], index_before=operation['index_before']))
        self.assertIs(merging.validate_operation(completing), completing)
        completing['completion']['index_before'] = False
        with self.assertRaises(core.Error): merging.validate_operation(completing)
