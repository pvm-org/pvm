"""A preceding-client release receipt continues without changing stored contracts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'experiments/contracts'))
from prior_states import inventory

OLDER='89e35a2b6f14bd585d4bb3ff44d50f5ac24475ef'


def run(output):
    report={'older_revision':OLDER,'commands':[], 'source_sha256':
            {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
             for p in [*sorted((ROOT/'pvm').glob('*.py')),Path(__file__),ROOT/'experiments/contracts/prior_states.py']}}
    with tempfile.TemporaryDirectory(prefix='pvm-preservation-compat-') as temp:
        base=Path(temp).resolve();old=base/'Preceding';old.mkdir()
        files=['pyproject.toml','uv.lock']+subprocess.check_output(['git','ls-tree','-r','--name-only',OLDER,'--','pvm'],cwd=ROOT,text=True).splitlines()
        for name in files:
            p=old/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(subprocess.check_output(['git','show',OLDER+':'+name],cwd=ROOT))
        env=dict(os.environ,UV_PROJECT_ENVIRONMENT=str(old/'.venv'),UV_PYTHON=sys._base_executable,UV_OFFLINE='1')
        env.pop('VIRTUAL_ENV',None);env.pop('PYTHONPATH',None)
        subprocess.run(['uv','sync','--locked','--project',str(old)],env=env,check=True,stdout=sys.stderr)
        root=base/'Booklet'
        r=subprocess.run([str(old/'.venv/bin/python'),str(ROOT/'experiments/contracts/prior_states.py'),str(root),'release-ending'],cwd=old,env=env,capture_output=True,text=True)
        assert r.returncode==0,r.stderr
        fixture=json.loads(r.stdout);assert str(old) in fixture.pop('producer')
        def cli(args,preceding=False,readonly=False):
            before=inventory(root,True)
            r=subprocess.run([str((old if preceding else ROOT)/'.venv/bin/pvm'),*args],cwd=root,capture_output=True,text=True)
            assert r.returncode==0,r.stdout+r.stderr
            if readonly:assert inventory(root,True)==before
            report['commands'].append({'preceding':preceding,'args':args,'stdout':r.stdout.replace(str(base),'<fixture>'),'stderr':r.stderr,'exit':r.returncode})
        cli(['retention','--reason',fixture['reason']],True,True)
        cli(['retention','--reason',fixture['reason']],readonly=True)
        cli(['release','--reason',fixture['reason'],'--preview'],readonly=True)
        cli(fixture['resume'])
        assert inventory(root)==fixture['working_after']
        cli(['release','--reason',fixture['reason']],True,True)
        subprocess.run(['git','reflog','expire','--expire=now','--all'],cwd=root,check=True)
        subprocess.run(['git','gc','--prune=now'],cwd=root,capture_output=True,check=True)
        assert subprocess.run(['git','cat-file','-e',fixture['unique']],cwd=root,capture_output=True).returncode!=0
        for preceding in (False,True):
            cli(['retention','--reason',fixture['reason']],preceding,True)
            target=base/('Old copy' if preceding else 'Current copy')
            cli(['copy','--id',fixture['retrieve'],'--to',str(target)],preceding,True)
            assert inventory(target)==fixture['expected']
        report['checks']=['Actual preceding release-ending receipt continued by current CLI.',
                          'Working contents preserved; ended identity remains ended in preceding client.',
                          'Released unique objects reclaimed only in disposable fixture; both clients retrieve exact surviving original.']
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n')
    print(len(report['commands']),'preceding/current interactions passed; fixtures removed.')


if __name__=='__main__':run(sys.argv[1])
