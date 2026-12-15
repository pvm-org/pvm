# Working with a folder and its history

Start in a separate, backed-up copy of your project folder. Open and save your documents as usual. Run the commands below in Terminal from that folder, with outside editing paused. If you have a candidate bundle, follow the [installation guide](candidate-start.md) first. Where that guide uses `"$PVM"` to select your installation, use it in place of `pvm` below.

## Record a snapshot

Initialize the folder once. Record a snapshot with a note you'll recognize. In this example, the optional name "First draft" identifies the snapshot at the tip of `main`, the default branch.

```sh
pvm init
pvm status
pvm record --description "First complete draft"
pvm name "First draft" --from main
# Edit and save files in your usual applications.
pvm compare
pvm record --description "Corrected dates and revised opening"
```

By default, recording keeps the saved contents of the ordinary files and folders PVM manages. You can record a work in progress as readily as a finished draft. Recording never changes your working files.

## Find and inspect an earlier draft

Run `pvm history` to browse recorded drafts. Each entry shows when it was recorded and any description you supplied. If you named the first draft in the example above, you can ask for it by name:

```sh
pvm show --from "First draft"
pvm copy --from "First draft" --to ../EarlierDraft
```

Open the files in the new `EarlierDraft` folder in their usual applications. Choose a destination outside the project, in a parent folder that exists. Copying leaves your current work in place.

A name stays with the same version as you go on editing. A description helps you recognize a draft in history. To inspect a draft without a name, use the full identifier from history with `pvm show --id ID`. To look inside one file, add `--only "Chapters/Opening.txt"`. Paths start at the project folder.

Use `pvm history --all` if you remember setting work aside or working on another branch. It includes retained alternatives and recovery versions. If a version appears in history but its contents are unavailable, `pvm retention --id ID` shows what PVM can establish about it.

## Bring earlier contents into current work

```sh
pvm restore --from "First draft" --only "Chapters/Opening.txt" --preview
pvm restore --from "First draft" --only "Chapters/Opening.txt"
pvm compare
```

Preview explains what will change. Restoration protects displaced saved work first — it is captured as a recovery version you can retrieve later — and unrelated files stay in place. The result remains unrecorded on the current branch. Review and record it when useful. Use `--all` instead of `--only` only when deliberately restoring the whole earlier project, including earlier absences.

## Choose which files PVM manages

Everything supported and ordinary inside the project except `.git` is covered by default, including incidental editor files; `.gitignore` does not change this. Deliberate exclusions persist across branches:

```sh
pvm coverage
pvm exclude Exports --preview
pvm exclude Exports
pvm include Exports/Handout.txt
pvm coverage --only Exports
pvm compare
pvm record
```

Excluded working files stay in place. The most specific path rule wins, so the handout remains included while its exported siblings are excluded. Future contents at those locations follow the same choices. `coverage --inherit Exports` removes just that explicit rule and preserves the handout's rule. An explicit `include` differs from inheriting inclusion: it survives a later parent exclusion.

Exclusion prevents new capture; it does not erase earlier versions. A selective recording elsewhere inherits earlier recorded contents, even when now excluded; selecting the excluded path records its omission if it had earlier contents. Re-inclusion restores eligibility without retrieving or recording anything.

## Record completed changes while other work is unfinished

```sh
pvm compare --only "Chapters/Opening.txt" --only "Illustrations"
pvm record --only "Chapters/Opening.txt" --only "Illustrations" --description "Opening ready"
pvm status
```

The new version contains those selected saved changes and inherits everything else from the preceding recorded version. An unselected edited or deleted file keeps its earlier contents in the new version; an unselected new file is absent. All current working files remain untouched. A folder selection includes its descendants and recorded deletions.

Selection lasts only for that invocation: comparison saves no selection, and a later bare `record` records all current covered changes. Paths are literal and start at the project folder. An unchanged selection creates no version. On a first recording, only selected contents and necessary parent folders enter the version.

## Compare two chosen recorded drafts

```sh
pvm compare --from "First draft" --to main
pvm compare --from "First draft" --to "Alternative" --only "Chapters"
pvm compare --from-id FIRST_ID --to-id SECOND_ID --only "Cover.pdf"
```

Choose both endpoints using names or explicit full IDs. The output identifies From → To and resolves each choice to a fixed ID. Files present only in To are additions; those present only in From are removals unless To's recorded coverage omitted them. Current inclusion rules do not filter either version. Whole recorded states include inherited contents from selective recordings. Text differences are shown where supported; opaque files get a byte-change summary and copy guidance. Bare `compare` still compares current work.

## Try another direction and return to it

```sh
pvm branch "Short opening"
# Edit and save the alternative.
pvm record --description "Shorter introduction"
pvm switch main
pvm branch
```

Creating a branch enters it without changing files or recording unfinished work. A branch identifies a line of recorded versions, not a separate private working folder. Switching loads the other branch's recorded contents. If work is unrecorded, PVM pauses: record it if it belongs in development, keep working, or explicitly leave it aside:

```sh
pvm switch main --leave-work
pvm history --all
```

