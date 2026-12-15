[User guide](README.md) · [Command reference](commands.md)

# Record and compare your work

## Start with your own files

Choose the folder that holds the files you want to manage. It can already contain documents, spreadsheets, images and subfolders. Use a local folder outside any Git repository or other PVM project. [Check which files PVM keeps and how to back up your history](storage-and-limitations.md).

Open Terminal in that folder. You can type `cd` followed by a space, drag the folder from Finder into Terminal and press Return.

```sh
pvm init
pvm status
pvm coverage
```

Initialize once per project. Before recording, check for hidden files, drafts or exports you want to [leave out](#leave-files-out-of-future-snapshots). Save your files and pause any apps writing to them during each operation.

```sh
pvm record --description "Sent for review"
pvm name "Review copy" --from main
```

The name is optional. It stays with this snapshot as you continue working.

## Review the day's changes

After saving edits, run these from the project folder.

```sh
pvm status
pvm compare
```

Status lists changes since your latest snapshot. Compare shows line changes for supported text. For a spreadsheet or other binary file, PVM can tell you the file changed. [Open a copy](recovery.md) in its usual app to inspect the details.

To keep all covered changes together, run `pvm record --description "Incorporated review notes"`. If you want only some changes, choose them before recording instead.

## Record just the budget

Suppose you finished `Budget.xlsx` but are still editing `Report.docx`. Substitute your own file names in these examples. Paths start at the project folder, even when you're in a subfolder.

```sh
pvm compare --only Budget.xlsx
pvm record --only Budget.xlsx --description "Final figures"
pvm status
```

The new snapshot pairs the finished budget with the last recorded report. Status still shows your report edits. If you've never recorded the report, it stays out of the snapshot. Selecting a folder includes changes below it, including deletions.

Repeat `--only` for several paths. Each command has its own selection. A later `pvm record` without `--only` includes all covered changes. An unchanged selection creates no snapshot.

## Leave files out of future snapshots

For example, exclude an `Exports` folder across all branches, then make one exception for a handout.

```sh
pvm exclude Exports --preview
```

Review the effect first. To apply the rule and keep the handout covered, run these commands.

```sh
pvm exclude Exports
pvm include Exports/Handout.txt
pvm coverage --only Exports
pvm compare
```

The most specific rule wins, including for future files. `pvm coverage --inherit Exports` removes the folder's rule and leaves the handout's rule in place. Use `--preview` to check first.

Exclusion leaves files on disk and earlier history intact. A full recording omits excluded files. Recording only a different path can carry forward an older copy of an excluded file. Selecting the excluded path itself records its omission if previously present. Including a file again makes it eligible for the next recording.

## Compare past snapshots

```sh
pvm history
pvm compare --from "Review copy" --to main
```

Read changes from the first snapshot toward the second. This compares both snapshots as recorded, regardless of today's coverage or unsaved edits. An omitted file may have been excluded. Add `--only Budget.xlsx` to narrow the comparison. For unnamed snapshots, use `--from-id` or `--to-id` with the full ID from history.
