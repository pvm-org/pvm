[Development guide](README.md) · [Contributor guide](../../CONTRIBUTING.md)

# Current storage and operation contracts

This is the current engineering map for the supported local, PVM-created project boundary. The [design](design.md) states the product decisions; this document states how they are stored and what each operation guarantees.

## Ownership and interpretation layers

| Responsibility | Owner and contract |
| --- | --- |
| Persisted JSON syntax | `core.decode_json` / `read_json` (`pvm/core.py`): reject malformed/truncated data and duplicate fields, including nested duplicates. `read_json` reads a file; `decode_json` accepts supplied bytes or text. Neither grants operation permission. |
| Prepared-record structure | `core.validate_prepared_record`: required `new`, nullable `old`, `seal`, nullable SHA-256 `index_before`; optional canonical `branch` and valid `coverage`. Unknown fields refuse. Legacy absence of branch means main at the execution boundary, not a rewritten receipt. |
| Capture metadata binding | `core.interpret_capture`: pure interpretation of supplied tag bytes against a commit's ID, tree, message, and required kind. `parse_capture` obtains commit data; `sealed_capture` obtains tag data. |
| Recorded entries and scope | `core.capture_entries`: scoped Git batch tree traversal plus agreement between entries and fixed coverage. `core.capture` additionally requires a primary capture reference and checks payload-object presence and type. It is stricter than merely finding loose objects. |
| Payload integrity | `core.read_blob` validates materialized bytes; `core.verify_payloads` uses a fresh `objects.Reader` (`pvm/objects.py`) to stream and deduplicate payload verification within one immutable read pass. Its successful result is not permission to reuse mutable state across a write. |
| Selection and composition | `core.in_scope`, `view`, `desired_contents`: pure operations on supplied entry maps, including structural consistency. `coverage` (`pvm/coverage.py`) owns current policy, fixed-scope composition, omission meaning, and excluded-content obstruction checks. |
| Working-write mechanics | `restoration` (`pvm/restoration.py`): recovery capture, guard/staging, expected-file checks, application, and cleanup. Restore, switch, and merge reuse these mechanics with distinct orchestration. |
| Domain receipt schemas | Restoration's `validate_operation`, `merging.validate_operation`, and `branches.validate_rename` are pure supplied-value checks. Readers obtain persisted values and invoke them. Merge's `validate_work_source` separately checks immutable source-tree binding. |
| Mutable execution permission | Domain entry points keep fresh branch, index, coverage, guard, protection, candidate, and expected-reference checks. A structurally valid receipt or readable object alone authorizes none of these transitions. |
| Diagnostic evidence | `retention.Inventory` (`pvm/retention.py`) interprets its observed receipt bytes, reports uncertainty, and rechecks its observation before returning. It does not reread a receipt halfway through interpretation or mutate evidence to repair it. |

`core` remains a compact shared module rather than a repository/service hierarchy. Branch spelling and reference transactions remain in `branches`. Working guard and staging functions remain with the working-write implementation; moving their names would not simplify their lifecycle.

## Stored representations

| Representation | Meaning and authority |
| --- | --- |
| Git blobs and trees | Exact supported file bytes, executable bit, directory structure, and empty folders. They are content-addressed storage, not independent retention promises. SHA-1 remains the supported Git object format. |
| Git commits | Recorded identity and development ancestry; merges may have two parents. Recovery commits are independent captures and do not advance development. Commit IDs are not commitment-lifetime IDs. |
| Capture tags | `refs/pvm/versions/<commit>` and `refs/pvm/recoveries/<commit>` point to annotated tags binding kind, tree, and scope to the commit. Recovery metadata additionally records source/base, operation, purpose, paths, and optional branch/switch context. These primary references provide technical capture protection. |
| Fixed names | `refs/pvm/names/<UTF-8 hex name>` points to a capture seal. Aliases are independent assignments; target identity does not follow later branch movement. Shared spelling and uniqueness rules remain in `branches`/`names`. |
| Branch context | `refs/heads/main` or `refs/heads/pvm/<UTF-8 hex name>` holds development positions. HEAD and `refs/pvm/active` identify selected context; `refs/pvm/current` and Git's index support outside-movement and staging checks. Their different roles are intentional. |
| Removed development | `refs/pvm/removed-branches/<hex historical name>/<tip>` retains the fixed seal and ancestry context. Historical spelling is not a reassigned branch identity or a reusable release token. |
| Pending merge candidate | `refs/pvm/merge-candidates/<operation>` protects the candidate tree during review and interrupted working changes. It is not recorded development; merge completion separately publishes a captured result. |
| Writer coordination | `.git/pvm/lock` is PVM's advisory writer lock. `.git/index.lock` holds a specific operation's durable token. Shared token spelling and `restore-guard-*` / `restore-stage-*` paths remain unchanged for compatibility. |
| Operation files | `.git/pvm/record.json`, `restore.json`, `merge.json`, `branch-rename.json` carry narrow fixed intent and completion progress. They are not a universal event history, independent capture anchors, or an instruction to recapture current work on retry. |
| Commitment lifetimes | `refs/pvm/commitments/{recovery,removed}/<lifetime>` points to a JSON blob with fixed origin, seal, tip, and complete scope. States are active, ending, ended. Ending includes exact expected refs, released scope, unavailable information, and detached capture evidence. Recreated commitments receive different lifetime identities. |
| Release initialization | `refs/pvm/retention-ready` points to a manifest of initial lifetime IDs. Project format 5 without complete readiness pauses ordinary writers; explicit release continuation completes or rechecks initialization while protection stays up. |

