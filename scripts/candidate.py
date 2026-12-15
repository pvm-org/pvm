"""Build a local wheel and review bundle; never install, tag or publish it."""
import argparse
from email.parser import BytesParser
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pvm import identity
from pvm.core import STORAGE_FORMAT_VERSION


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inputs():
    files, _ = identity.scan(ROOT / 'pvm')
    result = {'pvm/' + name: value for name, value in files}
    for name in ('LICENSE', 'pyproject.toml', 'uv.lock', 'scripts/candidate.py', 'docs/development/bundle.md'):
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Candidate input must be an ordinary file: {name}')
        result[name] = digest(path)
    return dict(sorted(result.items()))


def build(destination):
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError(f'Destination already exists; choose a new candidate folder: {destination}')
    before = inputs()
    version, contract = identity.source_metadata(ROOT / 'pyproject.toml')
    implementation = identity.fingerprint(ROOT / 'pvm', contract)
    provenance = {key: identity.git_output(*args, cwd=ROOT) for key, args in (
        ('revision', ('rev-parse', 'HEAD')), ('status', ('status', '--porcelain')))}
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Build only the inspected inputs in an isolated source snapshot. An incomplete
    # bundle is never published at the requested destination.
    with tempfile.TemporaryDirectory(prefix='.pvm-candidate-', dir=destination.parent) as temp:
        staging = Path(temp)
        source, bundle = staging / 'source', staging / 'bundle'
        source.mkdir()
        bundle.mkdir()
        for name in before:
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
            if digest(target) != before[name]:
                raise ValueError('Source changed while preparing the candidate; retry with editing paused.')
        subprocess.run(['uv', 'build', '--wheel', '--no-sources', '--no-create-gitignore',
                        '--out-dir', str(bundle), str(source)], check=True)
        wheels = list(bundle.glob('*.whl'))
        if len(wheels) != 1:
            raise ValueError('Expected exactly one wheel; no candidate published.')
        wheel = wheels[0]
        with zipfile.ZipFile(wheel) as archive:
            packaged = {name: hashlib.sha256(archive.read(name)).hexdigest()
                        for name in archive.namelist() if name.startswith('pvm/') and not name.endswith('/')}
            if packaged != {key: value for key, value in before.items() if key.startswith('pvm/')}:
                raise ValueError('Wheel and source implementation differ; no candidate published.')
            metadata = [name for name in archive.namelist() if name.endswith('.dist-info/METADATA')]
            if len(metadata) != 1 or BytesParser().parsebytes(archive.read(metadata[0]))['Version'] != version:
                raise ValueError('Wheel version disagrees with source; no candidate published.')
            license_member = metadata[0].removesuffix('METADATA') + 'licenses/LICENSE'
            if archive.read(license_member) != (source / 'LICENSE').read_bytes():
                raise ValueError('Packaged license differs from source.')
        shutil.copyfile(source / 'LICENSE', bundle / 'LICENSE')
        shutil.copyfile(source / 'docs/development/bundle.md', bundle / 'START-HERE.md')
        manifest = {'designation': 'local evaluation candidate; not a published release',
                    'application_version': version, 'implementation': implementation,
                    'identity_scheme': identity.SCHEME, 'storage_format': STORAGE_FORMAT_VERSION,
                    'source_git': provenance, 'source_inputs': before,
                    'builder': subprocess.check_output(['uv', '--version'], text=True).strip(),
                    'wheel': {'file': wheel.name, 'sha256': digest(wheel), 'bytes': wheel.stat().st_size}}
        (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        (bundle / 'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(bundle.iterdir())))
        if inputs() != before:
            raise ValueError('Source changed while building the candidate; retry with editing paused.')
        # Refuse a concurrently created destination as well, including an empty one.
        destination.mkdir()
        try:
            bundle.replace(destination)
        except BaseException:
            destination.rmdir()
            raise
    print(f'Local candidate: {destination}\nVersion: {version}\nImplementation: {implementation}')
    print(f'Wheel SHA-256: {manifest["wheel"]["sha256"]}\nRead START-HERE.md; nothing installed or published.')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--to', type=Path, required=True, help='New output folder; never overwrite an existing bundle.')
    args = parser.parse_args()
    try:
        build(args.to)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Candidate build failed: {error}\n')


if __name__ == '__main__':
    main()
