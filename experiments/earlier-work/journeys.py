"""Remembered milestones, alternatives and set-aside work through actual CLI use."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT
CLI = SOURCE/'bin/pvm'


def inventory(root):
    return {str(p.relative_to(root)): 'folder' if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*'))}


def run(output):
    report={'commands':[], 'checks':[], 'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
             for p in [Path(__file__)]}
              | {str(p.relative_to(SOURCE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((SOURCE/'pvm').glob('*.py'))}}
    with tempfile.TemporaryDirectory(prefix='pvm-earlier-') as directory:
        base=Path(directory).resolve(); original=base/'Original recipe booklet'; original.mkdir()
        (original/'Recipes').mkdir(); (original/'Recipes/Soup.txt').write_bytes(b'Grandmother\'s soup\r\n')
        (original/'Research.txt').write_bytes(b'Interview notes\n')
        (original/'Photos').mkdir(); (original/'Photos/Scan.bin').write_bytes(b'scan\0\xff')
        before_original=inventory(original); root=base/'Recipe booklet'; shutil.copytree(original,root)
        def cli(*args, readonly=False, ok=True):
            before=inventory(root) if readonly else None
            result=subprocess.run([sys.executable,str(CLI),*args],cwd=root,capture_output=True,text=True)
            report['commands'].append({'args':list(args),'exit':result.returncode,
                'stdout':result.stdout.replace(str(base),'<fixture>'),'stderr':result.stderr.replace(str(base),'<fixture>')})
            assert (result.returncode==0)==ok,(args,result.stdout,result.stderr)
            if readonly: assert inventory(root)==before,args
            return result.stdout+result.stderr
        def record(description):
            out=cli('record','--description',description)
            return re.search(r'\b[0-9a-f]{40}\b',out)[0]
        cli('init'); first=record('Family interview draft')
        cli('name','Before proofreading','--from','main')
        (root/'Recipes/Soup.txt').write_bytes(b'Proofread soup recipe\n')
        record('Proofreading completed')
        cli('name','Print milestone','--from','main')
        cli('branch','Illustrated edition')
        (root/'Photos/Scan.bin').write_bytes(b'cleaned scan\0\xfe')
        intermediate=record('Cleaned family photograph')
        (root/'Recipes/Soup.txt').write_bytes(b'Soup with a family story\n')
        tip=record('Illustrated story layout')
        (root/'Research.txt').write_bytes(b'Unfinished interview with uncle\n')
        switched=cli('switch','main','--leave-work')
        recovery=re.search(r'Recovery version: ([0-9a-f]{40})',switched)[1]
        cli('branch','--remove','Illustrated edition')
        cli('branch','Illustrated edition','--stay')  # Reused spelling, different position.
        (root/'Research.txt').write_bytes(b'Unrelated current research\n')
        cli('history',readonly=True); cli('name',readonly=True); cli('branch',readonly=True)
        history=cli('history','--all',readonly=True)
        # Follow actual printed fixed-ID instructions, without guessing a name/branch selector.
        printed=[]
        for line in history.splitlines():
            if line.startswith('  Inspect: ') or line.startswith('  Inspect former tip '):
                command=line.split(': ',1)[1]
                if command not in printed: printed.append(command)
        for command in printed:
            shown=cli(*shlex.split(command)[1:],readonly=True)
            if '--id '+tip in command:
                for line in shown.splitlines():
                    if line.startswith('Inspect recorded parent: '):
                        cli(*shlex.split(line.split(': ',1)[1])[1:],readonly=True)
        report['printed_followups_executed']=len(printed)
        cli('show','--from','Print milestone',readonly=True)
        cli('show','--id',first,'--only','Recipes/Soup.txt',readonly=True)
        cli('compare','--from-id',first,'--to','Print milestone','--only','Recipes',readonly=True)
        cli('copy','--id',first,'--to','../Earlier draft')
        expected={k:v for k,v in before_original.items()}
        assert inventory(base/'Earlier draft')==expected
        cli('show','--id',tip,readonly=True)
        cli('show','--id',intermediate,'--only','Photos/Scan.bin',readonly=True)
        cli('copy','--id',intermediate,'--to','../Earlier illustration')
        assert (base/'Earlier illustration/Photos/Scan.bin').read_bytes()==b'cleaned scan\0\xfe'
        cli('show','--id',recovery,readonly=True)
        cli('show','--id',recovery,'--only','Research.txt',readonly=True)
        cli('restore','--id',recovery,'--only','Research.txt','--preview',readonly=True)
        cli('restore','--id',recovery,'--only','Research.txt')
        assert (root/'Research.txt').read_bytes()==b'Unfinished interview with uncle\n'
        cli('retention','--id',recovery,readonly=True)
        cli('restore','--id',first,'--only','Recipes/Soup.txt','--preview',readonly=True)
        cli('restore','--id',first,'--only','Recipes/Soup.txt')
        assert (root/'Recipes/Soup.txt').read_bytes()==b'Grandmother\'s soup\r\n'
        assert (root/'Research.txt').read_bytes()==b'Unfinished interview with uncle\n'
        assert inventory(original)==before_original
        report['checks']=['Original preserved; earlier complete copy exactly matches it.',
            'Removed intermediate illustration retrieved exactly despite historical branch spelling reuse.',
            'Set-aside research recognized, inspected and restored without automatic naming.',
            'Selected earlier CRLF recipe restored without displacing recovered research.',
            'All history/name/branch/show/compare/retention/preview inspections preserve full project inventory.']
        report['identities']={'first':first,'intermediate':intermediate,'removed_tip':tip,'recovery':recovery}
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n')
    print(len(report['commands']),'CLI interactions; all outcome checks passed; fixtures removed.')


if __name__=='__main__':run(sys.argv[1])