The release implementation (`pvm/release.py`) deliberately keeps lifetime validation distinct from operation-receipt validation. Ended records must remain readable after their commits and tags are physically unavailable. Detached tag text inside a JSON blob does not itself retain the tagged object. Its source, identity, kind, and authorized historical protection are checked without requiring released payloads to survive. Forcing this through ordinary `capture` would incorrectly require current anchors and availability. Release and retention share unambiguous JSON decoding, not a universal validity condition.

## Existing format boundaries

| Layer | Supported meanings |
| --- | --- |
| Project marker `.git/pvm/project.json` | 1 initial whole-folder project; 2 branches; 3 fixed names/shared namespace; 4 literal coverage rules; 5 commitment lifetimes/release. Feature promotion gates incompatible older writers; newer formats are preserved. |
| Capture metadata | 1 whole state; 2 fixed covered state. Format 2 binds coverage through a commit-message trailer and metadata. Present policy never rewrites old scope or IDs. |
| Prepared recording | Unversioned exact known field set with legacy optional branch/coverage fields. Merge completion uses the same base contract but requires its exact branch-bearing field set and agreement with the enclosing merge. |
| Restore/switch receipt | 1 single-context restoration; 2 branch/switch context; 3 fixed active coverage. Only switching permits an applied context-handoff state. |
| Merge receipt | 1 fixed inputs/candidate/decisions/work/completion; 2 adds active and candidate coverage. Nested working capture must agree with the enclosing branch, base, index, and coverage; its schema is still restoration's. |
| Rename receipt / lifetime blob / readiness manifest | Each uses its own format 1 schema. Equal format numbers do not imply interchangeable records or state machines. |

This consolidation introduces no format, migration, stored identity, serialized field, reference naming, or application-version change. Valid preceding receipts remain valid. Duplicate JSON fields, non-integer capture/operation format markers, inconsistent prepared scope, and conflicting nested merge context are uncertain or malformed evidence, not an older supported format.

## Distinct operation boundaries

| Operation | Fixed intent and protection | Publication/completion boundary and retry |
| --- | --- | --- |
| Record | Full recorded state composed before receipt publication; selected recordings inherit unselected prior state. Persist new/old/seal/index and optional context. | `core.finish_record` validates receipt and fixed scope, reads payloads, freshly checks policy/branch/index, conditionally publishes capture + branch/current refs, then reconciles only the index. Retry finishes that captured state without recapturing later working edits. |
| Restore | Fixed source/selection/base/context; original working input protected before changes. Selected writes preserve unrelated and excluded contents. | Active receipt permits guarded apply and verification. Continuation rechecks actual contents and can protect later edits separately. Completed/stopped cleanup cannot be used to replay working changes. No branch advance. |
| Switch / enter earlier branch | Fixed destination/position plus outgoing protection; all working contents planned under current policy and historical scope. | After verified application, persist `applied` **before** index/context handoff. Retry of applied state changes context only and preserves later files. Fresh destination/source checks remain in `branches.handoff`. |
| Merge preparation/resolution/cancel | Fixed receiving/source/ancestor/candidate, explicit decisions and recoveries. Each working phase has its own restoration-shaped capture and desired tree. | Preparing/resolving/cancelling uses guarded working application, with fresh context checks before and after. Review does not record development. Cancel returns receiving contents through protection, not reference rollback. |
| Merge completion | Reviewed whole candidate is captured once; nested prepared-record receipt fixes result, seal, and receiving/index context. | Uses record publication/index reconciliation with the merge guard, source-reference precondition, and two-parent/reuse semantics. Later edits do not replace a prepared completion. Terminal cleanup releases only owned guard/candidate. |
| Current branch rename | Fixed old/new references, tip, and index; validate retained lineage. Protect continuity while Git's HEAD/referent constraints require multiple steps. | Publish new assignment/context while old remains, verify new context, remove old with expected value, persist completed, then owned cleanup. Retry never loads files or records development. Inactive rename remains a direct transaction. |
| Deliberate release | Exact lifetime selected; known scope, continuing reasons, dependencies, and capture evidence reconciled before changes. Pending operations block ordinary release. | Establish readiness/protection, durably publish ending intent, delete only planned protection under expected-ref checks, verify removal, publish ended. Retry honors the same lifetime and expected state; no working/index/branch/coverage change. |

