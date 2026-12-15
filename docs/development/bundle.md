# Try the PVM wheel in this folder

This is a local evaluation build for macOS. Use a disposable folder. You need Git and uv in Terminal. uv may download Python 3.11 or newer. The included LICENSE covers use of this build.

## Check the files

Open Terminal in the folder containing this guide and the single `.whl` file.

```sh
shasum -a 256 -c SHA256SUMS
```

Stop if any check fails. The checksums detect differences from the supplied list. They do not authenticate the publisher.

## Install just for this trial

Keep this Terminal open. These commands create a private temporary directory and use the bundled wheel. They leave your usual PVM installation and shell search path alone.

```sh
trial=$(mktemp -d) && (
  export UV_TOOL_DIR="$trial/tools" UV_TOOL_BIN_DIR="$trial/bin"
  uv tool install --python '>=3.11' --link-mode copy ./pvm-*.whl
)
PVM="$trial/bin/pvm"
"$PVM" --diagnostics
```

Stop if installation fails. Compare the application version and full implementation fingerprint with `manifest.json`. The context should be `installed`. Use `"$PVM"` throughout this trial so you run this build.

## Retrieve an earlier draft

```sh
mkdir "$trial/Invitation" && cd "$trial/Invitation" && "$PVM" init
```

After initialization succeeds, record a draft, change the day and retrieve the recorded copy.

```sh
printf 'Friday\n' > Invitation.txt
"$PVM" record --description "Original date"
printf 'Saturday\n' > Invitation.txt
"$PVM" compare
"$PVM" copy --from main --to ../Original
cat ../Original/Invitation.txt Invitation.txt
```

You should see Friday followed by Saturday. Only the first date is in history. Keep separate backups of real projects. PVM records saved files and omits external assets and some filesystem metadata.

## Remove the trial installation

In the same Terminal, check that the path below points to the temporary directory from this trial.

```sh
printf '%s\n' "$trial"
```

```sh
UV_TOOL_DIR="${trial:?}/tools" UV_TOOL_BIN_DIR="$trial/bin" uv tool uninstall pvm
cd "$HOME"
```

The example folders remain in the temporary directory until you or the system remove them. Keep the original bundle for later verification.
