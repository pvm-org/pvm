# Guidance

Conventions for working in this repo. Propose a change here rather than working around it.

## Start here

- Read `README.md`, `docs/development/design.md`, and `docs/development/README.md` before changing behavior.
- The design document is the one consolidated statement of live decisions. The decision records in `.pm/records/` are the history behind it; update both when a decision changes, and never rewrite an existing record beyond typos.
- The original archive (see `.pm/baseline.md`) is reference only. Do not edit it; do not copy its exploration or work files into this repo.

## Work

- Work from a file in `.pm/work/`. Its Goal and Plan must fit the owner's agreed scope; an explicit implementation request authorizes routine reversible engineering within it. Keep the next step and dated handoff current.
- Before stopping, add a dated line to Notes saying where things stand.
- Use `make` for workflow discovery, `make dev` for a live development shell, `make test TEST=substring` while editing, and `make check` before handoff. Never substitute a PATH-selected installed PVM for the intended development implementation.
- For documentation/guidance-only handoffs, `make check-docs BASE=<previously-verified-commit>` is permitted under the strict boundary in `docs/development/testing.md`. The caller must have evidence that BASE passed the complete gate. If it refuses or no verified baseline is known, use `make check`. Review wording, new files, and relative links in either case.
- Installation is explicit (`make install`), independent, and does not designate a version or release. Use `make version VERSION=...` or `BUMP=...` for deliberate application versions; there is one declaration in `pyproject.toml`. Inspect identity with `pvm --diagnostics` and compare with `make version`. Keep runtime components under `pvm/` and maintain packaged/source identity parity.

## Records

- Do not edit `.pm/baseline.md` except to correct a factual error about lineage, and say so when you do.
- Do not change an existing record beyond typos. A superseded decision gets a new record that names what it supersedes; `docs/development/design.md` is then updated to match.
- Records are dated and named by topic: `YYYY-MM-DD-topic.md`.

## Git

- After every commit, immediately run plain `git push`. Never force-push; leave a failed push's commit intact and report it.
- Commit messages describe the change, not the exploration that led to it.