Fresh observations at these boundaries are **intentional repetition**. Neither a pure validator nor a previous successful inspection substitutes for them. Operation state controls which domain transition is permissible; shared low-level functions do not choose a transition. Release is logical commitment removal, not immediate physical deletion, reclaimed-space assurance, or an undo window. Residual capture safeguards outside the chosen release scope remain a known limitation.

## Evidence and support limits

- `tests/test_contracts.py`: pure validation, legacy prepared fields, malformed/duplicate/truncated evidence, fixed-scope refusal before publication, conflicting merge coverage, separate source binding, later policy changes, and observed-byte diagnostic interpretation.
- Record, restoration, switching, merging, branch lifecycle, retention, release, coverage, and immutable-object tests retain fault injection, process-kill, outside-state, missing-object, conditional publication, and survivor-retrieval evidence. The complete gate is `make check`.
- This is not full power-loss or directory-fsync proof, an atomic filesystem snapshot, arbitrary outside-Git interoperability, a maximum-capacity or broader-platform guarantee, or recovery from maliciously rewritten management state. Save and pause editing; unknown outside state refuses within the established boundary. Historical coverage reconciliation, general residual-safeguard cleanup, and broader storage repair remain deferred. Use [testing guidance](testing.md) to test changes to these contracts; do not widen the promise by treating an empty or uncertain observation as proof of safety.

## Refusal and continuation presentation

CLI guidance (`pvm/cli.py`) reads the domain validators to explain saved intent; it neither authorizes mutation nor caches observations for execution. It distinguishes active working writes, applied-switch handoff, fixed record/merge publication, and terminal cleanup. Cleanup presentation recognizes the receipt's own guard/staging residue or merge candidate, not any arbitrary index lock. A readable receipt is not a contents-availability claim. Strict continuation retains fresh context, protection, and ownership checks; malformed evidence supplies no inferred continuation.

## Storage failure and restart evidence

A failed temporary JSON write is not authoritative intent. A failed completion write can leave an active operation despite applied contents; a persisted completed receipt permits cleanup only. A failed replacement can leave the preceding completed receipt authoritative, without starting the new request. Failed switch `applied` persistence leaves active intent; failed `completed` persistence leaves applied intent even if context has advanced. Failed merge `completing` persistence leaves review and decisions intact; after it is persisted, completion uses only the fixed capture. Terminal receipt or owned-cleanup failure does not undo successful publication. These are existing semantics, not a new storage format or generalized lifecycle.

## Bounded resource qualification

Ordinary capture and tree interpretation use the existing scoped batch reader; current references are still freshly observed. Shared payload preflight uses a new reader per validation boundary. Copying continues to validate all source bytes before destination creation, validate materialized bytes again, and read back the result. No successful read pass substitutes for later protection or publication checks.

Tree construction reuses native `mktree` results for identical input only within that call. The local map retains tree-entry bytes, not file payloads, and is discarded on return or failure; native creation and subsequent capture validation remain authoritative. Blob hashing feeds the header and existing payload separately. Selected large-file inspection streams validation before reporting the unchanged summary. Whole-file scanning and materialization and repeated history/reference observations remain resource limits; no persistent cache, format change, or broader support claim follows.

## Saved application contents

Replacement saves are interpreted through the resulting saved paths and bytes, not inode identity. Packages are ordinary directories; dependent assets and application backup files are ordinary covered contents. A complete selected group can be restored coherently after saving and pausing the application, but PVM does not infer application dependencies or provide a live application snapshot. PVM's copying and working-file materialization preserve the executable bit and otherwise use ordinary file permissions; timestamps, extended attributes, and broader filesystem metadata remain outside capture fidelity. Actual metadata-dependent application behavior beyond the tested examples is unqualified.
