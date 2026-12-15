[User guide](README.md) · [Concepts](concepts.md) · [Troubleshooting](troubleshooting.md)

# PVM command reference

Run `pvm --help` for the command list or add `--help` to a command, for example `pvm copy --help`. Use `pvm --version` for the version and implementation identifier. `pvm --diagnostics` prints JSON with the installation, interpreter, Git version and supported storage format. Check for private paths before sharing it.

## Reading the examples

- Replace uppercase words with your values. Quote paths and names containing spaces.
- `PATH` is a literal path from the project root, even inside a subfolder. The destination for `copy` is relative to your current directory or absolute.
- `SOURCE` is a fixed snapshot name or a branch name. Everywhere `--from SOURCE` appears below except in `compare`, you can use `--id ID` instead with the full identifier from history.
- A preview shows the current plan. PVM checks again when you apply it.

## [Start and record](everyday-use.md)

| Command | Purpose and options |
| --- | --- |
| `pvm init` | Initialize the current folder or use `pvm init PATH` for another existing folder. No snapshot is recorded. |
| `pvm status` | Show the project, current branch, latest recording, pending operations and covered changes. |
| `pvm compare` | Compare saved files with the latest snapshot. Repeat `--only PATH` to narrow the comparison. |
| `pvm compare --from SOURCE --to TARGET` | Compare two recorded versions. Replace either endpoint with `--from-id ID` or `--to-id ID`. Supply both endpoints. Accepts repeated `--only PATH`. |
| `pvm record` | Record covered saved changes. Add `--description "NOTE"` or repeated `--only PATH` for selected changes, including deletions. |

## [Choose files](everyday-use.md#leave-files-out-of-future-snapshots)

| Command | Purpose and options |
| --- | --- |
| `pvm coverage` | List project rules. Repeat `--only PATH` to inspect particular locations. |
| `pvm coverage --inherit PATH` | Remove the explicit rule here. More specific rules remain. Add `--preview` to inspect first. |
| `pvm include PATH` | Include a file or folder across branches. Accepts `--preview`. |
| `pvm exclude PATH` | Leave a path out of future captures. Accepts `--preview`. |

## [Find and retrieve versions](recovery.md)

| Command | Purpose and options |
| --- | --- |
| `pvm history` | List current branch history. Add `--all` for other retained history and recovery versions. |
| `pvm name` | List fixed names. Use `pvm name LABEL --from SOURCE` to assign one, including to a recovery by ID. |
| `pvm name --rename OLD --to NEW` | Rename a label. `pvm name --remove LABEL` drops the label. All name changes accept `--preview`. |
| `pvm show --from SOURCE` | Inspect a snapshot. Add `--only PATH` for one file or folder. |
| `pvm copy --from SOURCE --to DESTINATION` | Write the entire snapshot into a new folder outside the project. `--all` is optional. |
| `pvm restore --from SOURCE --only PATH --preview` | Preview changes to working files. Repeat `--only PATH` or replace it with `--all` for the entire project, including removals. Omit `--preview` to apply. |

## [Manage editions](branches-and-merging.md)

| Command | Purpose and options |
| --- | --- |
| `pvm branch` | List branches. `pvm branch NAME` creates and enters one. Use `--from SOURCE` for another starting snapshot in branch history. `--stay` creates without entering. `--leave-work` sets work aside when loading a different snapshot. |
| `pvm branch --rename OLD --to NEW` | Rename a branch. `pvm branch --remove NAME` removes an inactive branch and retains its history. Create, rename and remove accept `--preview`. |
| `pvm switch NAME` | Load that branch. Use `--preview` to check first or `--leave-work` to preserve unfinished edits separately. |
| `pvm merge NAME` | Prepare to bring another branch into the current one. `--leave-work` sets unfinished edits aside. |
| `pvm resolve --only PATH` | Accept your saved resolution. Repeat `--only PATH` for more conflicts. Add `--use source` or `--use receiving` to choose a whole input file or its absence. |
| `pvm merge --complete` | Finish a reviewed merge. Optionally add `--description "NOTE"`. Use `pvm merge --cancel` to abandon a pending merge. |

## [Check preservation](storage-and-limitations.md)

| Command | Purpose and options |
| --- | --- |
| `pvm retention` | Inspect availability and reasons for keeping versions. Choose one of `--from SOURCE`, `--id ID` or `--reason REFERENCE` to focus the report. Add `--storage` for disk figures. |
| `pvm release --reason REFERENCE --preview` | Check the effect of ending protection for a recovery or removed branch. Omitting `--preview` can permanently end access. |

## [Resume interrupted work](troubleshooting.md)

Start with `pvm status`. Use only the continuation it recommends. Retry `pvm record` without options for a pending recording. For a pending restore or switch, use `pvm restore --continue` or `pvm switch --continue`. When available, `--stop` ends the operation with files left in place. For a merge use `pvm merge --continue` or, for a prepared completion, `pvm merge --complete`.
