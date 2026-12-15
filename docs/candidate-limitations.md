# PVM file and storage limits

Use PVM with a new folder or an independent copy, not an existing Git repository. PVM records supported contents unless explicitly excluded; it does not adopt ambient Git ignore rules. Excluded files and external dependencies are not included. Coverage can differ between versions, and some older formats may refuse a transition rather than silently reconcile it.

## Files and metadata

PVM preserves supported file bytes, paths, empty folders, and executable status. It does not preserve every permission, owner, timestamp, extended attribute, Finder detail, resource fork, or hard-link relationship. Retrieved files may have broader permissions than the originals, so use a private destination for sensitive files. Symlinks and other unsupported entries may be refused. Application packages and relative assets work only within the saved-content boundary.

## Capacity and durability

Examples exercised include a 128 MiB file, a 256 MiB collection, 1,500 files, 516 directories, and 80 recorded versions on a 32 GiB host. These are reference points, not a combined capacity limit or guarantee. Large comparisons can use several times the file size in memory; restoration also needs staging and recovery space. Changing binary assets can use substantial disk space. Keep free space and a separate backup; no universal minimum free-space threshold is established.

Injected I/O failures, process termination and restart, and selected storage-exhaustion cases were tested. General media corruption, repair, and power-loss durability have not been qualified.

Preservation commitments, object availability, and disk usage are different: ending a commitment does not guarantee immediate deletion or reclaimed space. Residual safeguards are not a general cleanup facility.
