# Cleanroom

2026-12-14 — New cleanroom repo built from the original PVM checkout (pvm-main.zip, sha256 7afc4585b1620c168ec47dc3e9287b9055421d22f85483ce5765d2d72c2fc84d, received 2026-12-14; 506 files, 7.7 MB; no .git in the source archive, so lineage is by zip hash).

Carried over as-is: pvm/ (14 modules), tests/ (25 files), pyproject.toml, uv.lock, Makefile, .gitignore, bin/pvm, scripts/, LICENSE, site/, examples/first_loop.py, docs/brief.md. All copied files verified byte-identical to the source.

Rewritten fresh from current behavior: README.md, docs/design.md, docs/using-pvm.md, docs/candidate-start.md, docs/development.md, docs/storage-and-operations.md, .pm/guidance.md, .pm/baseline.md.

Left behind in the original (retained as archive): docs/exploration-01..44 and evidence files, .pm/records/ (87), experiments/, .pm/work/, docs/ phase closures and publication-decisions, AGENTS.md, .github/, .DS_Store.

Decisions: alongside-first; records stay in the original; fresh git history with the source named in .pm/baseline.md; audience is a new arrival plus public readers.

Correction (2026-12-14): the 29 .py files under experiments/ are carried over as test infrastructure (tests/test_capacity.py imports experiments/capacity/measure.py; tests/test_dev.py copies every experiments/**/*.py into its temp checkouts). The .json/.log evidence files stay behind in the original.
