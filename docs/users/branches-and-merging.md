[User guide](README.md) · [Recovery](recovery.md)

# Keep two editions of a project

A branch lets you try a different direction while keeping the original edition available. Both editions use the same working folder. Switching changes the files you see there.

## Try an evening invitation

Start after the [first two snapshots](getting-started.md), with Saturday saved and recorded on `main`. Run `pvm status`. If you have edits you want on `main`, record them before branching. Creating a branch here keeps any unfinished files in place.

```sh
pvm branch "Evening event"
pvm branch
```

You're now on **Evening event**. Add a start time to `Invitation.txt`, save and close it. Record the change and preview a return to the daytime invitation.

```sh
pvm record --description "Later start"
pvm switch main --preview
```

If the listed changes look right, switch back.

```sh
pvm switch main
pvm compare --from main --to "Evening event"
```

Your working invitation is back to Saturday without a time. To work on the evening version again, use `pvm switch "Evening event"`.

## What if I have unfinished edits?

If PVM refuses a switch, you can keep editing or record the work on the current branch. To set it aside when leaving the evening edition, use `pvm switch main --leave-work`. This keeps the edits in a recovery version. Switching back loads the last recording. [Retrieve the unfinished work](recovery.md#recover-the-edit-you-replaced) separately.

## Combine the editions

Start on the branch that should receive the changes, here `main`. Save and close files, then check `pvm status` for unfinished work. To bring in the evening changes, run the following.

```sh
pvm merge "Evening event"
pvm status
pvm compare
```

Check the files in your apps. The evening branch stays available. If PVM reports the changes are already included, you're done.

### If both editions changed the same file

For a conflict, PVM initially leaves your receiving version in place, including a missing file if you removed it. Edit and save the result you want, then run `pvm resolve --only Invitation.txt`. To accept the entire evening file instead, use `pvm resolve --only Invitation.txt --use source`. Use `--use receiving` for the entire original.

Repeat for each conflict. If you change an accepted file again, resolve it again. Some changes to folder structure cannot be combined automatically. Follow the message from PVM.

### Finish or cancel

With a merge pending, review the whole folder. Run `pvm merge --complete` to record the result. If the result already exists on the incoming branch as a later snapshot, PVM can use it directly.

To abandon the merge before completion, run `pvm merge --cancel`. PVM protects saved work on the proposed result and restores the receiving files. Work set aside with `--leave-work` stays in recovery.

## Organize branches

- Start from an earlier snapshot without switching to it using `pvm branch "Friday edition" --from "First draft" --stay`.
- Rename an edition with `pvm branch --rename "Evening event" --to "Dinner"`. Its history stays with it.
- Switch away before removing a branch. Inspect `pvm branch --remove "Dinner" --preview` first. Repeat without `--preview` to remove it.

Removed branch history remains available through `pvm history --all`. Reusing the name starts a separate branch. [Learn why versions remain in storage](storage-and-limitations.md#why-old-versions-stay-available).
