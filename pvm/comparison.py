"""Read-only observation of two retained recorded states; no working-folder scan."""
from . import core, coverage, names


def prepare(root, from_name=None, from_id=None, to_name=None, to_id=None, only=None):
    for name, identity in ((from_name, from_id), (to_name, to_id)):
        if (name is None) == (identity is None):
            raise core.Error("Recorded comparison needs exactly one --from or --from-id AND one --to or --to-id. No working endpoint is inferred.")
    # One namespace observation for both endpoints; names are never resolved again.
    rows = names.inventory(root) if from_name is not None or to_name is not None else None
    endpoints, checks = [], []
    for name, identity in ((from_name, from_id), (to_name, to_id)):
        if name is not None:
            identity, references = names.find(root, name, inventory_rows=rows)
            kind = "version name" if references[0][0].startswith(names.PREFIX) else "branch position"
        else:
            identity = core.oid(identity)
            references = [names.retained(root, identity)]
            kind = "explicit ID"
        checks.extend(references)
        entries, description, metadata = core.capture(root, identity)
        endpoints.append({"id": identity, "name": name, "selector_kind": kind, "entries": entries,
                          "description": description, "metadata": metadata})
    paths = core.normalize_paths(only)
    if only:
        # Validate every requested selector before normalization removes overlaps.
        # A broad selector must not conceal another misspelled/unknown selector.
        for supplied in only:
            selected = core.normalize_paths([supplied])
            if selected is None:
                continue
            path = selected[0]
            if not any(path in endpoint["entries"] or
                       not coverage.included(path, endpoint["metadata"].get("coverage", {})) or
                       any(coverage.within(rule, path) for rule in endpoint["metadata"].get("coverage", {}))
                       for endpoint in endpoints):
                raise core.Error("Selected path is absent from both recorded states with no recorded coverage omission: %r. No scope was broadened." % path)
    for endpoint in endpoints:
        endpoint["selected"] = core.view(endpoint["entries"], paths)
        endpoint["scope"] = coverage.compose({}, endpoint["metadata"].get("coverage", {}), paths)
    result = {"endpoints": endpoints, "paths": paths, "namespace": rows, "checks": list(dict.fromkeys(checks))}
    check(root, result)
    return result


def check(root, observation):
    if observation["namespace"] is not None and names.inventory(root) != observation["namespace"]:
        raise core.Error("Recorded endpoint names changed during comparison; retry with stable names or explicit IDs. No complete comparison reported.")
    if any(core.reference(root, ref) != target for ref, target in observation["checks"]):
        raise core.Error("Recorded endpoint or retention references changed during comparison; no complete comparison reported.")


def state(endpoint, path):
    entry = endpoint["selected"].get(path)
    if entry:
        return "folder" if entry[0] == "040000" else "executable file" if entry[0] == "100755" else "file"
    return "absent within recorded coverage" if coverage.included(path, endpoint["metadata"].get("coverage", {})) else "omitted by recorded coverage (no recorded contents)"
