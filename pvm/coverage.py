"""Literal project-wide coverage and fixed scope of recorded states."""
from contextlib import nullcontext
import hashlib
import json
import os
import stat
import unicodedata

from . import core


def path(value):
    if value == ".":
        return value
    value = value.rstrip("/")
    for part in value.split("/"):
        core.valid_name(part)
    return value


def within(name, parent):
    return parent == "." or name == parent or name.startswith(parent + "/")


def validate(rules):
    if not isinstance(rules, dict):
        raise core.Error("Coverage rules are unreadable; no scope inferred.")
    siblings = {}
    for name, choice in rules.items():
        if not isinstance(name, str) or path(name) != name or choice not in ("include", "exclude"):
            raise core.Error("Coverage rules are unreadable; no scope inferred.")
        if name != ".":
            parent = ""
            for part in name.split("/"):
                siblings.setdefault(parent, set()).add(part)
                parent = parent + "/" + part if parent else part
    for names in siblings.values():
        core.check_names(names)
    return rules


def current(root):
    if not (root / ".git").exists():  # Independent retrieved copies have no policy.
        return {}
    marker = core.read_json(root / ".git/pvm/project.json")
    if marker in (core.FORMAT, core.BRANCH_FORMAT, core.NAMED_FORMAT):
        return {}
    if (not isinstance(marker, dict) or set(marker) != {"format", "coverage", "rules"}
            or marker["format"] not in (4, 5) or marker["coverage"] != "path-rules"):
        raise core.Error("Unsupported PVM project format; no changes made.")
    return validate(marker["rules"])


def enabled(root):
    marker = core.read_json(root / ".git/pvm/project.json")
    return isinstance(marker, dict) and marker.get("format") in (4, 5)


def decision(name, rules):
    matches = [p for p in rules if within(name, p)]
    determining = max(matches, key=lambda p: 0 if p == "." else len(p)) if matches else None
    return rules[determining] if determining else "include", determining


def included(name, rules):
    return decision(name, rules)[0] == "include"


def needed(name, rules):
    return included(name, rules) or any(choice == "include" and within(p, name) for p, choice in rules.items())


def check_spelling(name, rules):
    """Reject an alias rather than silently bypassing a rule on a case-insensitive disk."""
    key = lambda s: unicodedata.normalize("NFC", s).casefold()
    parts = name.split("/")
    for rule in rules:
        if rule == ".":
            continue
        prefix = "/".join(rule.split("/")[:len(parts)])
        if key(prefix) == key(name) and prefix != name:
            raise core.Error("Coverage path spelling differs from working contents: %r / %r. Use exact path spelling." % (rule, name))


def presence(root, name):
    if name == ".":
        return "folder"
    folder = root
    parts = name.split("/")
    for number, part in enumerate(parts):
        names = os.listdir(folder)
        check_spelling("/".join(parts[:number + 1]), {"/".join(parts[:number] + [n]): "include" for n in names})
        target = folder / part
        try:
            mode = target.lstat().st_mode
        except FileNotFoundError:
            return "absent (prospective location)"
        kind = "folder" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "symbolic link" if stat.S_ISLNK(mode) else "special object"
        if number == len(parts) - 1:
            return kind
        if kind != "folder":
            return "unreachable below a " + kind
        folder = target


def compact(rules):
    result = {}
    for name in sorted(rules, key=lambda p: (0 if p == "." else p.count("/") + 1, p)):
        if decision(name, result)[0] != rules[name]:
            result[name] = rules[name]
    return result


def project(entries, rules):
    return {p: value for p, value in entries.items()
            if included(p, rules) or (value[0] == "040000" and needed(p, rules))}


def recorded(root, identity):
    return core.capture(root, identity)[2].get("coverage", {}) if identity else {}


def compose(previous, active, paths):
    if paths is None:
        return compact(active)
    result = dict(previous)
    for selected in paths:
        result = {p: v for p, v in result.items() if not within(p, selected)}
        result[selected] = decision(selected, active)[0]
        result.update({p: v for p, v in active.items() if within(p, selected)})
    return compact(result)


def trailer(rules):
    digest = hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()
    return "\n\nPVM-Coverage-SHA256: " + digest


