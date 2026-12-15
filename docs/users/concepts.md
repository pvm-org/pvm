[User guide](README.md)

# How PVM remembers a folder

**Working folder** means the folder where you edit your files. After `pvm init`, PVM calls this a project. A project can be as small as one document in a folder.

**Save** in your app to write changes to disk. **Record** in PVM to keep a snapshot you can return to. Saving several times between recordings gives you only the state you record. A snapshot can also include a deletion.

## Three ways to find a snapshot

| What you have | What it means | How to use it |
| --- | --- | --- |
| A description like “Moved to Saturday” | A note you wrote when recording. Notes can repeat. | Find it in `pvm history` and copy the full ID. |
| A name like “First draft” | A label you attach to one snapshot. | `pvm show --from "First draft"` |
| A version ID | The unique identifier PVM prints for a recorded version. | Replace `ID` in `pvm show --id ID`. |

A **branch** tracks a series of snapshots. Its name follows the latest recording on that branch. After the [invitation example](getting-started.md), `pvm show --from main` refers to Saturday. The fixed name `First draft` still means Friday. Branches and fixed names must have different names.

## Which files go into the next snapshot?

**Coverage** sets which files PVM can record across the project. **Selection** limits one command. If you record only a revised budget, the snapshot keeps the previous recorded report alongside it. Changes to the report stay in your working folder. [Choose files to record](everyday-use.md).

## What changes my files?

`status`, `compare`, `history` and `show` let you look. `record` adds history. `copy` writes a separate folder. `restore`, switching branches and preparing a merge can change your working files.

A **recovery version** holds saved work PVM protected before replacing it. Find it with `pvm history --all`. [Learn how to retrieve it](recovery.md).
