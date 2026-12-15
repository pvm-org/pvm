"""Disposable ordinary-project CLI journeys; practitioner evidence, not user research."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / '.venv/bin/pvm'


def inventory(root, management=False):
    return {str(p.relative_to(root)): ('folder' if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in sorted(root.rglob('*'))
            if management or '.git' not in p.relative_to(root).parts}


def run(output):
    report = {'kind': 'Scripted practitioner journeys; not independent usability research',
              'commands': [], 'checks': [], 'source_sha256': {
                  str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in [*sorted((ROOT/'pvm').glob('*.py')), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix='pvm-experience-') as temporary:
        base = Path(temporary).resolve()
        def cli(root, *args, ok=True, readonly=False):
            before = inventory(root, True) if readonly else None
            start = time.monotonic()
            r = subprocess.run([str(CLI), *args], cwd=root, capture_output=True, text=True)
            report['commands'].append({'project':root.name, 'args':list(args), 'exit':r.returncode,
                'seconds':round(time.monotonic()-start, 4),
                'stdout':r.stdout.replace(str(base), '<fixture>'),
                'stderr':r.stderr.replace(str(base), '<fixture>')})
            assert (r.returncode == 0) == ok, (args, r.stdout, r.stderr)
            if readonly:
                assert inventory(root, True) == before, args
            return r.stdout + r.stderr
        def save(root, path, data):
            p=root/path; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        cli(base, '--help')
        for command in ('init','history','restore','switch','merge','resolve','retention','release'):
            cli(base, command, '--help')
        original=base/'Original booklet'; original.mkdir()
        save(original,'Chapters/Opening.txt',b'Our family began by the river.\r\n')
        save(original,'Research.txt',b'Check dates.\n')
        save(original,'Exports/Preview.bin',b'preview\0\xff')
        (original/'Pictures').mkdir()
        original_state=inventory(original)
        book=base/'Family booklet'; shutil.copytree(original,book)
        cli(book,'init'); cli(book,'status',readonly=True)
        cli(book,'exclude','Exports'); cli(book,'record','--description','First complete draft')
        cli(book,'name','First draft','--from','main')
        save(book,'Chapters/Opening.txt',b'Our family settled beside the river.\n')
        save(book,'Research.txt',b'Unfinished interviews.\n')
        before=inventory(book)
        cli(book,'compare','--only','Chapters',readonly=True)
        cli(book,'record','--only','Chapters','--description','Opening ready')
        assert inventory(book)==before
        cli(book,'status',readonly=True); cli(book,'history',readonly=True)
        cli(book,'copy','--from','main','--to','../Proof copy')
        proof=base/'Proof copy'
        assert (proof/'Research.txt').read_bytes()==b'Check dates.\n'
        assert (proof/'Chapters/Opening.txt').read_bytes()==b'Our family settled beside the river.\n'
        assert not (proof/'Exports').exists() and not (proof/'.git').exists() and (proof/'Pictures').is_dir()
        cli(book/'Chapters','show','--from','First draft','--only','Opening.txt',ok=False,readonly=True)
        cli(book/'Chapters','show','--from','First draft','--only','Chapters/Opening.txt',readonly=True)
        cli(book,'restore','--from','First draft','--only','Chapters/Opening.txt','--preview',readonly=True)
        cli(book,'restore','--from','First draft','--only','Chapters/Opening.txt')
        assert (book/'Research.txt').read_bytes()==b'Unfinished interviews.\n'
        assert (book/'Exports/Preview.bin').read_bytes()==b'preview\0\xff'
        cli(book,'compare','--from','First draft','--to','main',readonly=True)
        cli(book,'record','--description','Original opening with completed interviews')
        cli(book,'history','--all',readonly=True)
        assert inventory(original)==original_state
        report['checks'].append('Booklet: original unchanged; selective inheritance, exact CRLF restoration, unfinished research and excluded bytes preserved; outside copy has empty folder and no management state.')

        pack=base/'Event pack'; pack.mkdir()
        save(pack,'Invitation.txt',b'Join us at the hall.\n')
        save(pack,'Budget.csv',b'item,cost\nvenue,100\n')
        save(pack,'Poster.bin',b'poster\0\xff')
        (pack/'Photos').mkdir()
        cli(pack,'init'); cli(pack,'record','--description','Hall plan')
        cli(pack,'name','Hall plan','--from','main')
        cli(pack,'branch','Garden plan')
        save(pack,'Invitation.txt',b'Join us in the garden.\n')
        cli(pack,'record','--description','Garden invitation')
        save(pack,'Budget.csv',b'item,cost\nvenue,250\nunfinished,50\n')
        before=inventory(pack)
        cli(pack,'switch','main',ok=False,readonly=True)
        switched=cli(pack,'switch','main','--leave-work')
        recovery=re.search(r'Recovery version: ([0-9a-f]{40})',switched)[1]
        cli(pack,'history',readonly=True); cli(pack,'history','--all',readonly=True)
        cli(pack,'switch','Garden plan')
        assert (pack/'Budget.csv').read_bytes()==b'item,cost\nvenue,100\n'
        cli(pack,'show','--id',recovery,readonly=True)
        cli(pack,'name','Unfinished garden budget','--id',recovery)
        cli(pack,'restore','--from','Unfinished garden budget','--only','Budget.csv')
        assert inventory(pack)==before
        cli(pack,'record','--description','Garden budget reviewed')
        cli(pack,'switch','main')
        save(pack,'Invitation.txt',b'Join our celebration at the hall.\n')
        cli(pack,'record','--description','Welcome wording')
        cli(pack,'merge','Garden plan')
        cli(pack,'compare',readonly=True)
        cli(pack,'merge','--complete',ok=False)
        save(pack,'Invitation.txt',b'Join our celebration in the garden.\n')
        cli(pack,'resolve','--only','Invitation.txt')
        cli(pack,'merge','--complete','--description','Combined event plan')
        assert (pack/'Invitation.txt').read_bytes()==b'Join our celebration in the garden.\n'
        assert (pack/'Budget.csv').read_bytes()==b'item,cost\nvenue,250\nunfinished,50\n'
        cli(pack,'branch','--remove','Garden plan')
        cli(pack,'retention','--from','Unfinished garden budget',readonly=True)
        evidence=cli(pack,'retention','--id',recovery,readonly=True)
        # Read the opaque printed reference, not an inferred lifetime identity.
        reason=re.search(r'(\S+) — Recovery retention:', evidence)[1]
        cli(pack,'retention','--reason',reason,readonly=True)
        cli(pack,'release','--reason',reason,'--preview',readonly=True)
        before=inventory(pack)
        cli(pack,'release','--reason',reason)
        assert inventory(pack)==before
        cli(pack,'retention','--id',recovery,readonly=True)
        cli(pack,'copy','--from','Unfinished garden budget','--to','../Saved budget')
        assert (base/'Saved budget/Budget.csv').read_bytes()==b'item,cost\nvenue,250\nunfinished,50\n'
        cli(pack,'copy','--from','main','--to','../Final pack')
        assert inventory(base/'Final pack')==inventory(pack)
        report['checks'].append('Event pack: refused switch unchanged; return does not replay recovery; named selected recovery exact; conflict requires acceptance; integrated state exact; release leaves named recovery retrievable and working files unchanged.')
        # Kill after an actual filesystem replacement, using the existing interruption technique.
        save(book,'Chapters/Opening.txt',b'New unsaved-to-PVM opening.\n')
        program='''import os, signal
from pathlib import Path
from unittest.mock import patch
from pvm import cli, restoration
original = restoration.os.replace
root = Path.cwd()
def kill_after_write(source, target):
    original(source, target)
    if root in Path(target).parents and root / '.git' not in Path(target).parents:
        os.kill(os.getpid(), signal.SIGKILL)
with patch.object(restoration.os, 'replace', side_effect=kill_after_write):
    cli.main(['restore', '--from', 'First draft', '--only', 'Chapters/Opening.txt'])
'''
        r=subprocess.run([str(ROOT/'.venv/bin/python'),'-c',program],cwd=book,capture_output=True,text=True)
        assert r.returncode == -9, r.stderr
        report['interruption']='SIGKILL after working-file replacement during selected restoration; no receipt manufactured.'
        cli(book,'status',ok=False,readonly=True)
        save(book,'Research.txt',b'Later research after interruption.\n')
        cli(book,'restore','--continue')
        assert (book/'Research.txt').read_bytes()==b'Later research after interruption.\n'
        assert (book/'Chapters/Opening.txt').read_bytes()==b'Our family began by the river.\r\n'
        cli(book,'history','--all',readonly=True)
        report['checks'].append('Interrupted selected restoration: status is nonzero and read-only; continuation preserves later unrelated edits and exact earlier CRLF bytes.')
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n')
    print(f'{len(report["commands"])} CLI interactions; {len(report["checks"])} journey outcome groups verified; fixtures removed.')


if __name__=='__main__':
    run(sys.argv[1])
