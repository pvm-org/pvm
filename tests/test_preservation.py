"""Preservation presentation keeps identity, availability and release consequences distinct."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, core, names, release, restoration, retention

ROOT=Path(__file__).resolve().parents[1]


class PreservationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='pvm-preservation-report-');self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve();self.root=self.base/'Booklet';self.root.mkdir();core.init(self.root)
        (self.root/'Intro.txt').write_bytes(b'Original\r\n');self.first=core.record(self.root,'Family interview draft')[0]

    def evidence(self):
        return {str(p.relative_to(self.root)):(p.stat().st_mode,p.stat().st_mtime_ns,
                    hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None) for p in self.root.rglob('*')}

    def cli(self,*args,readonly=True,ok=True):
        before=self.evidence() if readonly else None
        r=subprocess.run([sys.executable,str(ROOT/'bin/pvm'),*args],cwd=self.root,capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr)
        if readonly:self.assertEqual(self.evidence(),before)
        return r.stdout+r.stderr

    def follow(self,output,prefix,readonly=True):
        command=next(line.strip().split(': ',1)[1] for line in output.splitlines() if line.strip().startswith(prefix+': '))
        before=self.evidence() if readonly else None
        env=dict(os.environ,PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ['PATH'])
        r=subprocess.run(['/bin/sh','-c',command],cwd=self.root,env=env,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        if readonly:self.assertEqual(self.evidence(),before)
        return r.stdout

    def recovery(self):
        (self.root/'Intro.txt').write_bytes(b'Unfinished interview\n')
        restoration.restore(self.root,self.first,['Intro.txt'])
        version=core.recovery_history(self.root)[0][0]
        reason=next(r['id'] for r in retention.Inventory(self.root).reasons if r['kind']=='recovery')
        return version,reason

    def test_selected_state_context_and_fixed_followups_precede_policy(self):
        label="- Interview ' $(touch SHOULD_NOT_EXIST)"
        names.mutate(self.root,'assign',label,identity=self.first)
        names.mutate(self.root,'assign','Proofreading',identity=self.first)
        output=self.cli('retention','--from',label)
        self.assertLess(output.index(self.first),output.index('No automatic expiry'))
        self.assertIn('Family interview draft',output);self.assertIn('Ordinary retrieval: capture and contents verified',output)
        self.assertIn('3 observed product reason(s)',output)
        self.assertIn('Proofreading',output)
        shown=self.follow(output,'Inspect recorded contents')
        self.assertIn('Version: '+self.first,shown)
        scope=self.follow(output,'Inspect commitment')
        self.assertIn(self.first,scope)
        self.assertFalse((self.root/'SHOULD_NOT_EXIST').exists())

    def test_missing_safeguard_damage_unknown_scope_and_uncertainty_are_not_retrieval(self):
        names.mutate(self.root,'assign','Original',identity=self.first)
        core.git(self.root,'update-ref','-d',core.VERSIONS+self.first)
        output=self.cli('retention','--id',self.first)
        self.assertIn('availability: available',output)
        self.assertIn('Ordinary retrieval: blocked; capture safeguard not observed',output)
        self.assertNotIn('Inspect recorded contents:',output)
        self.cli('copy','--id',self.first,'--to',str(self.base/'Blocked'),ok=False)
        self.assertFalse((self.base/'Blocked').exists())
        (self.root/'.git/pvm/restore.json').write_bytes(b'{')
        output=self.cli('retention','--id',self.first)
        self.assertLess(output.index('Evidence incomplete'),output.index(self.first))
        self.assertIn('other commitments/dependencies may exist',output)
        output=self.cli('retention','--id',core.ZERO,'--storage')
        self.assertNotIn('Inspect recorded contents:',output)
        self.assertIn('neither logical retained size nor reclaimable space',output)

    def test_release_preview_keeps_full_ancestry_and_every_overlapping_reason(self):
        branches.create(self.root,'Illustrated')
        (self.root/'Intro.txt').write_bytes(b'Middle\n');middle=core.record(self.root,'Captions ready')[0]
        (self.root/'Intro.txt').write_bytes(b'Tip\n');tip=core.record(self.root,'Illustrated ending')[0]
        names.mutate(self.root,'assign','Illustrated milestone',identity=tip)
        names.mutate(self.root,'assign','Print edition',identity=tip)
        branches.switch(self.root,'main');branches.mutate(self.root,'remove','Illustrated')
        observed=retention.Inventory(self.root);reason=next(r['id'] for r in observed.reasons if r['kind']=='removed')
        scope=self.cli('retention','--reason',reason)
        preview=self.follow(scope,'Preview ending only this commitment')
        for version in (self.first,middle,tip):self.assertIn(version,preview)
        for r in observed.reasons:
            if r['id']!=reason:
                self.assertIn(r['id'],preview);self.assertIn(r['label'],preview)
        self.assertIn('Captions ready',preview);self.assertIn('kept as a required ancestry/dependency',preview)
        self.assertIn('1 losing their final observed product commitment',preview)
        result=self.follow(preview,'To deliberately end only this commitment after review',readonly=False)
        self.assertIn('Contents availability before release:',result)
        self.assertNotIn('Current availability:',result)
        core.git(self.root,'reflog','expire','--expire=now','--all');core.git(self.root,'gc','--prune=now')
        self.cli('copy','--id',middle,'--to',str(self.base/'Middle'))
        self.assertEqual((self.base/'Middle/Intro.txt').read_bytes(),b'Middle\n')
        self.assertIn('ended',self.follow(result,'Inspect current protection and availability'))

    def test_pending_final_release_keeps_identity_and_distinguishes_physical_bytes(self):
        version,reason=self.recovery()
        with mock.patch.object(release,'finish',side_effect=OSError('interruption')):
            with self.assertRaises(OSError):release.perform(self.root,reason)
        output=self.cli('retention','--id',version)
        self.assertIn('Release pending; ending this commitment is not yet confirmed',output)
        preview=self.cli('release','--reason',reason,'--preview')
        self.assertIn('saved plan, not a new assessment',preview);self.assertIn(version,preview)
        self.follow(preview,'Continue only this release',readonly=False)
        self.assertEqual(core.git(self.root,'cat-file','-e',version,check=False).returncode,0)
        output=self.cli('retention','--reason',reason)
        self.assertIn('ended',output);self.assertIn('availability: available',output)
        self.assertNotIn('remains preserved',output);self.assertIn('Observed preservation reasons:',output)
        self.assertIn('Ordinary retrieval: blocked',output);self.assertNotIn('Inspect recorded contents:',output)
        self.cli('copy','--id',version,'--to',str(self.base/'Released'),ok=False)
        self.cli('release','--reason',reason)
        core.git(self.root,'reflog','expire','--expire=now','--all');core.git(self.root,'gc','--prune=now')
        self.assertIn('availability: unavailable',self.cli('retention','--reason',reason))

    def test_named_recovery_then_residual_safeguard_is_not_an_active_product_reason(self):
        version,reason=self.recovery()
        names.mutate(self.root,'assign','Interview to resume',identity=version)
        output=self.cli('retention','--id',version)
        self.assertIn('Working contents before restoration',output)
        preview=self.cli('release','--reason',reason,'--preview')
        self.assertIn('Interview to resume',preview)
        self.assertIn('0 losing their final observed product commitment',preview)
        release.perform(self.root,reason);names.mutate(self.root,'remove','Interview to resume')
        output=self.cli('retention','--id',version)
        self.assertIn('0 observed product reason(s)',output)
        self.assertIn('Capture safeguard still protects this state',output)
        self.assertIn('Ordinary retrieval: capture and contents verified',output)
        self.follow(output,'Inspect recorded contents')
