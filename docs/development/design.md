[Development guide](README.md) · [Contributor guide](../../CONTRIBUTING.md)

# PVM design

This is the one consolidated statement of what PVM is and the decisions that are still live. It distills the design work that produced this alpha. The original decision records (87 files, December 2026) remain in the source archive; this document does not copy them. When a decision here changes, record the change in `.pm/records/` and update this document to match.

## The product in one paragraph

PVM is a local wrapper around Git for ordinary project folders, built for people who do not use version control. A project stays an ordinary folder: files are edited in the usual applications, and PVM adds recorded versions, comparison, parallel lines of development, and protected recovery of displaced work. There are no remote repositories, no hosting, no synchronization, no sharing, and no collaboration. Everything is local, offline, and on one computer.

## Principles

- Keep it simple. Start with what already exists and works — Git supplies the storage, history, and identity; PVM adds presentation, coordination, and guarantees.
- Retain existing terminology, concepts, and behaviors where appropriate. Change only what warrants changing.
- Do not assume nontechnical users need fewer capabilities. Optional power is still correct power.
- Favor accessibility and intuitiveness without unnecessarily sacrificing power or flexibility.
- Never silently lose, overwrite, or reinterpret the user's work. When PVM cannot establish what is safe, it refuses and explains.
- A recorded version is a promise: its contents remain available for inspection and recovery for as long as a retention commitment says so.

## The model

- **Project.** An ordinary folder under PVM management. Management lives in `.git/pvm/` inside the folder; the working files stay where they are.
- **Version.** A recorded state of the project's included files at a point the user chose. Every version has a stable identity (a full identifier shown by `history`); versions with identical contents recorded at different times remain distinct. A version does not imply completion.
- **Branch.** A named line of development within a project. A branch name identifies a continuing line; a version name identifies one fixed state. The default branch is `main`.
- **Name.** An optional, memorable label for one recorded version. A name fixes the version it points to; it does not follow later branch movement. A description is optional explanatory text; descriptions need not be unique and do not establish retention.
- **Recovery.** A recorded capture of working contents that PVM displaced, or of unfinished work deliberately set aside. A recovery never advances a branch. It exists so displaced work can be found and retrieved later.
- **Coverage.** The standing policy for which locations in the project are eligible for recording. Coverage is project-wide and separate from any one recording.
- **Retention.** The set of commitments to keep a recorded version available. Availability (whether the contents can currently be reached) and retention (whether PVM is committed to keeping them) are distinct properties of a version.

## Identity and naming

- Identifier, name, and description are three different things. The identifier is the version's identity; the name is a human reference to it; the description explains it.
- Branch names and version names share one uniqueness scope within a project: each name identifies exactly one thing, either a branch or a recorded version. Several distinct names may identify one version. Different projects may reuse names.
- Name spelling is normalized (Unicode NFC, surrounding spaces trimmed) and compared case-insensitively, so spellings that differ only in case or normalization count as the same name.
- Naming a version establishes a retention commitment for that fixed version. Naming does not record working contents, name an unrecorded merge candidate, or manufacture a first version.
- Renaming a version name preserves the same version identity and its continuous retention. Removing a name ends only that assignment and its reason; the version and all other names remain.
- A name can also be given to a recovery version, which adds a retention reason without advancing development or expanding the recovery's scope.
- The first name assignment promotes the project to format 3; older implementations then refuse the project.

## Recording

- Recording is deliberate and whole by default: `pvm record` captures all current included changes as the next version on the current branch. There is no staging step and no mandatory editor interaction. An optional `--description` explains the version; it does not select contents or assign a name.
- Recording leaves working files unchanged. It re-evaluates scope at capture time; prior inspection does not freeze what gets recorded.
- If there are no included changes, no version is created. A failed capture does not advance development with a reduced result.
- **Selective recording** (`record --only PATH`, repeatable) records the selected changes and inherits everything else from the preceding version. Unselected edits stay unrecorded; an unselected deletion keeps the earlier file in the new version; an unselected new file is absent from it. The combined state need not ever have existed as a working folder.
- Selection lasts for one invocation only. It does not change coverage, and a later bare `record` records all current covered changes.
- An interrupted recording is finished by a bare `pvm record`, which publishes the fixed capture without recapturing later edits.

