# PVM — Project Version Management

PVM is version control for your files and folders. It keeps a history of the versions you record, shows you what changed, handles parallel versions, and makes earlier drafts easy to open side by side with your current files.

You can use PVM for a single document you revise over time, a folder of monthly reports or household records, or a project with dozens of related files. You decide when to record a version. PVM can reuse unchanged files across versions, so you don't need to duplicate the whole folder at every milestone.

Your files stay in their normal folders and open in the apps you already use. Everything stays local. Once installed, PVM works offline without an account, subscription or cloud service.

[Install PVM](#install-on-macos) · [Record your first snapshot](#record-your-first-snapshot) · [Browse the user guide](docs/users/README.md)

## What you can do with PVM

- **[Find and compare drafts.](docs/users/everyday-use.md)** Browse your history by date and description. Give important versions names like “Sent for review” so you can find them again. See what changed since your last recording or compare two earlier versions.
- **[Open an earlier version.](docs/users/recovery.md)** Copy a version into a separate folder and open its files alongside your current work. You can print or share the copy with someone who doesn't use PVM.
- **[Bring back one file.](docs/users/recovery.md#restore-one-file)** Preview what would change before restoring an earlier spreadsheet or document. PVM protects the saved work it replaces so you can retrieve it again.
- **[Maintain parallel versions.](docs/users/branches-and-merging.md)** Give a regional edition, a tailored proposal or a major revision its own line of history, called a branch. Keep the versions separate or review and combine their changes. When edits conflict, you decide what to keep.

## How snapshots work

A **snapshot** records a folder at a point you choose. You can record the whole folder together or just the files that are ready.

Suppose you send a report and its budget for review. You record both files together. A week later, the figures are final but you're still rewriting the report. Record just the budget and the new snapshot pairs the revised figures with the report you sent for review. Your unfinished writing stays in the working folder.

You can also [exclude temporary exports and scratch folders](docs/users/everyday-use.md#leave-files-out-of-future-snapshots) from future snapshots.

## Install on macOS

With [Git](https://git-scm.com/install/mac) and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run these commands in Terminal.

```sh
uv tool install --python '>=3.11' 'git+https://github.com/pvm-org/pvm.git@main'
pvm --version
```

This installs PVM for your account. You can run `pvm` from any folder. [Check requirements, update or uninstall](docs/users/installation.md).

## Record your first snapshot

Open Terminal in the folder you want to manage. Choose an ordinary local folder outside any existing Git repository or PVM project. Save your documents and pause editing while PVM runs.

```sh
pvm init
pvm status
```

Check the file list. PVM includes supported files by default, including hidden files. Exclude anything you want to leave out, then record the folder.

```sh
pvm record --description "First draft"
pvm history
```

After your next edit, save the file and run `pvm compare` to see what changed. For a complete walkthrough, [record two drafts of an invitation and open the first](docs/users/getting-started.md).

## Documentation

[User guide](docs/users/README.md) · [Command reference](docs/users/commands.md) · [Storage and backups](docs/users/storage-and-limitations.md) · [Troubleshooting](docs/users/troubleshooting.md)

For information about the project, see the [free use license](LICENSE) and [contributor guide](CONTRIBUTING.md).
