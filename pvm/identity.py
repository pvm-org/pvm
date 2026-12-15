"""Live, scoped implementation identity; no stored fingerprint or Git dependency."""
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import stat
import subprocess
import sys
import tomllib
from urllib.parse import unquote, urlparse


PACKAGE = Path(__file__).resolve().parent
SCHEME = "pvm-implementation-sha256-v1"


class Error(RuntimeError):
    """Identity or packaging state could not be established reliably."""


def source_metadata(path):
    project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
    entries = []
    groups = dict(project.get("entry-points", {}))
    groups["console_scripts"] = project.get("scripts", {})
    groups["gui_scripts"] = project.get("gui-scripts", {})
    for group, values in groups.items():
        entries.extend((group, name, value) for name, value in values.items())
    contract = {"name": project["name"], "requires_python": project["requires-python"],
                "dependencies": sorted(project.get("dependencies", [])), "entry_points": sorted(entries)}
    return project["version"], contract


def runtime_metadata():
    """Check that metadata describes the imported package, not a different installation."""
    source = PACKAGE.parent / "pyproject.toml"
    try:
        dist = metadata.distribution("pvm")
    except metadata.PackageNotFoundError:
        if not source.is_file():
            raise Error("PVM package metadata is missing. Reinstall PVM or run make setup in its checkout.")
        version, contract = source_metadata(source)
        return version, contract, "source (unprepared)", PACKAGE.parent
    url = json.loads(dist.read_text("direct_url.json") or "{}")
    editable = url.get("dir_info", {}).get("editable", False)
    if editable:
        location = Path(unquote(urlparse(url.get("url", "")).path)).resolve()
        if PACKAGE != location / "pvm":
            raise Error("Imported source and editable environment disagree. Enter this checkout with make dev.")
        checkout = location
    else:
        if Path(dist.locate_file("pvm")).resolve() != PACKAGE:
            raise Error("Imported source and installed metadata disagree. Use make dev for this checkout.")
        checkout = None
    contract = {"name": dist.metadata["Name"], "requires_python": dist.metadata["Requires-Python"],
                "dependencies": sorted(dist.requires or []),
                "entry_points": sorted((e.group, e.name, e.value) for e in dist.entry_points)}
    version = dist.version
    if not version or contract["name"] != "pvm" or not contract["requires_python"]:
        raise Error("PVM package metadata is missing or incomplete. Reinstall PVM or run make setup.")
    if checkout and source_metadata(source) != (version, contract):
        raise Error("Packaging metadata changed. Run make setup (uv sync) in this checkout, then retry.")
    return version, contract, "development" if editable else "installed", checkout


def signature(value):
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
            value.st_mtime_ns, value.st_ctime_ns)


def scan(root):
    """Match uv_build's package scope: all files except caches and .DS_Store."""
    files, observations = [], []

    def failed(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=failed, followlinks=False):
        def excluded(name):
            return name in ("__pycache__", ".DS_Store") or name.endswith((".pyc", ".pyo"))

        dirs[:] = sorted(d for d in dirs if not excluded(d))
        for name in dirs:
            path = Path(folder) / name
            if path.is_symlink():
                raise Error(f"Cannot fingerprint a symbolic-link directory: {path}")
        for name in sorted(names):
            if excluded(name):
                continue
            path = Path(folder) / name
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode):
                raise Error(f"Cannot fingerprint a non-ordinary implementation file: {path}")
            with path.open("rb") as stream:
                if signature(os.fstat(stream.fileno())) != signature(before):
                    raise Error("Implementation changed during examination; retry when editing has stopped.")
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                after = os.fstat(stream.fileno())
            if signature(before) != signature(after) or signature(after) != signature(path.lstat()):
                raise Error("Implementation changed during examination; retry when editing has stopped.")
            relative = path.relative_to(root).as_posix()
            files.append((relative, digest))
            observations.append((relative, signature(after)))
    if not files:
        raise Error("Implementation package is missing or empty; no identity claimed.")
    return sorted(files), sorted(observations)


def fingerprint(root, contract):
    first = scan(root)
    if scan(root) != first:
        raise Error("Implementation changed during examination; retry when editing has stopped.")
    scoped = {"contract": contract, "files": first[0]}
    payload = json.dumps(scoped, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(SCHEME.encode() + b"\0" + payload).hexdigest()


def git_output(*args, cwd=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        result = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=5)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def describe():
    try:
        version, contract, context, checkout = runtime_metadata()
        digest = fingerprint(PACKAGE, contract)
        if runtime_metadata() != (version, contract, context, checkout):
            raise Error("Packaging metadata changed during examination; retry after make setup.")
        provenance = {"revision": None, "dirty": None}
        if checkout and git_output("rev-parse", "--show-toplevel", cwd=checkout) == str(checkout):
            provenance["revision"] = git_output("rev-parse", "HEAD", cwd=checkout)
            status = git_output("status", "--porcelain", "--untracked-files=normal", cwd=checkout)
            provenance["dirty"] = bool(status) if status is not None else None
        from .core import STORAGE_FORMAT_VERSION
        return {"application_version": version, "implementation": digest, "implementation_short": digest[:12],
                "identity_scheme": SCHEME, "context": context, "package": str(PACKAGE),
                "checkout": str(checkout) if checkout else None, "python": sys.version.split()[0],
                "interpreter": sys.executable, "platform": platform.platform(),
                "git": git_output("--version"), "source_git": provenance,
                "storage_format": STORAGE_FORMAT_VERSION}
    except (OSError, ValueError, KeyError) as error:
        raise Error(f"Cannot examine implementation identity: {error}") from error