## Coverage

- By default, all supported ordinary contents in the project are covered, except `.git`. `.gitignore` rules are not adopted; coverage is PVM's own policy.
- `pvm include PATH` and `pvm exclude PATH` set persistent, literal, project-root-relative rules for a location and its descendants, including future contents. The most specific applicable rule wins. An explicit `include` below an excluded folder survives a later parent exclusion; an explicit rule differs from merely inheriting inclusion.
- `pvm coverage --inherit PATH` removes only that location's explicit rule; descendant rules remain, and the inherited result then applies.
- Exclusion prevents future capture. It does not delete working files, erase earlier recorded contents, or authorize overwriting excluded working contents.
- Coverage edits take effect project-wide immediately. They change no working files, branch positions, earlier versions, or retention commitments. Re-inclusion restores eligibility without retrieving or recording anything.
- The first coverage rule promotes the project to format 4.

## Comparison, history, and inspection

- `pvm status` shows the project, current branch, latest recorded version, coverage summary, and included changes. `pvm compare` (bare) compares the latest recorded version with current saved work, showing text differences where supported and a byte-change summary for opaque files.
- `pvm compare --from X --to Y` compares two recorded versions. Both endpoints are required; names or full IDs may be mixed. Recorded comparison never reads working contents or changes project state, and current coverage does not filter either version.
- `pvm history` lists recorded versions on the current branch, including merged history. `pvm history --all` also lists retained development outside the branch and recovery versions.
- `pvm show` inspects a recorded inventory or one recorded file; `pvm copy` retrieves a whole version to a new folder outside the project. A copy is an ordinary folder with no management data and no history. Inspection and copying leave current work unchanged and create no retention commitment.

## Restoration and recovery

- Restoration brings contents from an earlier recorded version into the working folder, while recorded history is preserved. It requires an explicit scope: `--only PATH` (repeatable) or `--all`. `--preview` shows proposed changes and protection requirements without changing anything.
- Before PVM displaces included working contents, it protects the affected state first — usually by capturing it as a recovery version. If protection cannot be established, PVM does not displace the work. Unrelated files stay in place. The restored result stays unrecorded and the branch position is unchanged.
- Restoration is not a rollback: the recovery it creates remains available, and the restored result must be deliberately recorded to become a version.
- Switching branches and preparing a merge use the same protection. Unfinished work is never silently carried, mixed into a result, or replayed later. `switch --leave-work` and `merge --leave-work` retain it as a recovery that the user can find with `history --all` and retrieve deliberately.

## Branches

- Creating a branch (`pvm branch NAME`) enters it at the current recorded position without changing files or recording unfinished work. `--stay` creates without entering. A branch without recordings has no recorded position yet.
- Switching (`pvm switch NAME`) loads the destination branch's recorded state. With unfinished included work, a bare switch stops without changing anything and explains the choices: keep working, record deliberately, or set the work aside with `--leave-work`.
- Returning to a former branch loads its recorded state; it does not replay set-aside work.
- Renaming a branch preserves its recorded position and working files. Removing a branch requires it to be inactive and retains its recorded development, including intermediate versions, under a removal commitment. A reused branch name denotes a new assignment; historical identifiers remain fixed.

## Merging

