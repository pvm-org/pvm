# Install and start using PVM

PVM runs from Terminal and keeps version history for your files. This guide installs it from GitHub and walks through recording, comparing, copying, and restoring a file.

## Install

You need Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). PVM requires Python 3.11 or newer and has no third-party runtime dependencies. Git stores history locally. PVM supports macOS; Windows is unsupported, and Linux has not been qualified.

Clone the repository's default branch into a new folder. If `$HOME/pvm` already exists, choose another destination:

```sh
git clone https://github.com/pvm-org/pvm.git "$HOME/pvm"
cd "$HOME/pvm"
uv tool install --python '>=3.11' --link-mode copy "$PWD"
pvm --version
pvm --diagnostics
```

If you already installed PVM with uv, use the update steps below instead.

uv may download a compatible Python interpreter and the build backend, so the first install may need network access. If uv reports that its executable directory is not on `PATH`, follow its instructions, open a new Terminal, then check `pvm --version` and `pvm --diagnostics`. Diagnostics should show `context: installed`.

## Try it

Create a new folder for the files you want to manage. Use a new folder, not an existing Git repository:

```sh
mkdir "$HOME/Community exhibition"
cd "$HOME/Community exhibition"
pvm init
```

Create `Invitation.rtf` in your usual editor. Save and close it before running PVM commands; PVM records saved contents, not unsaved changes. Avoid editing files while a PVM operation is running.

Record the first version and give it a name:

```sh
pvm record --description "First invitation"
pvm name "First invitation" --from main
```

The name makes this version easy to find and keeps it protected. `main` is the default branch. Naming also promotes the folder's storage format, so older PVM versions may refuse to work with it.

Edit and save the invitation, then compare and record the revision. Copy the first version to a new sibling folder to inspect it without changing your working copy:

```sh
pvm compare
pvm record --description "Revised invitation"
pvm history
pvm copy --from "First invitation" --to "../First invitation copy"
```

Open the copy in your editor and check the earlier wording. The destination must be new, and its parent folder must exist.

To restore the first wording, make and save another edit, then preview the restore before applying it:

```sh
pvm restore --from "First invitation" --only Invitation.rtf --preview
pvm restore --from "First invitation" --only Invitation.rtf
pvm history --all
```

PVM creates a recovery version before overwriting tracked contents. The restored file remains unrecorded. Find the recovery entry in `history --all`, then use its ID to inspect and retrieve the displaced edit:

```sh
pvm show --id RECOVERY_ID
pvm copy --id RECOVERY_ID --to "../Saved working invitation"
```

Replace `RECOVERY_ID` with the ID shown in history. Open the copy to check the recovered edit. For help, run `pvm --help` or `pvm restore --help`.

If a command refuses or is interrupted, keep its output and run `pvm status`. Follow the command's continuation instructions; don't delete PVM data or edit its Git data directly. For file coverage and storage limits, see [PVM file and storage limits](candidate-limitations.md).

## Update or uninstall

To update the installation from the default branch, first check that the source folder has no local changes:

```sh
cd "$HOME/pvm"
git status --short
```

Proceed only if the status is empty:

```sh
git pull --ff-only
uv tool install --python '>=3.11' --reinstall --link-mode copy "$PWD"
pvm --version
pvm --diagnostics
```

The update changes PVM, not your files or their history. Keep a separate backup; older PVM versions may not support a folder whose storage format has been upgraded.

To uninstall the uv installation:

```sh
uv tool uninstall pvm
```

This removes PVM's launcher and tool environment, not the source folder, your managed folders, or their history.
