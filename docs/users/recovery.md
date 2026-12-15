[User guide](README.md) · [Troubleshooting](troubleshooting.md)

# Get an earlier file back

Use **copy** to open an old draft alongside today's files. Use **restore** when you want to change the working folder itself. These examples continue the [invitation exercise](getting-started.md) from inside the practice folder.

## Find the version

```sh
pvm history
pvm show --from "First draft"
```

Check the date, description and list of files. For a snapshot without a name, copy its full ID from history and replace `ID` in `pvm show --id ID`. Use the same substitution in `copy` or `restore`, replacing `--from "First draft"` with `--id ID`.

## Open an independent copy

```sh
pvm copy --from "First draft" --to "../Friday copy"
```

Choose a new folder outside the project. Its parent must exist. PVM copies the whole snapshot. Open the file you need in that folder, or share the folder without sharing your history. Choose a private destination for sensitive files.

## Restore one file

Close the document after saving. To try recovering an unrecorded edit, change Saturday to Sunday in the practice folder and save it before the preview.

```sh
pvm restore --from "First draft" --only Invitation.txt --preview
```

Check the path, proposed change and protection plan. Preview leaves files alone. If the plan looks right, run the command again without `--preview`.

```sh
pvm restore --from "First draft" --only Invitation.txt
pvm compare
```

Open the invitation. You should see Friday. The branch still points to Saturday. To keep Friday as a new snapshot, use `pvm record --only Invitation.txt --description "Back to Friday"`.

Repeat `--only` to restore several paths. **Restoring with `--all` can remove files that were absent from the earlier snapshot.** Always preview and inspect the full list first.

## Recover the edit you replaced

Look for the protection ID in the restore output. PVM can reuse an existing snapshot for already recorded files. For the unrecorded Sunday edit, look for a recovery version in `pvm history --all`. Check its purpose and date. Replace `ID` below with the full identifier.

```sh
pvm show --id ID
pvm copy --id ID --to "../Before restore"
```

Open the retrieved file and check its contents. To put that edit back into your working folder, preview `pvm restore --id ID --only Invitation.txt --preview` and repeat without `--preview` if correct.

The same approach works for edits set aside during a branch switch or merge. If an operation stops partway through, [check its status](troubleshooting.md) before starting another one.
