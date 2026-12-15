[Development guide](README.md) · [Contributor guide](../../CONTRIBUTING.md)

# Testing and verification

## Verify a change

Reproduce the problem in a disposable project. Run `make test TEST=method_name` as you edit. `TEST` accepts a substring or a pattern containing `*`. Empty selections, discovery errors and test failures stop verification.

Before handoff run `make check` from the checkout. It checks the lock, runs the full suite and checks whitespace. It ignores `TEST`, stays sequential under `make -j` and uses the checkout regardless of which PVM your shell selects.

The suite runs the full demo once in `DeveloperTests.test_demo_keeps_disposable_project`. The test checks retrieved files and cleanup using a separate checkout and temporary directory. `VerificationTests` also covers failure and interruption. Run `make demo` for the readable transcript or `uv run python examples/first_loop.py` for JSON. Use `make demo KEEP=1` to keep the example. From that folder, run `make -C /path/to/checkout test` to test the checkout. Delete only the example folder printed by the demo when finished.

## When only Markdown changed

Use `make check-docs BASE=COMMIT` only when you have evidence that `make check` passed on that commit. Replace `COMMIT` with its ID. Otherwise run `make check`. The shorter check trusts the baseline you supply.

Eligible files are `README.md`, `AGENTS.md` and Markdown under `docs/` or `.pm/`. Changes to `CONTRIBUTING.md`, the website, build scripts or any other paths require the full check.

The check considers changes since the baseline, the index, working files and untracked files, including ignored inputs. It skips known generated environments, builds, bytecode caches and Finder metadata when enumerating new files. It always checks tracked changes. Symlinks, executable documents, unresolved entries, hidden index changes and whitespace errors cause failure.

Keep sources stable while checking. Review new files, wording and links manually. The shorter check does not prepare an environment, run examples or certify an installation.

## Focused test groups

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
