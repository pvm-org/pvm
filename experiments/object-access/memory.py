"""Compare Python allocation for the unchanged blob reader and scoped verification.

Run each mode in a separate process. File construction uses fixed blocks; results
measure Python allocations during verification, not Git's RSS or total capacity.
"""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pvm import core, objects

mode, mib = sys.argv[1], int(sys.argv[2])
with tempfile.TemporaryDirectory(prefix='pvm-object-memory-') as folder:
    root = Path(folder)
    core.init(root)
    path = root/'Cover.bin'
    with path.open('wb') as stream:
        block = bytes(range(256))*4096
        for _ in range(mib): stream.write(block)
    version = core.text(core.git(root, 'hash-object', '-w', '--no-filters', str(path)))
    entries = {'Cover.bin':('100644',version), 'Second copy.bin':('100644',version)}
    tracemalloc.start()
    if mode == 'short':
        for _, identity in entries.values():
            core.read_blob(root, identity)
    elif mode == 'batch':
        with objects.Reader(root) as reader:
            reader.verify_payloads(entries)
    else:
        raise ValueError(mode)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
print(json.dumps({'mode':mode,'payload_mib':mib,'paths':2,'unique_blobs':1,
                  'python_peak_bytes':peak,'python_remaining_bytes':current,
                  'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'fixtures_removed':True}))
