# PVM — Project Version Management

PVM keeps a local history of your files and folders. Record a snapshot when you reach a milestone, compare drafts, or open an earlier copy alongside today's work. Keep using the same folders and applications.

Suppose you're revising a report and its budget. Record both before sending them for review. When the figures are final, record just the budget. That snapshot pairs the new figures with the report you sent. Your unfinished edits stay in your working folder.

## Install on macOS

This is an **alpha**. Try it in a new folder or an independent, backed-up copy. PVM works locally for one person and records files only when you ask. Keep a separate backup.

With [Git](https://git-scm.com/install/mac) and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run these commands in Terminal.

```sh
uv tool install --python '>=3.11' 'git+https://github.com/pvm-org/pvm.git@main'
pvm --version
```

This installs the current GitHub version for your account. You can run `pvm` from any folder. [Check prerequisites, update or uninstall](docs/users/installation.md).

## Record your first snapshot

[Follow the invitation example](docs/users/getting-started.md) to record two invitations and retrieve the first one. If you already have an independent copy of an ordinary folder, open Terminal there. Avoid existing Git repositories and nested projects. Save your files and pause editing.

```sh
pvm init
pvm status
```

Check the file list. PVM includes supported files by default, including hidden files. [Exclude anything private or temporary](docs/users/everyday-use.md#leave-files-out-of-future-snapshots) before recording.

```sh
pvm record --description "First draft"
pvm history
```

## Work with your history

- [Compare and record changes](docs/users/everyday-use.md) to a whole folder or selected files.
- [Retrieve an earlier draft or restore one file](docs/users/recovery.md) without losing track of what it replaced.
- [Keep parallel editions](docs/users/branches-and-merging.md) and review changes before combining them.
- [Understand storage and limits](docs/users/storage-and-limitations.md), including what to back up.

[All user guides](docs/users/README.md) · [Command reference](docs/users/commands.md) · [Troubleshooting](docs/users/troubleshooting.md)

## Project information

PVM works offline after installation. No account or subscription is required. See the [free use license](LICENSE) for terms and the [contributor guide](CONTRIBUTING.md) for development and testing.