- A merge has three explicit phases: prepare (`pvm merge NAME`), review and resolve, then complete (`pvm merge --complete`). Preparation never advances either branch, and the source branch is unchanged by the whole operation.
- A conflict is an unresolved decision about the resulting contents that PVM cannot determine automatically. Resolving means deciding the resulting contents. Saving files or removing markers alone does not resolve a conflict; `pvm resolve --only PATH` explicitly accepts the saved result (or `--use source` / `--use receiving` to take one input's whole-file alternative).
- Completion records the whole reviewed result as a new version on the receiving branch, with both input ancestries. If the result matches an existing descendant version, the branch advances to it without a duplicate.
- `pvm merge --cancel` protects saved resolution work first, then restores the receiving branch's starting contents and ends the pending merge. Cancellation never replays set-aside work and never rewrites recorded development.
- An ancestry-satisfied merge is a no-op and leaves current work untouched.

## Retention and release

- Retention reasons are specific and cumulative: membership in retained branch history, attached version names, and recovery or removed-development commitments. Ending one reason leaves the others in force; any remaining commitment prevents removal. A historical reference alone adds no reason.
- `pvm retention` explains, for any version, what is available and every active reason it must remain available. A commitment is not itself proof of availability, and a zero reason count is not cleanup permission.
- Deliberate release (`pvm release --reason REFERENCE --preview`, then without `--preview`) ends exactly one recovery or removed-development commitment. It does not change working files, branches, names, or coverage. After the final commitment ends, contents are eligible for removal — but no immediate deletion, reclaimed space, grace period, or undo is promised. Release is logical commitment removal, not physical cleanup.
- Active branch and name reasons are ended through their own management commands (`branch --remove`, `name --remove`), not through release.
- The first release promotes the project to format 5.

## Storage

- Git supplies the storage: blobs and trees hold exact file bytes, directory structure, empty folders, and executable status; commits hold recorded identity and ancestry; annotated tags bind capture metadata to commits. The object format is SHA-1. Git's own history remains readable with ordinary Git tools, but Git does not understand PVM scope, names, recovery, or retention — those guarantees live in PVM.
- PVM's references live under `refs/pvm/`: `versions/` and `recoveries/` for capture tags, `names/` for fixed names, `removed-branches/` for retained removed development, `merge-candidates/` for a pending merge's candidate, `commitments/` for retention lifetimes, plus `current` and `active` for context. Branches live at `refs/heads/main` and `refs/heads/pvm/<name>`.
- Project state is tracked in `.git/pvm/project.json` (format 1: initial project; 2: branches; 3: fixed names; 4: coverage rules; 5: commitment lifetimes). Capture metadata is format 1 (whole state) or 2 (covered state). A newer format is refused by older implementations rather than silently downgraded.
- Operation state lives in `.git/pvm/` as `record.json`, `restore.json`, `merge.json`, and `branch-rename.json`, with `.git/pvm/lock` coordinating writers. These files carry narrow fixed intent, not a general event history.
- What is preserved: supported file bytes, paths, empty folders, and executable status. What is not: ownership, timestamps, extended attributes, Finder metadata, resource forks, hard-link identity, and permissions beyond the executable bit. Retrieved files may have broader permissions than the originals.
- What is refused rather than silently approximated: symbolic links, special files, unsupported filesystem objects, and folders containing Git management state (PVM never adopts an existing Git repository, and nested projects are not supported).

## Scope and limits

- Local only: one computer, one user, no remotes, no synchronization, no collaboration.
- Only saved contents are recorded. Unsaved application edits, open windows, application undo history, and external assets are outside the promise. Recording while an application is changing files does not establish a consistent application-level snapshot.
- PVM does not promise power-loss durability, repair of corrupted storage, or recovery from maliciously rewritten management state. Keep an independent backup.
- Tested on Apple Silicon Macs with APFS. Windows is unsupported; other platforms are not qualified. Capacity, fidelity, and failure boundaries are as stated in the [storage contracts](storage-and-operations.md); they are tested points, not combined guarantees.

## Deliberately not included

These were considered and are not part of this alpha: comprehensive operation undo, background or automatic recording, history rewriting, reversal of a particular recorded change as its own operation, simultaneous working folders for one project, detailed per-file tracing, and format-aware comparison or merging. Supplementary capabilities (richer comparison, tracing) may follow; the larger departures (undo, background recording, history rewriting) would need specific justification first.