def metadata(root, kind, tree, rules=None):
    value = {"format": 1, "kind": kind, "scope": "whole", "tree": tree}
    if enabled(root):
        value.update(format=2, scope="covered", coverage=compact(current(root) if rules is None else rules))
    return value


def message(description, metadata):
    return (description + (trailer(metadata["coverage"]) if metadata["format"] == 2 else "") + "\n").encode()


def check_fixed(root, operation):
    if "coverage" in operation and current(root) != operation["coverage"]:
        raise core.Error("Coverage changed outside the fixed operation; no automatic capture or working writes. Restore its policy before continuing.")


def idle(root):
    from . import merging, restoration
    merging.require_idle(root)
    operation = restoration.read_operation(root)
    if ((root / ".git/pvm/record.json").exists() or
            (operation and operation["state"] in ("active", "applied")) or (root / ".git/index.lock").exists()):
        raise core.Error("Finish or stop the pending operation before changing coverage. Its capture/protection scope stays fixed.")


def mutate(root, location, choice, preview=False):
    location = path(location)
    with nullcontext() if preview else core.locked(root):
        idle(root)
        core.baseline(root)
        old = current(root)
        observed = presence(root, location)
        new = dict(old)
        if choice is None:
            new.pop(location, None)
        else:
            new[location] = choice
        validate(new)
        if not preview and new != old:
            # Policy and old-reader gate publish in one atomic file replacement.
            core.write_json(root / ".git/pvm/project.json", {"format": max(4, core.read_json(root / ".git/pvm/project.json")["format"]), "coverage": "path-rules", "rules": new})
        return {"path": location, "before": old, "rules": new, "presence": observed, "changed": new != old}


def check_selection(previous, current_entries, rules, paths):
    if paths is not None:
        for name in paths:
            if not included(name, rules) and name not in previous and name not in current_entries:
                raise core.Error("Selected path is excluded with no earlier contents to omit: %r. Include it deliberately before recording." % name)


def check_obstructions(root, current_entries, desired):
    key = lambda name: unicodedata.normalize("NFC", name).casefold()
    for name, _ in core.changes(current_entries, desired):
        before, after = current_entries.get(name), desired.get(name)
        target = root / name
        if before is None and os.path.lexists(target):
            # On a case-insensitive disk this may be a covered spelling that
            # the existing write plan removes before creating its replacement.
            aliases = [old for old in current_entries if old not in desired and key(old) == key(name)]
            if target.is_symlink() or not any(os.path.samefile(root / old, target) for old in aliases):
                raise core.Error("Excluded working contents obstruct the requested state: %r. Nothing outside coverage may be replaced." % name)
        if before and before[0] == "040000" and (after is None or after[0] != "040000"):
            if any(name + "/" + child not in current_entries for child in os.listdir(target)):
                raise core.Error("Excluded working contents require this folder: %r. Include them deliberately or choose a narrower operation." % name)


def desired(root, current_entries, source, paths, known, source_rules):
    rules = current(root)
    selected = core.view(source, paths)
    if project(selected, rules) != selected:
        raise core.Error("Source contains contents outside current coverage. Inspect coverage; deliberately include affected paths and retry, or obtain a separate copy.")
    result = core.desired_contents(current_entries, source, paths, known)
    for name, kind in core.changes(current_entries, result):
        if kind == "removed" and not included(name, source_rules):
            raise core.Error("Source omitted %r through coverage; that is not permission to delete current contents. Use a separate copy or narrower scope; explicit omission removal is deferred." % name)
    check_obstructions(root, current_entries, result)
    return result


def merge_scope(root, versions):
    captures = [core.capture(root, identity) for identity in versions]
    for name in set().union(*(set(entries) for entries, _, _ in captures)):
        if captures[1][0].get(name) == captures[2][0].get(name):
            continue  # Both inputs agree, including a shared omission; current-file checks still apply.
        if any(name not in entries and not included(name, info.get("coverage", {})) for entries, _, info in captures):
            raise core.Error("Merge inputs disagree about coverage at %r; an omission is not a deletion. Coverage reconciliation for this merge is deferred; inspect/copy its inputs." % name)
    rules = [info.get("coverage", {}) for _, _, info in captures[1:]]
    return compact({name: "include" if all(included(name, rule) for rule in rules) else "exclude"
                    for name in set().union(*(set(rule) for rule in rules))})
