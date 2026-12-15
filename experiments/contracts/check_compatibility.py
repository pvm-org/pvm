"""Actual preceding writers create interrupted booklets; current CLI resumes each fixed intent."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from prior_states import inventory

ROOT = Path(__file__).resolve().parents[2]
OLDER = '70ba0a766549a48b1dd01dc8b6658a3b381540b0'
CASES = ('record', 'record-covered', 'restore', 'switch-applied', 'merge-preparing-covered',
         'merge-completing', 'rename-active', 'release-ending')


def run(output):
    report = {'older_revision': OLDER, 'cases': [], 'commands': [],
              'source_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [*sorted((ROOT/'pvm').glob('*.py')), *sorted(Path(__file__).parent.glob('*.py'))]}}
    with tempfile.TemporaryDirectory(prefix='pvm-contract-compat-') as temporary:
        base = Path(temporary).resolve()
        old = base/'Preceding checkout';old.mkdir()
        paths = ['pyproject.toml', 'uv.lock'] + subprocess.check_output(
            ['git','ls-tree','-r','--name-only',OLDER,'--','pvm'],cwd=ROOT,text=True).splitlines()
        for name in paths:
            target=old/name;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(subprocess.check_output(['git','show',OLDER+':'+name],cwd=ROOT))
        env=dict(os.environ,UV_PROJECT_ENVIRONMENT=str(old/'.venv'),UV_PYTHON=sys._base_executable,UV_OFFLINE='1')
        env.pop('VIRTUAL_ENV',None);env.pop('PYTHONPATH',None)
        subprocess.run(['uv','sync','--locked','--project',str(old)],env=env,check=True,stdout=sys.stderr)
        current=ROOT/'.venv/bin/pvm';previous=old/'.venv/bin/pvm'
        def cli(root,args,preceding=False):
            start=time.monotonic()
            result=subprocess.run([str(previous if preceding else current),*args],cwd=root,capture_output=True,text=True)
            report['commands'].append({'project':root.name,'preceding':preceding,'args':args,'exit':result.returncode,
                                       'seconds':round(time.monotonic()-start,4),
                                       'stdout':result.stdout.replace(str(base),'<fixture>'),
                                       'stderr':result.stderr.replace(str(base),'<fixture>')})
            assert result.returncode==0,result.stdout+result.stderr
            return result.stdout
        for case in CASES:
            root=base/case
            result=subprocess.run([str(old/'.venv/bin/python'),str(Path(__file__).with_name('prior_states.py')),str(root),case],
                                  cwd=old,env=env,capture_output=True,text=True)
            assert result.returncode==0,result.stdout+result.stderr
            fixture=json.loads(result.stdout);assert str(old) in fixture.pop('producer')
            before=inventory(root,True)
            assert cli(root,['retention'],True)==cli(root,['retention'])
            assert inventory(root,True)==before
            cli(root,fixture['resume'])
            if case=='merge-preparing-covered':
                cli(root,['merge','--complete','--description','Reviewed integration'])
                assert (root/'Preview.bin').read_bytes()==b'excluded preview\0'
            if fixture.get('working_after') is not None:
                assert inventory(root)==fixture['working_after']
            if case.startswith('merge'):
                version=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
                parents=subprocess.check_output(['git','rev-list','--parents','-n','1',version],cwd=root,text=True).split()[1:]
                assert parents==fixture['parents'];fixture['retrieve']=version
            if case=='restore':
                cli(root,['copy','--id',fixture['recovery'],'--to',str(base/(case+' protected'))])
                assert inventory(base/(case+' protected'))==fixture['protected']
                receipt=json.loads((root/'.git/pvm/restore.json').read_text())
                later=next(v for v in receipt['recoveries'] if v!=fixture['recovery'])
                cli(root,['copy','--id',later,'--to',str(base/(case+' later'))])
                assert inventory(base/(case+' later'))==fixture['later_protected']
            if case=='switch-applied':
                cli(root,['copy','--id',fixture['recovery'],'--to',str(base/(case+' protected'))])
                assert inventory(base/(case+' protected'))==fixture['protected']
                assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==fixture['target']
            if case=='rename-active':
                assert subprocess.check_output(['git','symbolic-ref','HEAD'],cwd=root,text=True).strip()==fixture['receipt']['new']
            if case=='release-ending':
                cli(root,['release','--reason',fixture['reason']])
                subprocess.run(['git','reflog','expire','--expire=now','--all'],cwd=root,check=True)
                subprocess.run(['git','gc','--prune=now'],cwd=root,check=True,capture_output=True)
                assert subprocess.run(['git','cat-file','-e',fixture['unique']],cwd=root,capture_output=True).returncode!=0
            if 'retrieve' in fixture:
                for preceding in (False,True):
                    target=base/(case+(' previous copy' if preceding else ' current copy'))
                    cli(root,['copy','--id',fixture['retrieve'],'--to',str(target)],preceding)
                    assert inventory(target)==fixture['expected'] and not (target/'.git').exists()
            # Completed states remain inspectable by the actual preceding client.
            assert cli(root,['retention'],True)==cli(root,['retention'])
            fixture['continued_and_verified']=True;report['cases'].append(fixture)
            print('Verified preceding interrupted state: '+case,flush=True)
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    run(sys.argv[1])
