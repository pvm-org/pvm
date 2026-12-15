[User guide](README.md) · [Recovery](recovery.md)

# What PVM keeps and what to back up

PVM stores history in a hidden `.git` folder inside your project. Losing that folder can mean losing your history. Keep a separate backup of the entire project, including hidden files, while editing and PVM operations are paused. Verify that your backup includes the hidden folder. A folder retrieved with `pvm copy` contains only one version.

## Before choosing a folder

Choose a new or existing local folder. PVM manages one working folder for one person on one computer. It provides no remote backup or synchronization. Choose a folder outside existing Git repositories and other PVM projects. Nested projects are unsupported. Leave the hidden `.git` folder intact and let PVM manage it.

| PVM can keep | What to check yourself |
| --- | --- |
| Saved file contents and paths | Save documents first. Unsaved edits, undo history and open windows stay in the app. |
| Ordinary files and folders, including empty folders | Symbolic links and special files can stop an operation. External assets and linked files outside the folder stay outside the snapshot. |
| The executable setting | Ownership, other permissions, timestamps, Finder details, extended attributes, resource forks and hard-link relationships may be lost. Retrieved files may allow wider access. |
| Supported contents of an application package | Close the app before recording. Test a retrieved copy in the app and check linked assets before relying on it. |

PVM includes supported hidden files by default. Git ignore rules have no effect. [Exclude sensitive files](everyday-use.md#leave-files-out-of-future-snapshots) before recording. Later exclusions leave earlier snapshots intact.

## How much space will I need?

History can reuse unchanged contents. Repeated edits to large binary files can still take substantial space. Comparisons may need several times a file's size in memory. Restoring needs room for temporary files and recovery. Independent copies also need space.

Run `pvm retention --storage` for Git's storage figures. These measure stored data, so they cannot tell you how much space one version costs or how much you could reclaim. There is no guaranteed capacity or minimum free-space figure. Test a representative copy of large projects first.

## Why old versions stay available

An active branch keeps its recorded history. A fixed name protects the snapshot it points to. PVM also keeps recovery versions and the history of removed branches. Several reasons may protect the same snapshot.

Run `pvm retention` to list those reasons. For one version, use `pvm retention --id ID` with its full ID. Check **Contents availability** and **Ordinary retrieval**. A listed name or reason alone cannot prove you can still open a file. If PVM reports missing or damaged data, preserve the folder and check your independent backup.

## End protection for a recovery or removed branch

**You may lose access permanently.** Copy out anything you need first. This operation has no guaranteed undo period. It does not promise immediate deletion, secure erasure or more free space.

1. Run `pvm retention`. Find the recovery or removed branch and copy its full reason reference. A reason reference differs from a snapshot ID.
2. Replace `REFERENCE` in `pvm retention --reason REFERENCE`. Review every affected version. A removed branch can include many intermediate snapshots.
3. Run `pvm release --reason REFERENCE --preview`. Check which versions would lose their last protection.
4. Only if you accept that result, run `pvm release --reason REFERENCE`.

Other reasons continue to apply. Manage active branches and fixed names separately with `branch` and `name`. Release leaves working files alone.

## Compatibility and failures

Using branches, names, coverage rules or release can upgrade the project format. An older PVM may refuse the folder afterward, even if you undo a choice. Keep a backup before upgrading. PVM cannot guarantee recovery from power loss or damaged storage. [If an operation stops, inspect its status](troubleshooting.md).
