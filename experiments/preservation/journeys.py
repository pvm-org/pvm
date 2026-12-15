"""Preservation intentions in disposable booklets; real CLI and explicit fault fixtures."""
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

from pvm import core, branches, names, restoration, retention, release

ROOT = Path(__file__).resolve().parents[2]


def inventory(root, management=True):
    return {str(p.relative_to(root)): [p.stat().st_mode, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None]
            for p in sorted(root.rglob('*')) if management or '.git' not in p.relative_to(root).parts}


def run(output):
    report = {'commands': [], 'checks': [], 'source_sha256':
              {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in [*sorted((ROOT/'pvm').glob('*.py')), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix='pvm-preservation-') as temp:
        base = Path(temp).resolve(); root = base/'Booklet'; root.mkdir()
        def cli(args, ok=True, readonly=False, project=None):
            project = project or root
            before = inventory(project) if readonly else None
            r = subprocess.run([sys.executable, str(ROOT/'bin/pvm'), *args], cwd=project, capture_output=True, text=True)
            assert (r.returncode == 0) == ok, (args, r.stdout, r.stderr)
            if readonly: assert inventory(project) == before, args
            report['commands'].append({'project': project.name, 'args': args, 'exit': r.returncode,
                 'lines': len(r.stdout.splitlines()), 'stdout': r.stdout.replace(str(base), '<fixture>'),
                 'stderr': r.stderr.replace(str(base), '<fixture>')})
            return r.stdout
        cli(['init'])
        (root/'Intro.txt').write_bytes(b'First draft\r\n'); (root/'Scan.bin').write_bytes(bytes(range(256))); (root/'Empty').mkdir()
        cli(['record', '--description', 'Family interview draft']); first = core.reference(root, core.CURRENT)
        cli(['name', 'Interview milestone', '--id', first]); cli(['name', 'Proofreading copy', '--id', first])
        cli(['branch', 'Illustrated edition'])
        (root/'Intro.txt').write_bytes(b'Illustrated middle\n'); cli(['record','--description','Photo captions ready']); middle=core.reference(root,core.CURRENT)
        (root/'Intro.txt').write_bytes(b'Illustrated final\n'); cli(['record','--description','Illustrated ending']); tip=core.reference(root,core.CURRENT)
        cli(['name','Illustrated milestone','--id',tip])
        (root/'Research.txt').write_bytes(b'Unfinished family interview\n'); protected=inventory(root,False)
        cli(['switch','main','--leave-work']); recovery=core.recovery_history(root)[0][0]
        cli(['name','Interview to resume','--id',recovery])
        cli(['branch','--remove','Illustrated edition'])
        reasons=retention.Inventory(root).reasons
        removed=next(r['id'] for r in reasons if r['kind']=='removed')
        recovery_reason=next(r['id'] for r in reasons if r['kind']=='recovery')
        cli(['history','--all'],readonly=True)
        cli(['retention'],readonly=True)
        cli(['retention','--from','Interview milestone'],readonly=True)
        cli(['retention','--id',recovery],readonly=True)
        reason_view=cli(['retention','--reason',removed],readonly=True)
        # Fixed follow-ups, when present, are executed without guessing a new selector.
        command=next((l.split(': ',1)[1] for l in reason_view.splitlines() if l.startswith('Preview ending only this commitment: ')),None)
        cli(shlex.split(command)[1:] if command else ['release','--reason',removed,'--preview'],readonly=True)
        cli(['release','--reason',removed])
        cli(['retention','--reason',removed],readonly=True)
        cli(['retention','--id',middle],readonly=True)
        copied=base/'Intermediate copy';cli(['copy','--id',middle,'--to',str(copied)])
        assert (copied/'Intro.txt').read_bytes()==b'Illustrated middle\n'
        cli(['release','--reason',recovery_reason,'--preview'],readonly=True)
        cli(['release','--reason',recovery_reason])
        copied=base/'Recovery copy';cli(['copy','--id',recovery,'--to',str(copied)])
        assert inventory(copied,False)==protected
        cli(['name','--remove','Interview to resume']);cli(['retention','--id',recovery],readonly=True)
        report['checks'].append('Named recovery and required intermediate ancestry remain exactly retrievable; removing the last name leaves residual safeguards, not automatic cleanup.')
        # Independent damaged copies preserve known commitments and expose missing primary protection.
        damaged=base/'Damaged booklet';shutil.copytree(root,damaged)
        core.git(damaged,'update-ref','-d',core.VERSIONS+first)
        cli(['retention','--from','Interview milestone'],readonly=True,project=damaged)
        cli(['copy','--id',first,'--to',str(base/'Blocked copy')],ok=False,readonly=True,project=damaged)
        blob=core.snapshot(root,first)[0]['Intro.txt'][1]
        (damaged/'.git/objects'/blob[:2]/blob[2:]).unlink()
        cli(['retention','--from','Interview milestone'],readonly=True,project=damaged)
        cli(['retention','--id',core.ZERO,'--storage'],readonly=True,project=damaged)
        (damaged/'.git/pvm/restore.json').write_bytes(b'{')
        cli(['retention','--id',first],readonly=True,project=damaged)
        assert not (base/'Blocked copy').exists()
        report['checks'].append('Missing safeguards block ordinary copy despite diagnostic availability; damaged payloads and malformed operation evidence remain explicit, read-only and un-repaired.')
        # A final recovery commitment: pending publication, release, physical presence, then outside reclamation.
        (root/'Intro.txt').write_bytes(b'Unique unfinished draft\n');cli(['restore','--id',first,'--only','Intro.txt'])
        final=next(v for v,_,_ in core.recovery_history(root) if v!=recovery)
        reason=next(r['id'] for r in retention.Inventory(root).reasons if r['kind']=='recovery' and r['version']==final)
        cli(['release','--reason',reason,'--preview'],readonly=True)
        with mock.patch.object(release,'finish',side_effect=OSError('controlled release interruption')):
            try:release.perform(root,reason)
            except OSError:pass
            else:raise AssertionError('Expected interruption')
        cli(['retention','--reason',reason],readonly=True)
        cli(['release','--reason',reason,'--preview'],readonly=True)
        cli(['release','--reason',reason])
        cli(['retention','--id',final],readonly=True)
        assert core.git(root,'cat-file','-e',final,check=False).returncode==0
        cli(['copy','--id',final,'--to',str(base/'Released copy')],ok=False,readonly=True)
        cli(['retention','--reason',reason],readonly=True)
        cli(['release','--reason',reason],readonly=True)
        core.git(root,'reflog','expire','--expire=now','--all');core.git(root,'gc','--prune=now')
        assert core.git(root,'cat-file','-e',final,check=False).returncode!=0
        cli(['retention','--id',final,'--storage'],readonly=True)
        copied=base/'Survivor copy';cli(['copy','--id',middle,'--to',str(copied)])
        assert (copied/'Intro.txt').read_bytes()==b'Illustrated middle\n'
        report['checks'].append('Pending release continues fixed lifetime; final logical release blocks retrieval while physical bytes still exist; later disposable Git reclamation removes released objects and preserves exact survivor retrieval.')
    report['fixtures_removed']=True
    Path(output).write_text(json.dumps(report,indent=2)+'\n')
    print(len(report['commands']),'CLI interactions; all preservation checks passed; fixtures removed.')


if __name__=='__main__':run(sys.argv[1])
