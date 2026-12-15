# Developing and installing PVM

Use **uv, Make, and Git**. PVM requires Python 3.11+; uv selects or supplies it. The project uses Python's standard library, unittest, and uv's build backend, with no third-party runtime dependencies. Initial preparation may download an interpreter or build backend. The exercised platform is macOS/APFS; Windows is unsupported and Linux is not yet validated.

## Enter development; use pvm normally

```sh
make dev
pvm --version
cd /path/to/a/disposable/project
pvm status
exit
```

`make dev` synchronizes this checkout's editable `.venv` and enters a child Bash shell. Its `(pvm-dev)` prompt identifies the context; it skips user shell startup files so aliases or PATH rewrites cannot silently select another PVM. It does not modify the invoking shell or install a user-level command. `exit` returns to the original environment, including its installed PVM if present.

The **source checkout**, **selected environment**, and **current project directory** are independent. You can change directories freely inside development. Ordinary changes to package code and resources are live on the next invocation; no rebuilding, relinking, or reinstallation is needed. Multiple checkouts have independent environments. A nested development shell returns to its parent context when exited.

If you prefer your configured shell, use `make setup`, then `source /absolute/path/to/checkout/.venv/bin/activate`; `deactivate` leaves it. Aliases and functions in that shell can override PATH: inspect `type -a pvm` if selection is surprising. Preparation is repeatable. After moving a checkout, recreate its disposable `.venv` with uv; virtual environments contain absolute paths. An independent tool installation survives the move.

## Choose the workflow

| Intention | Command | Result |
| --- | --- | --- |
| Discover workflows | `make` | Short help in the order you tend to need it. |
| Prepare without entering a shell | `make setup` | `uv sync`; creates/updates only the editable project environment and lock. |
| See the ordinary loop | `make demo` | Readable CLI transcript; verified retrieval, restoration, branching, switching, recovery, and conflict resolution/completion; fixtures removed. |
| Experiment manually | `make demo KEEP=1` | Fresh retained example; follow the printed path inside development. |
| Test a change | `make test TEST=whole_loop` | uv prepares this checkout, then runs matching unittest names; an empty selection fails. Omit TEST for all tests. |
| Verify engineering changes | `make check` | Check lock consistency, run all tests including the complete CLI demo once, check working/staged whitespace, stopping on failure. |
| Verify only documentation changes | `make check-docs BASE=<verified-commit>` | Refuse non-documentation changes against an explicitly identified, previously verified baseline; check whitespace without preparing the project environment. |
| Build a local evaluation candidate | `make candidate OUT=dist/new-candidate` | New folder containing one wheel, provenance/identity manifest, license, checksums, and standalone first-use guide; no installation or publication. |
| Compare identities | `make version` | Synchronize development, then compare it with the uv installation, independently of PATH. |
| Designate | `make version VERSION=0.2.0a3.dev0` | Or BUMP=patch; no release or install. |
| Troubleshoot | `make doctor` | Context, tools, identity, and PATH selection. |
| Install or update ordinary PVM | `make install` | Fresh, independent uv tool snapshot of this checkout. |
| Remove install | `make uninstall` | Remove the uv installation; retain development and projects. |

When editing: reproduce in a disposable project, change code, run focused tests, then `make check` and review the diff and new files. `TEST` matches unittest names by substring (or a `*` pattern); zero matches fail with no verification claimed. Discovery errors and test failures also fail. `make check` ignores TEST and keeps its steps sequential even under `make -j`. It never depends on which `pvm` is installed or selected by the parent shell.

The complete CLI demonstration runs once inside `DeveloperTests.test_demo_keeps_disposable_project`. That test uses a separate checkout and TMPDIR, reads its structured report, independently checks retrieved contents and retained placement, and removes the fixture. Small `VerificationTests` separately check temporary-folder, output, and cleanup behavior, including failure and interruption. `make check` reports the verified demonstration command count; use `make demo` when you want the full readable transcript. Do not repeat the demo merely to finish a handoff after a passing gate.

For **only Markdown documentation or guidance**, choose the commit whose complete engineering gate you previously verified and run `make check-docs BASE=<that-commit>`. This explicitly trusts your evidence for BASE; it checks the difference, not whether that earlier gate ran. Do not pick a newer unverified commit merely to make the check pass. Without a known verified baseline, use `make check`.

The documentation check accepts only `README.md`, `AGENTS.md`, and Markdown files under `docs/` or `.pm/`. It examines committed changes since BASE, staged and working changes, and new files, including files hidden by ambient Git ignore rules. Runtime, tests, examples, scripts, Makefile, packaging, diagnostics, and unknown file types require `make check`. Only known generated environments, build outputs, bytecode caches, and Finder metadata are excluded from new-file enumeration; tracked changes are always examined. Symlinks, executable documents, unresolved staged entries, assume-unchanged/skip-worktree flags, and whitespace errors refuse. The check does not synchronize `.venv`, validate links or meaning, or certify an installation. Review the diff, new files, and relative links manually, then commit, immediately push, and verify the remote result. Keep sources stable during verification; neither path is a concurrent-edit snapshot or a substitute for review.

From the example directory, use `make -C /path/to/checkout test` or `check`; these operate on the source checkout while `pvm` operates on the example. Do not initialize the source repository as a PVM project. Retained examples have no implicit reset: delete only the specific folder printed by the demo when finished.

For JSON evidence instead of readable narration, use `uv run python examples/first_loop.py` from the checkout, optionally with `--keep`. Its hashes and observations describe that run, not later edits.

### Focused test groups

