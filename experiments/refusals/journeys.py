"""Actual CLI refusals and valid fault-injected interrupted states; disposable only."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest import mock

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else ROOT
sys.path.insert(0,str(ROOT/'experiments/contracts'))
from prior_states import create, inventory as working_inventory
from pvm import cli as app, core, branches, merging, restoration


def inventory(root):
    return {str(p.relative_to(root)): ['link',str(p.readlink())] if p.is_symlink() else
            'folder' if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*'))}


def run(output):
    report={'commands':[], 'checks':[], 'source_sha256':
        {str(p.relative_to(SOURCE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((SOURCE/'pvm').glob('*.py'))}
        | {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__),ROOT/'experiments/contracts/prior_states.py')}}
    with tempfile.TemporaryDirectory(prefix='pvm-refusals-') as directory:
        base=Path(directory).resolve()
        def command(root,args,ok=True,readonly=False):
            before=inventory(root) if readonly else None
            r=subprocess.run([sys.executable,str(SOURCE/'bin/pvm'),*args],cwd=root,capture_output=True,text=True)
            report['commands'].append({'case':root.name,'args':args,'exit':r.returncode,
                'stdout':r.stdout.replace(str(base),'<fixture>'),'stderr':r.stderr.replace(str(base),'<fixture>')})
            assert (r.returncode==0)==ok,(args,r.stdout,r.stderr)
            if readonly:assert inventory(root)==before,args
            return r.stdout+r.stderr
        root=base/'Booklet';root.mkdir();core.init(root)
        (root/'Intro.txt').write_bytes(b'First introduction.\r\n');first=core.record(root,'First draft')[0]
        (base/'Existing copy').mkdir()
        command(root,['show','--id',first,'--only','Missing.txt'],False,True)
        command(root,['copy','--id',first,'--to','../Existing copy'],False,True)
        command(root,['branch','--rename','Missing','--to','Booklet'],False,True)
        command(root,['record','--unknown-option'],False,True)
        (root/'Linked.txt').symlink_to('Intro.txt')
        command(root,['status'],False,True);(root/'Linked.txt').unlink()
        branches.create(root,'Alternative',stay=True);(root/'Intro.txt').write_bytes(b'Unfinished\n')
        command(root,['switch','Alternative'],False,True)
        before=inventory(root)
        target=base/'Incomplete copy';read_blob=core.read_blob
        def fail_materialization(*args,**kwargs):
            if target.exists():raise OSError('controlled unavailable read during materialization')
            return read_blob(*args,**kwargs)
        # Actual CLI handler with a controlled I/O fault; no synthetic receipt.
        import os
        cwd=Path.cwd();os.chdir(root)
        out,err=io.StringIO(),io.StringIO()
        try:
            with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err),mock.patch.object(core,'read_blob',side_effect=fail_materialization):
                result=app.main(['copy','--id',first,'--to',str(target)])
        finally:os.chdir(cwd)
        assert result==1 and target.is_dir() and inventory(root)==before
        report['commands'].append({'case':'Incomplete copy','args':['copy','--id',first,'--to','<fixture>/Incomplete copy'],
             'fault':'controlled read failure after destination creation','exit':result,
             'stdout':out.getvalue().replace(str(base),'<fixture>'),'stderr':err.getvalue().replace(str(base),'<fixture>')})
        blob=core.snapshot(root,first)[0]['Intro.txt'][1]
        (root/'.git/objects'/blob[:2]/blob[2:]).unlink()
        command(root,['show','--id',first],False,True)
        command(root,['copy','--id',first,'--to','../Unavailable copy'],False,True)
        assert not (base/'Unavailable copy').exists()
        report['checks'].append('Input/protective/unsupported/unavailable refusals preserve full observed source inventory; copy failure leaves unverified output and no source change.')
        cases=('record','restore','switch-applied','merge-preparing-covered','merge-completing','rename-active')
        for case in cases:
            root=base/case;fixture=create(root,case)
            attempt=['switch','--stop'] if case=='switch-applied' else ['merge','--continue'] if case=='merge-completing' else ['record','--only','Intro.txt']
            output_text=command(root,attempt,False)
            # Execute newly printed primary continuation where supplied; baseline uses known valid continuation.
            follow=next((line.split(': ',1)[1] for line in output_text.splitlines() if line.startswith('Continue fixed operation: ')),None)
            resume=shlex.split(follow)[1:] if follow else fixture['resume']
            if case in ('restore','switch-applied','merge-preparing-covered','merge-completing','record'):
                command(root,['status'],False,True)
            command(root,resume)
            if case=='merge-preparing-covered':command(root,['merge','--complete'])
            if fixture.get('working_after') is not None:assert working_inventory(root)==fixture['working_after'],case
            if 'recovery' in fixture:
                copy=base/(case+' recovery');command(root,['copy','--id',fixture['recovery'],'--to',str(copy)])
                assert working_inventory(copy)==fixture['protected']
            if case.startswith('record') or case=='merge-completing':
                identity=core.reference(root,core.CURRENT);copy=base/(case+' recorded')
                command(root,['copy','--id',identity,'--to',str(copy)]);assert working_inventory(copy)==fixture['expected']
            report['checks'].append(case+': fixed continuation and expected contents verified; later work preserved where applicable.')
        root=base/'Restore cleanup';root.mkdir();core.init(root)
        (root/'Intro.txt').write_bytes(b'Original\n');first=core.record(root,'Original')[0]
        (root/'Intro.txt').write_bytes(b'Unfinished\n')
        with mock.patch.object(restoration,'cleanup',side_effect=OSError('controlled cleanup failure')):
            try:restoration.restore(root,first)
            except OSError:pass
            else:raise AssertionError('Expected cleanup interruption')
        (root/'Intro.txt').write_bytes(b'Later edit after completed restoration\n')
        command(root,['status'],False,True)
        before=working_inventory(root);command(root,['restore','--continue']);assert working_inventory(root)==before
        report['checks'].append('Completed restoration cleanup never reapplies contents over later edits.')
        root=base/'Damaged receipt';fixture=create(root,'restore')
        (root/'.git/pvm/restore.json').write_bytes(b'{')
        command(root,['record'],False,True);command(root,['status'],False,True)
        report['checks'].append('Malformed intent refuses without rewriting evidence or inferring continuation.')
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n');print(len(report['commands']),'interactions; all preservation checks passed; fixtures removed.')


if __name__=='__main__':run(sys.argv[1])