`--leave-work` retains unfinished work as a recovery version. Returning to the original branch does **not** automatically replay it. History identifies the recovery's purpose and original branch. Inspect or copy that ID, or deliberately restore selected contents from it. To reuse it without repeatedly copying the ID, assign a name with `pvm name "Unfinished budget" --id RECOVERY_ID`, then inspect, copy, or restore from that name. A name adds its own retention reason; it does not turn recovery into branch development.

## Manage an alternative's lifecycle

```sh
pvm branch --rename "Alternative ending" --to "Essay direction"
pvm switch main
pvm branch --remove "Essay direction"
pvm history --all
pvm branch "Earlier opening" --from "First draft" --stay
```

Rename preserves the recorded position and unfinished files; a current branch stays current under its new name. Removal requires an inactive branch and retains its development, including intermediate versions. `history --all` exposes retained development outside the current branch. A reused branch name denotes a new assignment; historical IDs remain fixed.

`--stay` creates at the chosen recorded state without entering it. Without `--stay`, creation at a different recorded version loads that state using protected switching. Unfinished covered work pauses before creation unless you explicitly use `--leave-work`. Use `--id ID` for a retained development identifier.

## Combine the alternatives you want to keep

From the branch that should receive the result:

```sh
pvm merge "Short opening"
pvm status
pvm compare
# If a file conflicts, edit and save its desired result, then accept that result:
pvm resolve --only "Chapters/Opening.txt"
pvm merge --complete
```

Skip `resolve` when there are no conflicts. Preparation never advances either branch. A conflicted file initially keeps the receiving file or absence. Save a combined result and resolve it, or use `resolve --only PATH --use source` or `--use receiving` to protect current candidate work and choose that entire input alternative. Later edits to an accepted file require acceptance again.

Completion records the whole reviewed result and keeps the source branch available. `merge --cancel` protects candidate work before restoring receiving contents; it does not replay unfinished work set aside earlier.

## Understand why earlier work is still preserved

```sh
pvm retention
pvm retention --from "First draft"
pvm retention --id FULL_VERSION_ID
pvm retention --reason REFERENCE
pvm retention --storage
```

An active branch preserves its tip and ancestry; each version name adds a reason for that fixed state; recoveries and retained removed lines have their own reasons. Inspect a printed reason reference to see its full known scope, including intermediate versions and overlapping reasons. Availability is separate: a commitment can remain while bytes are unavailable, or scope cannot be verified. Damaged evidence remains visible instead of hiding other versions. Missing evidence never proves that there are no other commitments.

Read the selected description or recovery purpose, contents availability, and **ordinary retrieval** line separately. Verified physical contents alone do not establish ordinary retrieval after release or when a capture safeguard is missing. Optional storage figures describe Git's object store, not per-version cost or reclaimable space.

## End a specific preservation commitment

Use `pvm retention` to find a recovery or removed-development reference, then `pvm retention --reason REFERENCE` to inspect its whole scope and overlaps. `pvm release --reason REFERENCE --preview` explains which versions lose their last product reason and which protection must remain. Repeat without `--preview` to end that commitment. Working files stay unchanged; no physical collection or undo period is promised. First execution enables project format 5 and preceding implementations then refuse the project.

## When an operation refuses or is interrupted

Read the operation state as well as its file differences. No differences does not mean a pending operation is finished. Start with `pvm status`; inspection may return a nonzero status while explaining the pending operation.

- A switch refused for unfinished work says nothing changed and no switch is pending. Keep working, record deliberately, or repeat that destination with `--leave-work`. Do not use `--continue` unless a switch actually started.
- An interrupted recording with a fixed capture uses bare `pvm record`. This finishes publication without recapturing later edits.
- An active restore or switch uses its printed `--continue` command. `--stop` leaves current files in place; it is not rollback. Once a switch has applied and verified its files, only `pvm switch --continue` finishes context handoff; stopping is no longer available and continuation does not replay files.
- A merge awaiting decisions needs review and explicit resolution, then `pvm merge --complete`. An interrupted working phase uses `--continue`; a prepared completion retries `--complete` without a new description or recapturing later edits.
- A saved completed, stopped, or cancelled state with remaining cleanup is different from unfinished working changes: repeat the printed command to finish owned cleanup without replaying work.

Continuation advice describes the saved request, not a guarantee that it can finish: PVM rechecks current context and protection. Do not remove management files or guards to bypass a refusal. Earlier recorded contents remain inspectable with `show` or retrievable to a new outside folder with `copy` where available.

If copying fails after creating its destination, that folder is unverified and is left for inspection. Choose a different new destination to retry; PVM will not overwrite or merge into the partial copy. If source validation fails before creation, no destination is created by that attempt.

If storage fills up, pause editing and make space available without deleting PVM management files or protection. Inspect `pvm status`, then follow the saved operation's guidance. A failed attempt may already have preserved a recovery or applied some files; it does not imply rollback.

`pvm --help` summarizes these journeys; `pvm COMMAND --help` gives the particular options. If an operation refuses unsupported contents or changed context, follow its explanation rather than removing management files.