| Changing | Start with | Notes |
| --- | --- | --- |
| Working writes, restoration | `make test TEST=RestorationTests` | Protected restoration, receipts, continue/stop. |
| Branch and context changes | `make test TEST=BranchTests` | Branch creation, switching, context handoff. |
| Merge review, resolution, completion | `make test TEST=MergeTests` | Fixed inputs, candidate review, conflict acceptance. |
| Recording scope | `make test TEST=SelectionTests` | Selective recording and inherited contents. |
| Persistent scope | `make test TEST=CoverageTests` | Coverage rules, exceptions, recovery scope. |
| Branch lifecycle | `make test TEST=BranchLifecycleTests` | Rename, removal, retained intermediate retrieval. |
| Recorded comparison | `make test TEST=ComparisonTests` | Read-only endpoint observation. |
| Preservation visibility | `make test TEST=RetentionTests` | Reasons, availability, pending-operation context. |
| Deliberate release | `make test TEST=ReleaseTests` | Commitment lifetimes and format-5 transition. |
| Recording/restoration storage failures | `make test TEST=StorageFailureTests` | Fault injection and survivor retrieval. |
| Naming | `make test TEST=NameTests` | Fixed names, shared namespace, rename/removal. |
| Switching/merge phase failures | `make test TEST=ContextFailureTests` | Receipt/publication failures and restart. |
| Immutable object access | `make test TEST=ObjectTests` | Reader lifetime, streamed verification. |
| Shared contracts | `make test TEST=ContractTests` | Pure validation, malformed evidence, fixed scope. |
| Refusals and continuation | `make test TEST=RefusalTests` | Printed continuations and preserved contents. |

These test groups exercise disposable projects, injected failures, and real killed processes. The complete handoff gate remains `make check`.

## Independent installation and removal

`make install` delegates to `uv tool install --reinstall --no-cache --link-mode copy /absolute/checkout`. It rebuilds from current contents even at the same application version, copies package contents into uv's separate tool environment, and checks the installed version and fingerprint against stable source contents. It does not require or create a development `.venv`. Packaging is part of installation; it is not a recurring source-edit step. Tool locations are uv's conventions; `uv tool dir` and `uv tool dir --bin` show them. `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` can isolate installations for experiments.

The installed command's link points into uv's tool environment, **not into the checkout**. Source edits, branch changes, and moving or deleting the checkout leave that snapshot unchanged. `make install` is the explicit update action. `make uninstall` uses `uv tool uninstall pvm`; without the checkout, use that underlying uv command directly. Removing the tool leaves all PVM-managed project folders intact. The Python interpreter used by the tool still needs to remain available.

uv reports when its bin directory is absent from PATH. Follow that adjustment in your shell or use `uv tool update-shell` deliberately; PVM does not run it automatically. Inside development, `pvm` continues to select development even immediately after installing a snapshot. Exit before checking ordinary shell selection.

Failed or interrupted uv operations report no completion. Inspect `make doctor`, then retry setup or installation after fixing the cause. A final source/installed mismatch is an error; inspect the resulting installed state before relying on it. Do not edit source while explicitly installing or examining an identity.

## Version designation and metadata changes

`pyproject.toml`'s `project.version` is the single authoritative declaration. uv generates package metadata and the corresponding lock entry. There is no source version constant. The current designation is `0.2.0a2`.

```sh
make version BUMP=dev                 # Advance an existing .devN designation.
make version VERSION=0.2.0a3.dev0     # Explicitly begin development toward a later alpha.
```

These use `uv version`, which updates the declaration, lock, and editable metadata, then display the development/installed comparison. A stable designation can be explicit (`VERSION=0.2.0`); it still does not install, commit, tag, or publish anything. Ordinary code edits never bump the application version. The independent content fingerprint distinguishes them automatically.

After manually editing package metadata, dependencies, or entry points, run `make setup` (also done on entering `make dev`). Runtime commands detect disagreement between editable metadata and source declarations and refuse with that instruction. `make test` also synchronizes; `make check` first refuses a stale lock so handoff cannot silently accept it. Direct source and resource edits need none of these extra steps. Runtime resources belong under `pvm/`; packaging and identity parity is exercised by the installation tests.

Python 3.11+ replaces the initial 3.9 minimum to use standard-library TOML parsing. The uv backend is bounded in `pyproject.toml`; newer uv versions may download the compatible backend if it is not bundled. Build tools are not application runtime dependencies. Tests use isolated tool and cache directories; `UV_OFFLINE=1 make check` works when the required interpreter and backend are already available.

## Maintain and hand off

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

Before handoff, run `make check` (or the strictly applicable documentation-only check described above), inspect new files and the full diff, and update the active work record with evidence and limitations. Tests deliberately inject failures; a tested refusal is not itself a suite failure. Reproduce a failing method with `make test TEST=method_name`. Use `make doctor` and `pvm --diagnostics` for context errors; it is intentional that these can report different implementations outside development. After each commit, immediately run plain `git push`; never force-push. Report a failed push and preserve the commit. Verify the working tree and remote commit after success.

## Build and review a local candidate

Run `make check` for consequential changes, then `make candidate OUT=dist/new-candidate` with source editing paused. Use a new output directory on each review; existing candidates are never overwritten. The builder isolates the inspected package inputs, uses uv's existing backend, checks packaged runtime bytes against the source, records provenance, and includes the standalone [first-use guide](candidate-start.md). Keep the final bundle tied to a committed source revision and compare its wheel hash with the exercised artifact. A nonempty Git status is disclosed, not silently presented as a clean commit. Generated bundles stay under ignored `dist/`; no release upload or tag is performed.

The guide exercises a separate uv tool directory and explicit executable, preserving the existing install. `make install` retains its established meaning and does not select that evaluation directory automatically. Artifact hashes identify bytes, not publisher authenticity.
