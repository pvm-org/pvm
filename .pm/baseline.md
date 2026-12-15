# Baseline — lineage of this cleanroom repo

## Source

- **Source archive:** `pvm-main.zip`
- **SHA-256:** `7afc4585b1620c168ec47dc3e9287b9055421d22f85483ce5765d2d72c2fc84d`
- **Received:** 2026-12-14
- **Contents:** 506 files, 7.7 MB
- The source archive contained **no `.git` directory**, so lineage is established by the zip hash above, not by a source commit. There is no source revision to name.

## What was carried over as-is

The following were copied byte-identical from the source archive into this repo:

- `pvm/` — 14 modules, the implementation.
- `tests/` — 25 files.
- `pyproject.toml`, `uv.lock`, `Makefile`, `.gitignore`, `bin/pvm`.
- `scripts/` — 3 files (`candidate.py`, `dev.py`, `verify.py`).
- `LICENSE`.
- `site/` — 3 files (`index.html`, `style.css`, `folder.svg`).
- `examples/first_loop.py`.
- `docs/brief.md` — the original brief, carried over as the source document.

The implementation was verified identical by identity: `pvm --version` in this repo reports `pvm 0.2.0a2 (678172a4068b)`, the same implementation fingerprint as the source checkout.

## What was left behind in the original (retained as archive)

The original remains the archive for everything not carried over. None of it was copied; it is referenced here so future readers know where it lives:

- `docs/exploration-01` through `docs/exploration-44`, plus their `*-evidence.md` companions.
- `.pm/records/` — 87 decision records, 2026-12-10 to 2026-12-13.
- `experiments/` — gate logs, journeys, and compatibility checks.
- `.pm/work/` — working notes and phase-closure drafts.
- `docs/` phase closures and `publication-decisions.md`.
- `AGENTS.md`, `.github/`, `.DS_Store`.

## What was written fresh in this repo

- `README.md` — what PVM is now: a working alpha, not an exploration.
- `docs/design.md` — one consolidated design statement distilled from the 87 records; it does not copy them.
- `docs/using-pvm.md`, `docs/candidate-start.md`, `docs/development.md`, `docs/storage-and-operations.md` — rewritten from current behavior (CLI help and code as source of truth).
- `.pm/guidance.md` — short conventions for working in this repo.
- This file, `.pm/baseline.md`.

## The four decisions

1. **Alongside first.** This cleanroom lives next to the original until a replace decision is made. The original is not modified and is not deleted.
2. **Records stay in the original.** The 87 decision records remain in the source archive. This repo's `.pm/records/` starts empty; new decisions are recorded here from now on.
3. **Fresh git history, source named here.** This repo starts with no inherited history. Its lineage is this file and the zip hash above.
4. **Audience is a new arrival plus public readers.** Someone who never saw the original repo should be able to understand this project from this repo alone. That is why the docs are written from current behavior rather than carried over.

## Correction (2026-12-14)

The tests depend on the measurement/experiment helpers under experiments/ — tests/test_capacity.py imports experiments/capacity/measure.py and runs experiments/capacity/worker.py, and tests/test_dev.py copies every experiments/**/*.py file into its temp checkouts (its own comment: "Include their source without duplicating historical reports or fixtures"). So the 29 .py files under experiments/ are carried over as test infrastructure, byte-identical to the source. The .json/.log evidence files under experiments/ stay behind in the original, as do the rest of the process artifacts.
