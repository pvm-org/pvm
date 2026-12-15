# Working on PVM

For installation and everyday use, see the [user guide](docs/users/README.md).

PVM is source-available under the [PVM Free Use License](LICENSE). You can inspect the source and build an unmodified copy. The development instructions are for maintainers and contributors with permission to modify PVM. Check the license before modifying or distributing code or documentation.

## Prepare a checkout

Install Git, uv and Make on macOS. From a source checkout, run `make dev` to enter a shell using that checkout. Use `exit` to leave. Run `make demo` for a disposable example. Keep project fixtures outside the repository.

## Before making a change

1. Read the [development guide](docs/development/README.md), [project conventions](.pm/guidance.md) and [design decisions](docs/development/design.md).
2. Check the [storage and operation contracts](docs/development/storage-and-operations.md) for changes that affect history or working files.
3. Reproduce the behavior in a disposable folder. Add focused tests and update the relevant [user guides](docs/users/README.md) when behavior changes.
4. Run the [verification steps](docs/development/testing.md) and review the complete diff, including new files.

[Versioning and candidate builds](docs/development/building-and-releasing.md) are separate from development and verification.
