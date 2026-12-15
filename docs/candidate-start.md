# Install from the repository and record a first snapshot

PVM currently runs in Terminal. Version `0.2.0a2` is an alpha candidate with no packaged public release. This guide installs a snapshot from the PVM GitHub repository. The included LICENSE describes free use and the rights reserved in the software.

In a separate, backed-up folder, you'll record two drafts of a meeting invitation, open the first beside the second, then restore the earlier wording and retrieve the work it replaced.

## Before installing

The tested setup is an Apple Silicon Mac running macOS 27.2 with APFS, Git 2.54.0, uv 0.12.18, and Python 3.12.12. The package requires Python 3.11 or newer. Windows is unsupported, and Linux and other platforms have not been qualified.

You need Terminal, [Git for macOS](https://git-scm.com/install/mac), and [uv](https://docs.astral.sh/uv/getting-started/installation/). Git must support PVM's reference operations, including transactional symbolic references for branching. A successful initialization alone does not qualify all Git operations; use the exercised Git version for this candidate. Install prerequisites through their own instructions, then check:

```sh
uv --version
git --version
```

The install below asks uv for Python 3.12; uv can download it if needed, requiring network access. PVM has no third-party Python runtime dependencies. Working offline requires the interpreter, uv, and a clone of the repository to be available already. Check the actual interpreter version in diagnostics; a newer patch is not automatically qualified. Existing applications remain necessary to open their own document formats.

## Clone and install separately

In a new Terminal session, clone the official repository into a new folder. If you were given an expected commit, check out that exact commit before installing; otherwise this clones the current default branch. The branch can change, so record the commit you install. A commit ID identifies the source revision but is not a signature or proof of publisher authenticity.

```sh
git clone https://github.com/pvm-org/pvm.git "$HOME/pvm-evaluation"
cd "$HOME/pvm-evaluation"
```

If selecting an expected commit, check it out now:

```sh
git checkout EXPECTED_COMMIT
```

Replace `EXPECTED_COMMIT` with the full commit ID you were given. Then record the installed revision and check the clone is clean:

```sh
git rev-parse HEAD
git status --short
```

The status should be empty in a fresh clone.

Keep the evaluation installation separate from any existing PVM. The following variables affect this Terminal session only. If this evaluation directory already contains another installation, inspect it before replacing it; choose a different directory to preserve it.

```sh
export UV_TOOL_DIR="$HOME/.local/share/pvm-evaluation/tools"
export UV_TOOL_BIN_DIR="$HOME/.local/share/pvm-evaluation/bin"
uv tool install --python 3.12 --reinstall --no-cache --link-mode copy "$PWD"
PVM="$UV_TOOL_BIN_DIR/pvm"
"$PVM" --version
"$PVM" --diagnostics
```

uv may warn that this evaluation bin directory is not on PATH. That is expected here: `"$PVM"` runs it directly, without changing your shell profile or replacing another PVM command.

Use `"$PVM"` in this session to select this exact installation. A plain `pvm` may select a different installed or development implementation. Diagnostics must say `context: installed`, with `checkout: null`; check that the application version matches the cloned checkout's `pyproject.toml`. Its `storage_format` reports the newest project format this implementation supports, not the format of every project. Diagnostics for an installed tool do not include the source revision; keep the clone and the commit ID you recorded for identification and replacement. The installed tool is a snapshot, not a live link to the checkout.

## Your first project

Create an ordinary folder with a unique name, outside the repository clone. This example assumes `Community exhibition` and its sibling copy folders do not already exist:

```sh
mkdir "$HOME/Community exhibition"
cd "$HOME/Community exhibition"
"$PVM" init
"$PVM" status
```

In your usual rich-text editor, write a short invitation and save it as `Invitation.rtf` in that folder. Save and close your document before PVM operations. PVM sees saved file contents, not unsaved application buffers. Pause outside editing during recording and whenever PVM changes files; a multi-file application save is not an atomic PVM snapshot.

```sh
"$PVM" status
"$PVM" record --description "First invitation"
"$PVM" name "First invitation" --from main
```

The description helps recognition. The deliberately assigned name identifies that fixed recorded version and commits to retaining it; `main` is the current position of the default branch. Naming is optional. The first name promotes this project's storage format; older implementations may refuse it.

Reopen the working invitation, revise its wording, save and close it, then:

```sh
"$PVM" compare
"$PVM" record --description "Revised invitation"
"$PVM" history
"$PVM" show --from "First invitation"
"$PVM" copy --from "First invitation" --to "../First invitation copy"
```

Open the copied `Invitation.rtf` in the same editor and check the earlier wording and formatting. A copy is a separate ordinary folder without project management data. Its destination must be new, with an existing parent. Copying and inspection leave current work unchanged. Opaque/binary comparisons identify changed files but do not interpret application contents; inspect separate copies in the application when needed.

Make another saved edit to the working invitation, without recording it. Close the document. Preview and restore just that file:

```sh
"$PVM" restore --from "First invitation" --only Invitation.rtf --preview
"$PVM" restore --from "First invitation" --only Invitation.rtf
"$PVM" status
"$PVM" history --all
```

Read the preview before continuing. Restoration preserves displaced covered working contents in a recovery version before changing them; the restored result stays unrecorded and the branch does not advance. Reopen the working invitation to inspect the earlier contents, then close it. Find the recovery created for this restoration in `history --all`; check its purpose, description, and fixed ID. Reports spell commands as `pvm`; in this evaluation session use `"$PVM"` in its place to keep selecting the candidate. Use those commands, or replace `RECOVERY_ID` below with that full identifier:

```sh
"$PVM" show --id RECOVERY_ID
"$PVM" copy --id RECOVERY_ID --to "../Saved working invitation"
```

Open that retrieved invitation and verify the displaced saved edit. This is a separate retrieval, not a rollback. Recoveries remain protected until their particular commitment is deliberately released; no automatic expiry or undo period is promised. `retention --id RECOVERY_ID` explains preservation and availability.

## Help, interrupted work, and limits

```sh
"$PVM" --help
"$PVM" restore --help
"$PVM" status
"$PVM" --diagnostics
```

If Git cannot be found, check `git --version` and its installation/PATH before retrying. If copying refuses an existing destination, choose a new sibling folder; do not delete an earlier copy just to retry.

If an operation refuses or is interrupted, save its output and inspect `status`. Follow the operation-specific continuation instructions; do not delete management files or substitute outside Git writes. Stop, cancel, and continue mean different things. Missing or uncertain protection can require stopping rather than proceeding. If you choose to report a problem, describe the command and outcome without sharing private project contents. Include your intended outcome and whether editing was paused. Diagnostics contain local paths; redact personal names and paths before sharing outside your private contact. No public support service is established yet.

Use a new ordinary folder or an independent copy, not an existing Git repository. Coverage includes supported contents unless explicitly excluded; ambient Git ignore rules are not adopted. Excluded and external dependencies are outside a recorded copy. Inspect coverage before relying on it. Earlier coverage can differ from current coverage; some historical transitions conservatively refuse rather than silently reconcile them.

PVM preserves supported file bytes, paths, empty folders, and executable status. It does not preserve all permissions, ownership, timestamps, extended attributes, Finder metadata, resource forks, or hard-link identity. Retrieved files may have broader permissions than the originals; choose a private destination parent for sensitive work. Symlinks and other unsupported entries can be refused. Application packages and relative assets work only within the saved-content boundary.

Practical measurements separately exercised a 128 MiB file, a 256 MiB collection, 1,500 files, 516 directories, and 80 recorded versions on a 32 GiB host. These are separate tested points, **not a combined capacity limit or guarantee**. Large comparisons can use several times the file size in memory; restoration also needs staging and recovery storage. Changing binary assets can consume substantial space despite Git compression. Keep free space and a separate backup; no universal minimum free-space threshold is established.

Injected I/O failures, process termination and restart, and selected real storage-exhaustion cases were exercised. General media corruption, repair, and system power-loss durability remain unqualified. Preservation commitments, available objects, and occupied disk space are different: ending a commitment does not guarantee immediate deletion or reclaimed space. Residual safeguards are not a general cleanup facility.

## Replace or remove this evaluation installation

Keep the same evaluation variables and `PVM` from the installation section. To return in a **new Terminal session**, restore these selectors without reinstalling (use your chosen directory if it differed):

```sh
export UV_TOOL_DIR="$HOME/.local/share/pvm-evaluation/tools"
export UV_TOOL_BIN_DIR="$HOME/.local/share/pvm-evaluation/bin"
PVM="$UV_TOOL_BIN_DIR/pvm"
"$PVM" --version
cd "$HOME/Community exhibition"
"$PVM" status
```

Set these selectors before replacement or removal; otherwise uv may target another tool installation. Before updating, check the clone:

```sh
cd "$HOME/pvm-evaluation"
git status --short
```

Proceed only if the status is empty. Then update the default branch and reinstall its snapshot:

```sh
git pull --ff-only
git rev-parse HEAD
uv tool install --python 3.12 --reinstall --no-cache --link-mode copy "$PWD"
"$PVM" --diagnostics
```

If the checkout has local changes, stop and inspect them rather than pulling over them. For a pinned revision, check out the intended commit instead of pulling the default branch. Replacement changes the application, not project storage. It does not downgrade promoted projects. An older implementation must refuse a newer unsupported project format. There is no automatic updater, guaranteed application rollback, or project-format downgrade. Keep backups and the installed commit ID; retry a failed install explicitly rather than assuming it completed.

To uninstall only the evaluation tool:

```sh
uv tool uninstall pvm
```

This removes its launcher and tool environment, not your projects, retrieved folders, repository clone, independent backup, or any PVM in another tool directory. Close the Terminal session to discard these temporary variables. Do not remove project management contents as an uninstall step.
