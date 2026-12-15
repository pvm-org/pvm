[Development guide](README.md) · [Contributor guide](../../CONTRIBUTING.md)

# Where to find the implementation

| Location | Responsibility |
| --- | --- |
| `pyproject.toml`, `uv.lock` | Authoritative version, packaging/runtime declarations, and resolved project environment. |
| `pvm/release.py` | Commitment lifetimes, format-5 transition, conservative scope reconciliation, interrupted release. |
| `pvm/objects.py` | Scoped Git batch reads, bounded raw metadata reuse, streamed payload verification; no mutable-state cache. |
| `pvm/core.py` | Project formats 1–5, unambiguous JSON/capture decoding, shared prepared-record and entry contracts, preservation primitives. |
| `pvm/coverage.py` | Literal active rules, fixed recorded scope, omission composition, working-operation boundaries. |
| `pvm/restoration.py` | Protected working writes, fixed restoration receipt, explicit continue/stop. |
| `pvm/branches.py` | Branch creation/rename/removal, historical removal markers, guarded current rename, protected switching and context handoff. |
| `pvm/merging.py` | Fixed merge inputs, candidate review, conflict acceptance, protected cancellation, explicit completion. |
| `pvm/retention.py` | Read-only preservation evidence, ancestry scopes, availability, pending-operation context. |
| `pvm/comparison.py` | Read-only recorded endpoint observation, fixed-scope selection, consistency checks. |
| `pvm/names.py` | Fixed capture names, shared namespace checks, atomic assignment/rename/removal, named-source resolution. |
| `pvm/cli.py`, `pvm/identity.py` | User-facing commands and examination of the executing implementation. |
| `Makefile`, `scripts/dev.py`, `scripts/verify.py` | Sequential developer journeys, installation ownership/identity, nonempty test selection, conservative documentation-only checking. |
| `tests/` | Preservation tests, identity invariants, and real isolated uv lifecycle scenarios. |
| `examples/first_loop.py` | Reproducible ordinary-project example with optional retained files. |
| `.pm/` | Baseline, guidance, and decision records for this repo. |

Consult the [design](design.md) and the [storage and operation contracts](storage-and-operations.md) when changing those boundaries. Project and capture formats, references, receipt schemas, publication ordering, and continuation boundaries are maintained in the storage map. Branch creation probes Git's transactional symbolic-reference support before enabling branches. `--diagnostics` reports the newest supported project format, not a particular project's marker. An older independent installation does not downgrade a project; use the intended development implementation for supported fixtures.
