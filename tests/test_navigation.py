"""Recognize fixed states and execute printed follow-ups without changing their meaning."""
import contextlib
import hashlib
import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from pvm import branches, cli, core, merging, names
from test_loop import inventory

ROOT = Path(__file__).resolve().parents[1]


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pvm-navigation-')
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve(); self.root=self.base/'Book'; self.root.mkdir()
        core.init(self.root)
        self.path="- Recipe ' $(touch SHOULD_NOT_EXIST).txt"
        (self.root/self.path).write_bytes(b'Original\r\n')
        (self.root/'Research.txt').write_bytes(b'Notes\n')
        self.first=core.record(self.root,'First draft')[0]
        self.original=inventory(self.root)

    def cli(self,*args,ok=True):
        r=subprocess.run([sys.executable,str(ROOT/'bin/pvm'),*args],cwd=self.root,capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr)
        return r.stdout+r.stderr

    def evidence(self):
        return {str(p.relative_to(self.root)):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.rglob('*') if p.is_file()}

    def shell(self,command,ok=True):
        env=dict(os.environ,PATH=str(Path(sys.executable).parent)+os.pathsep+os.environ['PATH'])
        r=subprocess.run(['/bin/sh','-c',command],cwd=self.root,env=env,capture_output=True,text=True)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr)
        return r.stdout+r.stderr

    def test_history_recognition_and_legacy_project_remain_readonly(self):
        legacy=self.evidence()
        text=self.cli('history')
        self.assertRegex(text,r'Recorded: \d{4}-\d\d-\d\dT\d\d:')
        self.assertIn('Observed branch position: "main"',text)
        self.assertEqual(self.evidence(),legacy)
        names.mutate(self.root,'assign','Print milestone',identity=self.first)
        names.mutate(self.root,'assign','Second label',identity=self.first)
        (self.root/self.path).write_bytes(b'New version\n'); second=core.record(self.root,'Revised')[0]
        before=self.evidence();text=self.cli('history')
        first_row=text.index(self.first+' "First draft"')
        self.assertIn('Fixed name: "Print milestone"',text[first_row:])
        self.assertIn('Fixed name: "Second label"',text[first_row:])
        self.assertNotIn('Observed branch position: "main"',text[first_row:])
        for command in ('name','branch'):
            output=self.cli(command)
            inspect=next(line.split(': ',1)[1] for line in output.splitlines() if '  Inspect ' in line)
            result=self.shell(inspect)
            self.assertIn('Version: '+(self.first if command=='name' else second),result)
        self.assertEqual(self.evidence(),before)

    def test_fixed_followups_survive_branch_movement_and_preserve_work(self):
        (self.root/self.path).write_bytes(b'Second\n'); second=core.record(self.root,'Second')[0]
        output=self.cli('show','--id',self.first,'--only='+self.path)
        commands=[line.strip() for line in output.splitlines() if line.startswith('  pvm ')]
        comparison=next(c for c in commands if c.startswith('pvm compare '))
        preview=next(c for c in commands if c.startswith('pvm restore '))
        copy=next(c for c in commands if c.startswith('pvm copy '))
        self.assertIn('--to-id '+second,comparison)
        (self.root/self.path).write_bytes(b'Third\n');core.record(self.root,'Third')
        (self.root/'Research.txt').write_bytes(b'Unfinished unrelated research\n')
        before=self.evidence()
        self.assertIn(second,self.shell(comparison));self.shell(preview)
        self.assertEqual(self.evidence(),before)
        argv=shlex.split(copy);argv[argv.index('NEW_FOLDER')]=str(self.base/'Earlier copy')
        self.shell(shlex.join(argv))
        self.assertEqual(inventory(self.base/'Earlier copy'),self.original)
        self.assertEqual(self.evidence(),before)
        self.shell(shlex.join([arg for arg in shlex.split(preview) if arg!='--preview']))
        self.assertEqual((self.root/self.path).read_bytes(),b'Original\r\n')
        self.assertEqual((self.root/'Research.txt').read_bytes(),b'Unfinished unrelated research\n')
        self.assertFalse((self.root/'SHOULD_NOT_EXIST').exists())
        self.assertEqual(names.listing(self.root),[])

    def test_removed_line_parent_navigation_and_recovery_do_not_follow_reused_name(self):
        branches.create(self.root,'Alternative')
        (self.root/self.path).write_bytes(b'Intermediate\n'); middle=core.record(self.root,'Intermediate')[0]
        (self.root/self.path).write_bytes(b'Tip\n'); tip=core.record(self.root,'Tip')[0]
        (self.root/'Research.txt').write_bytes(b'Unfinished\n')
        branches.switch(self.root,'main',leave_work=True)
        branches.mutate(self.root,'remove','Alternative')
        branches.create(self.root,'Alternative',stay=True)
        before=self.evidence(); output=self.cli('history','--all')
        self.assertIn('Historical branch name: "Alternative" -> "main"',output)
        self.assertIn('Retained after branch removal: "Alternative" at '+tip,output)
        self.assertNotIn('Observed branch position:',output[output.index(tip+' "Tip"'):output.index('Retained after branch removal:')])
        shown=self.cli('show','--id',tip)
        parent=next(line.split(': ',1)[1] for line in shown.splitlines() if line.startswith('Inspect recorded parent:'))
        self.assertIn(middle,parent);self.assertIn('Description: "Intermediate"',self.shell(parent))
        recovery = core.recovery_history(self.root)[0][0]
        recovered = self.cli("show", "--id", recovery)
        self.assertIn("Inspect recorded base before recovery: pvm show --id " + tip, recovered)
        self.assertIn("(historical name; not a live assignment)", recovered)
        self.assertEqual(self.evidence(),before)
        self.assertEqual(names.listing(self.root),[])

    def test_uncertain_optional_context_is_explicit_and_missing_payload_stays_strict(self):
        names.mutate(self.root,'assign','Broken label',identity=self.first)
        junk=core.text(core.git(self.root,'hash-object','-w','--stdin',data=b'not a capture tag'))
        core.git(self.root,'update-ref',names.ref_for('Broken label'),junk)
        before=self.evidence(); output=self.cli('history')
        self.assertIn('Version-name evidence incomplete',output)
        self.assertNotIn('Fixed name: "Broken label"',output)
        self.assertEqual(self.evidence(),before)
        with mock.patch.object(cli.core,'git',return_value=subprocess.CompletedProcess([],1,b'',b'date unavailable')):
            self.assertEqual(cli.recorded_details(self.root,[self.first]),{})
        output=io.StringIO()
        with contextlib.redirect_stdout(output),mock.patch.object(cli,'recorded_details',return_value={}):
            cli.show_version(self.root,type('Args',(),{'id':self.first,'only':None})())
        self.assertIn('no ancestry inferred',output.getvalue())
        blob=core.snapshot(self.root,self.first)[0][self.path][1]
        (self.root/'.git/objects'/blob[:2]/blob[2:]).unlink()
        before=self.evidence(); output=self.cli('show','--id',self.first,ok=False)
        self.assertNotIn('Separate whole-version copy',output)
        self.assertEqual(self.evidence(),before)

    def test_pending_merge_inspection_and_coverage_omissions_do_not_offer_unsafe_restore(self):
        branches.create(self.root,'Alternative')
        (self.root/self.path).write_bytes(b'Source\n'); source=core.record(self.root,'Source')[0]
        branches.switch(self.root,'main')
        (self.root/self.path).write_bytes(b'Receiving\n'); core.record(self.root,'Receiving')
        merging.prepare(self.root,'Alternative')
        before=self.evidence()
        self.cli('history','--all')
        output=self.cli('show','--id',source,'--only='+self.path)
        preview=next(line.strip() for line in output.splitlines() if line.startswith('  pvm restore '))
        self.shell(preview,ok=False)
        self.assertEqual(self.evidence(),before)
        merging.cancel(self.root)
        self.cli('exclude','Research.txt');core.record(self.root,'Omit research')
        output=self.cli('show','--from','main','--only','Research.txt')
        self.assertIn('Known coverage omission',output)
        self.assertNotIn('  pvm restore ',output)
