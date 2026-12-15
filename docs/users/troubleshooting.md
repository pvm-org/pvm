[User guide](README.md) · [Command reference](commands.md)

# Troubleshooting

## Terminal cannot find PVM or runs an older copy

```sh
uv tool list
uv tool dir --bin
type -a pvm
```

If uv lists PVM but Terminal cannot find it, follow uv's PATH instructions or run `uv tool update-shell` to let uv adjust your shell configuration. Open a new Terminal. Check `pvm --version` and `pvm --diagnostics`. Look for `"context": "installed"`. If multiple copies appear, check the first result from `type -a pvm` for an alias or another environment. [Reinstall from GitHub](installation.md#update-pvm) if needed.

## I cannot initialize a folder or create a branch

Check `pwd` to see which folder you're in. Initialize an ordinary folder outside any existing Git repository or PVM project. If the folder already belongs to PVM, try `pvm status`. Never delete an existing `.git` folder to force initialization.

If you can initialize a folder but PVM reports missing Git support for branching, check `git --version`. Branches require Git with transactional symbolic reference support. [Update Git](installation.md#check-your-mac) and reopen Terminal. If PVM reports an unsupported project format, use a compatible newer version.

## A file is missing from a snapshot

Save the document. Check `pvm status` and `pvm coverage --only "path/to/file"` using the path from the project root. A selective recording can keep an earlier file or omit a new one. Check `pvm history --all` for other branches and recovery versions. Use `pvm retention --id ID` if history lists a version that won't open.

## An operation stopped or refused to run

Pause editing, keep the message and run `pvm status`. Read the operation state even if no files differ. Status can report a pending operation with a nonzero exit code. Follow the command PVM prints for your case.

| What happened | What to do |
| --- | --- |
| A switch refused unfinished edits before starting | Keep working, record the changes or [set them aside](branches-and-merging.md#what-if-i-have-unfinished-edits). There is nothing to continue. |
| Recording stopped after capturing files | Run `pvm record` with no options. It finishes the saved recording. Review later edits separately. |
| A restore or switch is pending | Use `pvm restore --continue` or `pvm switch --continue` as directed. If offered, `--stop` leaves files as they are. It won't undo changes. A switch in its final stage can only continue. |
| A merge needs decisions | [Resolve conflicts and complete the merge](branches-and-merging.md#if-both-editions-changed-the-same-file). |
| Merge preparation, resolution or cancellation stopped | Use `pvm merge --continue` when prompted. For interrupted completion, repeat `pvm merge --complete` without a new description. |
| An operation finished but cleanup remains | Repeat the exact command PVM prints to finish cleanup. |
| A copy failed | Treat any partial destination as unverified. Retry with a different new destination outside the project, with an existing parent. |
| Storage filled up | Free space elsewhere. Check status before retrying. PVM may already have protected work or replaced files. |

PVM rechecks that it can proceed safely. If it still refuses, keep the full output. Avoid deleting locks, editing hidden files or running Git cleanup commands. Try [copying an available snapshot](recovery.md) to a separate folder before attempting further changes.
