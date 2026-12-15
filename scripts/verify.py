"""Run tests with nonempty selection, or check a strictly documentation-only change."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


def tests(match=None):
    # Match unittest -k semantics: substring unless a '*' pattern was supplied.
    sys.path.insert(0, str(ROOT))
    loader = unittest.TestLoader()
    if match:
        loader.testNamePatterns = [match if '*' in match else f'*{match}*']
    suite = loader.discover(str(ROOT / 'tests'))
    count = suite.countTestCases()
    if not count:
        print(f'No tests matched {match!r}. Check TEST; no verification performed.', file=sys.stderr)
        return 2
    print(f'Running {count} tests' + (f' matching {match!r}.' if match else ' (includes the complete CLI demo once).'),
          file=sys.stderr, flush=True)
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def git(*args):
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    result = subprocess.run(['git', '-c', 'core.fileMode=true', '-c', 'core.fsmonitor=false', *args],
                            cwd=ROOT, env=env, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode('utf-8', 'replace').strip() or 'Git verification failed.')
    return result.stdout


def documentation(path):
    parts = Path(path).parts
    return path in ('README.md', 'AGENTS.md') or (parts[0] in ('docs', '.pm') and path.endswith('.md'))


def docs(base):
    if not base:
        raise ValueError('Supply BASE=<previously verified commit>; otherwise run make check.')
    commit = git('rev-parse', '--verify', '--end-of-options', base + '^{commit}').decode().strip()
    git('merge-base', '--is-ancestor', commit, 'HEAD')
    for entry in git('ls-files', '-v', '-z').split(b'\0'):
        if entry and (entry[:1].islower() or entry[:1] == b'S'):
            raise ValueError('Git may hide tracked changes (assume-unchanged/skip-worktree): '
                             + repr(os.fsdecode(entry[2:])) + '; run make check.')
    changed = set()
    for args in (('diff', '--no-renames', '--name-only', '-z', commit, '--'),
                 ('diff', '--cached', '--no-renames', '--name-only', '-z', commit, '--'),
                 # Do not adopt ambient ignore rules: hidden new runtime/resources still matter.
                 ('ls-files', '--others', '-z', '--exclude=/.venv/', '--exclude=/dist/',
                  '--exclude=/*.egg-info/', '--exclude=__pycache__/', '--exclude=*.pyc',
                  '--exclude=*.pyo', '--exclude=.DS_Store')):
        changed.update(os.fsdecode(p) for p in git(*args).split(b'\0') if p)
    refused = sorted(p for p in changed if not documentation(p))
    if refused:
        raise ValueError('Documentation-only verification refused; run make check. Non-documentation changes:\n'
                         + '\n'.join('  ' + repr(p) for p in refused))
    # Markdown links/executable files are not ordinary documentation content.
    for path in sorted(changed):
        file = ROOT / path
        if os.path.lexists(file) and (file.is_symlink() or not file.is_file() or file.stat().st_mode & 0o111):
            raise ValueError(f'Non-regular or executable documentation: {path!r}; run make check.')
        for entry in git('ls-files', '--stage', '-z', '--', path).split(b'\0'):
            if entry and (not entry.startswith(b'100644 ') or entry.split(b'\t', 1)[0].split()[-1] != b'0'):
                raise ValueError(f'Non-regular or unresolved staged documentation: {path!r}; run make check.')
        if file.exists():
            # Includes untracked documents, which Git's diff checks do not examine.
            for number, line in enumerate(file.read_text(encoding='utf-8').splitlines(), 1):
                if line.rstrip(' \t') != line:
                    raise ValueError(f'Trailing whitespace: {path}:{number}')
    git('diff', '--check', commit, '--')
    git('diff', '--cached', '--check', commit, '--')
    print(f'Documentation-only check passed against {commit}: {len(changed)} changed paths.')
    print('Only README.md, AGENTS.md, docs/**/*.md and .pm/**/*.md changes are permitted.')
    print('Review wording, new files, and relative links. This did not run the engineering gate or certify BASE.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    selection = actions.add_parser('tests')
    selection.add_argument('--match')
    documentation = actions.add_parser('docs')
    documentation.add_argument('--base', required=True)
    args = parser.parse_args()
    try:
        return tests(args.match) if args.action == 'tests' else docs(args.base)
    except (OSError, ValueError) as error:
        print(f'PVM verification: {error}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('Verification interrupted; no completion claimed.', file=sys.stderr)
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
