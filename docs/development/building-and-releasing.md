[Development guide](README.md) · [Contributor guide](../../CONTRIBUTING.md)

# Versioning and local builds

## Version designation and metadata changes

Set `project.version` in `pyproject.toml` through one of the following Make targets. Choose the one that matches your intent.

- `make version VERSION=0.2.0a3.dev0` starts a new development series at the requested version.
- `make version BUMP=dev` advances an existing `.devN` version.
- `make version` without arguments compares development and installed versions.

The first two commands use `uv version` to update the declaration, lock and editable metadata. They then show the comparison. Editing source alone changes the implementation fingerprint without changing the application version.

Run `make setup` after manual changes to package metadata, dependencies or entry points. `make check` rejects a stale lock before starting tests. Keep runtime resources under `pvm/` so source and installed contents match.

The build backend range is declared in `pyproject.toml`. uv may need to download a compatible backend. With the interpreter and backend available locally, use `UV_OFFLINE=1 make check` to verify offline.

## Build and review a local candidate

1. Run `make check`. Keep source files stable during the build.
2. Run `make candidate OUT=dist/new-candidate`. Choose a new directory each time. The builder refuses to overwrite an existing bundle.
3. Examine `manifest.json` for the revision, working tree status, package inputs and wheel hash. Keep a final evaluation tied to a committed revision. Compare the hash with the wheel you actually tested.
4. Open `START-HERE.md` in the bundle. Its [source](bundle.md) explains how to check the files and exercise the wheel using separate uv directories. The temporary command is independent of `make install`.

The builder copies the inspected inputs into an isolated folder, builds a wheel and checks its runtime bytes, version and license. The manifest and checksums identify the files you tested. They cannot establish publisher authenticity. Generated bundles under `dist/` are ignored by Git.

## Publication boundary

A local build is for evaluation. No public release workflow is defined here. Follow the [license](../../LICENSE) for any distribution.
