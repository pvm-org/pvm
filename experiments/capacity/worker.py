"""Execute the actual source CLI, reporting separate self/child resource high-water marks."""
import json
from pathlib import Path
import resource
import runpy
import sys

ROOT = Path(__file__).resolve().parents[2]
report = Path(sys.argv[1])
sys.argv = [str(ROOT / "bin/pvm"), *sys.argv[2:]]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    own = resource.getrusage(resource.RUSAGE_SELF)
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    factor = 1 if sys.platform == "darwin" else 1024
    report.write_text(json.dumps({
        "pvm_peak_rss_bytes": own.ru_maxrss * factor,
        "child_max_rss_bytes": children.ru_maxrss * factor,
        "pvm_cpu_seconds": own.ru_utime + own.ru_stime,
        "children_cpu_seconds": children.ru_utime + children.ru_stime,
        "rss_units": "bytes; children is largest child high-water, not simultaneous sum",
    }) + "\n")
