[User guide](README.md)

# Install PVM on macOS

Install PVM once for your account. You can then use it from any folder in Terminal without downloading a separate source folder or activating a Python environment.

## Check your Mac

PVM is an alpha tested on Apple Silicon Macs with APFS. Windows is unsupported. Linux has not been validated. Use a separate, backed-up copy when trying your own files.

Open Terminal and check for both tools.

```sh
git --version
uv --version
```

If either command is missing, follow the installation instructions for [Git](https://git-scm.com/install/mac) or [uv](https://docs.astral.sh/uv/getting-started/installation/), then reopen Terminal. Keep Git installed. PVM uses it for local storage. Branches require a recent Git with transactional symbolic reference support. Git 2.54.0 was tested.

## Install and verify

This installs the current `main` branch from GitHub. It can change between installs. You'll need internet access. uv can download a suitable Python interpreter (3.11 or later) and build tools.

```sh
uv tool install --python '>=3.11' 'git+https://github.com/pvm-org/pvm.git@main'
pvm --version
```

Expect a version number followed by a short identifier in parentheses. If Terminal can't find PVM, follow uv's instructions for adding its executable folder to your PATH, reopen Terminal and try again. [Check which copy runs](troubleshooting.md#terminal-cannot-find-pvm-or-runs-an-older-copy) if the result is unexpected.

**Next** — [Record your first snapshot](getting-started.md). You can work offline once installation is complete.

## Update PVM

Back up your projects, including their hidden history, first. Newer features can upgrade a project's storage format. Older versions of PVM may then refuse to open it.

```sh
uv tool install --python '>=3.11' --reinstall --refresh 'git+https://github.com/pvm-org/pvm.git@main'
pvm --version
```

This replaces the installed tool with the latest code on `main`. The identifier can change even when the version number stays the same. Installing an update leaves your project folders alone.

## Uninstall PVM

```sh
uv tool uninstall pvm
```

Your files and their local history remain in place. You can still open the working files in their usual apps. To keep an older version handy without PVM, [copy it out](recovery.md) before uninstalling. Reinstall a compatible version to browse the history again.
