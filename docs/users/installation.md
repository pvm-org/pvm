[User guide](README.md)

# Install PVM on macOS

Install PVM once for your account, then run `pvm` from any folder in Terminal. You can keep working in the apps you already use.

## Check your Mac

These instructions are for macOS. PVM has been tested on Apple Silicon Macs with APFS. Windows is unsupported. Linux has not been verified.

PVM uses Git to store history locally and uv to install the command. Open Terminal and check that both are available.

```sh
git --version
uv --version
```

If either command is missing, follow the installation instructions for [Git](https://git-scm.com/install/mac) or [uv](https://docs.astral.sh/uv/getting-started/installation/), then reopen Terminal. Keep Git installed after setup. If you use branches, choose a recent Git version such as 2.54.0.

## Install and verify

Connect to the internet and run the commands below. uv installs PVM directly from GitHub and can download Python 3.11 or later and any required build tools.

```sh
uv tool install --python '>=3.11' 'git+https://github.com/pvm-org/pvm.git@main'
pvm --version
```

Expect a version number followed by a short identifier in parentheses. If Terminal can't find PVM, follow uv's instructions for adding its executable folder to your PATH, reopen Terminal and try again. [Check which copy runs](troubleshooting.md#terminal-cannot-find-pvm-or-runs-an-older-copy) if the result is unexpected.

You can now work offline. [Start with your own folder](everyday-use.md) or [follow the invitation example](getting-started.md).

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
