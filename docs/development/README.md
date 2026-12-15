[Contributor guide](../../CONTRIBUTING.md) · [User guide](../users/README.md)

# Developing PVM

| Goal | Read |
| --- | --- |
| Understand product behavior and scope | [Design decisions](design.md) |
| Find the code for a command | [Implementation map](architecture.md) |
| Review storage, recovery and failure guarantees | [Storage and operations](storage-and-operations.md) |
| Run focused tests or verify a change | [Testing](testing.md) |
| Designate a version or evaluate a wheel | [Versioning and builds](building-and-releasing.md) |

Use Git, uv and Make on macOS. uv can supply Python 3.11 or later and the build backend. Initial setup may need internet access. PVM uses only the standard library at runtime. The tested filesystem is APFS. Windows is unsupported and Linux remains unverified.

## Run PVM from source

From the checkout, start an interactive development shell.

```sh
make dev
```

At the `(pvm-dev)` prompt, try the editable command in an empty temporary folder.

```sh
pvm --version
cd "$(mktemp -d)" && pvm init && pvm status
```

Type `exit` to return to your previous shell. Keep test projects outside the source repository.

Each checkout has its own editable `.venv`. The development shell selects that environment wherever you run `pvm`. Changes to Python code and package resources take effect on the next invocation. After metadata changes, run `make setup` again.

`make dev` skips Bash startup files so aliases and PATH changes won't select another copy. To use your configured shell instead, run `make setup` and `source .venv/bin/activate` from the checkout. Check `type -a pvm` if selection looks wrong. Run `deactivate` when finished. If you move the checkout, recreate its environment because virtual environments store absolute paths.

## Choose a workflow

| Task | Command | Result |
| --- | --- | --- |
| Browse targets | `make` | Show help. |
| Prepare the checkout | `make setup` | Sync the editable environment and lockfile. |
| Exercise the CLI | `make demo` | Verify recording, retrieval, restoration, switching, recovery and conflict resolution in a disposable folder. |
| Inspect the example | `make demo KEEP=1` | Keep the example at the printed path. |
| Run selected tests | `make test TEST=whole_loop` | Match test names. Omit `TEST` for the full suite. |
| Verify a change | `make check` | Check the lock, run all tests including the demo, then check whitespace. |
| Check eligible Markdown changes | `make check-docs BASE=COMMIT` | Compare against a [previously verified commit](testing.md). |
| Evaluate a build | `make candidate OUT=dist/new-candidate` | Build a wheel with provenance, checksums, license and instructions. |
| Compare versions | `make version` | Compare source and installed fingerprints independently of PATH. |
| Change the project version | `make version VERSION=0.2.0a3.dev0` | Update metadata without installing or publishing. |
| Diagnose selection | `make doctor` | Show execution context, tools, fingerprints and PATH. |
| Install this checkout | `make install` | Replace the user-level uv tool with a snapshot of these sources. |
| Remove the tool | `make uninstall` | Keep development environments and projects. |

## Independent installation and removal

`make install` runs `uv tool install --reinstall --no-cache --link-mode copy /absolute/checkout`. It rebuilds even when the version number hasn't changed, then compares the installed fingerprint and version with the checkout. Keep the source still during installation. This target works without a development `.venv`.

The launcher points into uv's tool environment. Editing, moving or deleting the checkout leaves this installation intact. Keep the interpreter available. Run `make install` again to pick up local changes. Use `make uninstall` or, from outside the checkout, `uv tool uninstall pvm`.

To isolate a trial, set both `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`. Inspect their effective locations with `uv tool dir` and `uv tool dir --bin`. If the launcher is missing from PATH, follow uv's shell instructions. Exit the development shell before checking the ordinary installation.

If installation stops or the fingerprints differ, run `make doctor`. Inspect the actual installed state before retrying. `pvm --diagnostics` describes whichever executable your shell selects.

## Before handoff

Run `make check` or the [documentation-only check](testing.md) when applicable. Review the complete diff and new files. Update the active work record with results and limitations. After each commit immediately run plain `git push`. Never force-push. If the push fails, leave the commit intact and report the failure. After success, verify the working tree and remote commit.
