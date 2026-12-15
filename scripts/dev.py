"""Only project-specific glue: identity comparison and installation ownership guards."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


CHECKOUT = Path(__file__).resolve().parents[1]


def run(*args, capture=False):
    result = subprocess.run(args, cwd=CHECKOUT, text=True, capture_output=capture)
    if result.returncode:
        raise RuntimeError((result.stderr or "").strip() or f"Command failed ({result.returncode}): {' '.join(args)}")
    return result.stdout.strip() if capture else None


def installation():
    root = Path(run("uv", "tool", "dir", capture=True))
    entry = Path(run("uv", "tool", "dir", "--bin", capture=True)) / "pvm"
    executable = root / "pvm" / "bin" / "pvm"
    kind = "absent"
    if os.path.lexists(entry):
        if entry.is_symlink() and entry.resolve() == executable.resolve():
            kind = "uv"
        elif entry.is_symlink() and entry.resolve() == CHECKOUT / "bin" / "pvm":
            kind = "legacy"
        else:
            kind = "foreign"
    return entry, executable, kind


def examine(executable):
    result = subprocess.run([str(executable), "--diagnostics"], cwd=CHECKOUT.parent,
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"Cannot identify {executable}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def compare(detailed=False):
    if not detailed:
        run("uv", "sync")
    entry, executable, kind = installation()
    errors = {}

    def inspect(label, path):
        if not path.exists():
            if path.parent.parent.exists():
                errors[label] = f"Environment exists but its PVM executable is unavailable: {path}"
            return None
        try:
            return examine(path)
        except (OSError, RuntimeError, ValueError) as error:
            errors[label] = str(error)
            return None

    development = inspect("Development", CHECKOUT / ".venv/bin/pvm")
    installed = inspect("Installed", executable)
    print(f"{'':23} {'Development':24} Installed")
    for label, key in (("Application version", "application_version"), ("Implementation", "implementation_short")):
        left = development[key] if development else ("unavailable" if "Development" in errors else "not prepared")
        right = installed[key] if installed else ("unavailable" if "Installed" in errors else "not installed")
        print(f"{label:23} {left:24} {right}")
    if installed and development:
        same = development["implementation"] == installed["implementation"]
        print("Status: " + ("Matching implementation contents" if same else "Different implementation contents"))
    print(f"Tool entry: {entry} ({kind})")
    selected = shutil.which("pvm", path=os.environ.get("PVM_CALLER_PATH", os.environ.get("PATH", "")))
    print(f"PATH selects: {selected or 'no pvm'} (shell aliases/functions are not visible here)")
    if kind == "legacy":
        print("Legacy live link: make install explicitly replaces it with an independent snapshot.")
    if detailed:
        print(json.dumps({"development": development, "installed": installed, "errors": errors}, indent=2))
        print(run("uv", "--version", capture=True))
        print("If your shell disagrees: type -a pvm; rehash, or enter a fresh make dev shell.")
    for label, error in errors.items():
        print(f"{label}: {error}", file=sys.stderr)
    if not development:
        print("Prepare or repair development with make setup; it does not install a tool.")
    return 1 if errors else 0


def install():
    # Read the checkout directly, without requiring an editable development installation.
    sys.path.insert(0, str(CHECKOUT))
    from pvm import identity

    def source_identity():
        version, contract = identity.source_metadata(CHECKOUT / "pyproject.toml")
        return version, identity.fingerprint(CHECKOUT / "pvm", contract)

    entry, executable, kind = installation()
    if kind == "foreign":
        raise RuntimeError(f"Refusing to replace unrelated entry: {entry}. Inspect it or choose UV_TOOL_BIN_DIR.")
    before = source_identity()
    args = ["uv", "tool", "install", "--reinstall", "--no-cache", "--link-mode", "copy", str(CHECKOUT)]
    if kind == "legacy":
        print(f"Replacing this checkout's legacy live link with a uv-owned snapshot: {entry}", flush=True)
        args.append("--force")  # Only the verified link created by our previous DX iteration.
    run(*args)
    info = examine(executable)
    if info["context"] != "installed":
        raise RuntimeError("The resulting tool is not an independent installation; inspect with make doctor.")
    if source_identity() != before or (info["application_version"], info["implementation"]) != before:
        raise RuntimeError("Installed contents and stable source identity differ. No matching snapshot claimed; inspect make doctor.")
    print(f"Installed pvm {info['application_version']} ({info['implementation_short']}) at {entry}")
    print("Development remains separate. Outside make dev, use pvm --diagnostics to check selection.")


def uninstall():
    entry, executable, kind = installation()
    if kind == "foreign":
        raise RuntimeError(f"Refusing removal while an unrelated entry occupies {entry}.")
    if kind == "legacy":
        entry.unlink()
        print(f"Removed this checkout's legacy live link: {entry}")
    if executable.parent.parent.exists():
        run("uv", "tool", "uninstall", "pvm")
    else:
        print("No independent PVM installation to remove.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("version", "doctor", "install", "uninstall"))
    version = parser.add_mutually_exclusive_group()
    version.add_argument("--set")
    version.add_argument("--bump")
    args = parser.parse_args()
    if args.action != "version" and (args.set or args.bump):
        parser.error("Version changes belong to the version operation.")
    try:
        if args.action == "install":
            install()
        elif args.action == "uninstall":
            uninstall()
        else:
            if args.set or args.bump:
                run("uv", "version", *([args.set] if args.set else ["--bump", args.bump]))
            return compare(detailed=args.action == "doctor")
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"PVM development: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted; inspect make doctor and rerun the intended operation. No completion claimed.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
