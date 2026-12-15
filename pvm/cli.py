"""Command-line interface for PVM."""
import argparse
import difflib
import json
import shlex
from pathlib import Path
import sys

from . import branches, comparison, core, coverage, identity as implementation, merging, names, restoration, retention, release


class IdentityAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        info = implementation.describe()
        if option_string == "--diagnostics":
            print(json.dumps(info, indent=2))
        else:
            print(f"pvm {info['application_version']} ({info['implementation_short']})")
        parser.exit()


def quoted(value):
    return json.dumps(str(value), ensure_ascii=False)


def visible(value):
    return "".join(c if c in "\n\t" or c.isprintable() else "\\u%04x" % ord(c) for c in value)


def parser():
    result = argparse.ArgumentParser(
        prog="pvm", description="Version control for your files and folders. Record snapshots, compare drafts and retrieve earlier versions locally.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Everyday use:
  Begin in an existing project folder: init -> status -> record.
  Save files in your usual applications, then status -> compare -> record.
  Record selected completed work: compare --only PATH -> record --only PATH.
  Set ongoing coverage: coverage -> exclude PATH or include PATH -> compare.
  Find earlier work: history -> show --id ID or copy --id ID --to NEW_FOLDER.
  Compare recorded states: compare --from "First draft" --to main [--only PATH].
  Understand preservation: retention -> retention --id ID or --reason REFERENCE.
  Remember a version: name "First draft" --from main; show --from "First draft".
  Try another direction: branch NAME -> edit and record -> switch main.
  Find set-aside work: history --all -> show --id ID -> copy or selected restore.
  Combine recorded work: merge NAME -> review/resolve -> merge --complete.

Paths selected with --only are relative to the project folder, even from a subfolder.
Coverage includes supported contents by default; exclusions are deliberate. Inspect preservation with retention; preview deliberate release with release --reason REFERENCE --preview.""")
    result.add_argument("--version", action=IdentityAction, nargs=0, help="Show application version and live implementation fingerprint.")
    result.add_argument("--diagnostics", action=IdentityAction, nargs=0, help="Show full identity and execution context as JSON.")
    commands = result.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Manage an existing ordinary folder without recording its contents.",
                               description="Begin managing saved files in an existing project folder. Files stay in place; nothing is recorded yet.",
                               epilog="Next: pvm status shows what would be included. Use include/exclude for deliberate coverage choices, then pvm record to preserve progress.")
    init.add_argument("path", nargs="?", default=".")
    commands.add_parser("status", help="Inspect current whole-project work without changing it.")
    compare = commands.add_parser("compare", help="Compare current work by default, or two explicitly chosen recorded states.",
                                  epilog="Recorded mode requires both endpoints. Names select fixed version names or branch positions; IDs are explicit. Recorded comparison never reads working contents or changes project state.")
    for side in ("from", "to"):
        endpoint = compare.add_mutually_exclusive_group()
        endpoint.add_argument("--" + side, dest=side + "_name", help="Recorded-version name or branch position for the " + side + " endpoint.")
        endpoint.add_argument("--" + side + "-id", help="Full recorded development/recovery ID for the " + side + " endpoint.")
    compare.add_argument("--only", action="append", help="Literal root-relative file/folder; repeat for more. Recorded mode inspects either endpoint's paths; current-work mode previews selected recording (or inspects a pending operation).")
    record = commands.add_parser("record", help="Record saved contents (all by default); keep working files unchanged.",
                                epilog="A complete version inherits unselected contents from the preceding version. Selection lasts for this invocation only; coverage is unchanged. During an interrupted recording, retry bare record.")
    record.add_argument("--description", default="", help="Optional description, not a version name.")
    record.add_argument("--only", action="append", help="Record changes to this literal project-root-relative file/folder, including deletions; repeat for more paths.")
    policy = commands.add_parser("coverage", help="Inspect project-wide coverage and its recording consequences; never capture file bytes.")
    action = policy.add_mutually_exclusive_group()
    action.add_argument("--only", action="append", help="Explain a literal root-relative location; repeat for more.")
    action.add_argument("--inherit", metavar="PATH", help="Remove only this location's explicit choice; keep descendant exceptions.")
    policy.add_argument("--preview", action="store_true", help="Preview --inherit without changing policy.")
    for command in ("include", "exclude"):
        policy = commands.add_parser(command, help=command.capitalize() + " a location and descendants persistently; preserve more specific choices.",
                                     epilog="Literal root-relative paths, including prospective locations. No working files, earlier versions, or retention are changed. Coverage edits pause during pending operations.")
        policy.add_argument("path", help="Required location; use . deliberately for the project root.")
        policy.add_argument("--preview", action="store_true", help="Inspect the proposed policy without changes or reservation.")
    history = commands.add_parser("history", help="List recorded development on the current branch; --all includes other retained work.",
                                  description="Find recorded versions on the current branch, including merged history. Inspection leaves working files unchanged.",
                                  epilog="Use pvm history --all to find set-aside work or development outside this branch. Inspect with pvm show --id ID; retrieve separately with pvm copy --id ID --to NEW_FOLDER. Use pvm name to list fixed version names.")
    history.add_argument("--all", action="store_true", help="Also list retained development outside this branch and recovery versions; include known ended commitments.")
    retained = commands.add_parser("retention", help="Inspect preservation reasons, scope, and verified availability without changes.",
                                   epilog="Inspection is read-only. Explicit release acts on recovery/removed commitments only. Missing evidence never proves that no other commitments exist.")
    focus = retained.add_mutually_exclusive_group()
    focus.add_argument("--id", help="Inspect reasons and availability for a full version ID, including damaged versions.")
    focus.add_argument("--from", dest="source_name", help="Inspect an observed version name or branch position.")
    focus.add_argument("--reason", help="Inspect the full scope of one reason reference printed by retention.")
    retained.add_argument("--storage", action="store_true", help="Also report Git's local object-store measurements; not reclaimable space.")
    ending = commands.add_parser("release", help="Deliberately end one recovery or removed-development commitment.",
                                 epilog="Ending the final commitment removes ordinary retrieval when its capture protection is no longer required. No working changes, garbage collection, reclaimed space, or undo period. First release enables project format 5; older implementations refuse it.")
    ending.add_argument("--reason", required=True, help="Complete commitment reference from retention; never a version ID or branch name.")
    ending.add_argument("--preview", action="store_true", help="Inspect full effects without changes or reservation; execution rechecks.")
    show = commands.add_parser("show", help="Inspect a recorded inventory or selected file/folder.")
    source = show.add_mutually_exclusive_group(required=True)
    source.add_argument("--id", help="Full identifier from history.")
    source.add_argument("--from", dest="source_name", help="Recorded-version name or branch; resolved once to a fixed version.")
    show.add_argument("--only", help="One literal project-root-relative recorded path.")
    copy = commands.add_parser("copy", help="Retrieve a whole version to a new folder outside the project.")
    source = copy.add_mutually_exclusive_group(required=True)
    source.add_argument("--id", help="Full identifier from history.")
    source.add_argument("--from", dest="source_name", help="Recorded-version name or branch; resolved once to a fixed version.")
    copy.add_argument("--all", action="store_true", help="Copy the whole version (the default; accepted for explicit scope).")
    copy.add_argument("--to", required=True, help="New destination; existing parent required. Relative to your current directory.")
    restore = commands.add_parser("restore", help="Bring earlier contents into working files, protecting displaced work first.",
                                  epilog="Choose --only PATH (repeat for more) or --all explicitly. Start with --preview to inspect effects without changes. Result stays unrecorded; branch position is unchanged. To recover set-aside work, find its ID with pvm history --all, inspect with pvm show --id ID, then restore --id ID --only PATH. Pause editing during restoration.")
    action = restore.add_mutually_exclusive_group(required=True)
    action.add_argument("--id", help="Full source identifier, including a recovery version.")
    action.add_argument("--from", dest="source_name", help="Recorded-version name or branch; continuation keeps the resolved identifier.")
    action.add_argument("--continue", dest="continue_restore", action="store_true", help="Continue the fixed pending restore, protecting later edits before displacement.")
    action.add_argument("--stop", action="store_true", help="End a pending restore, leaving current files and all protection in place; no rollback.")
    scope = restore.add_mutually_exclusive_group()
    scope.add_argument("--all", action="store_true", help="Set the whole working project to the source state, including absences.")
    scope.add_argument("--only", action="append", help="Literal project-root-relative file/folder; repeat to select more paths.")
    restore.add_argument("--preview", action="store_true", help="Inspect effects and protection requirements without writing or reserving them.")
    branch = commands.add_parser("branch", help="List, create, rename, or remove a line of recorded development.",
                                 epilog="Removal retains recorded development. Current-branch removal requires switching away first. Pending operations block lifecycle edits.")
    action = branch.add_mutually_exclusive_group()
    action.add_argument("name", nargs="?", help="Create a branch; default source is the current recorded version.")
    action.add_argument("--rename", metavar="OLD", help="Rename an existing branch without changing its position or working files.")
    action.add_argument("--remove", metavar="NAME", help="Remove an inactive branch; retain its recorded history.")
    branch.add_argument("--to", help="New branch name for --rename.")
    source = branch.add_mutually_exclusive_group()
    source.add_argument("--id", help="Start from a full recorded-development identifier.")
    source.add_argument("--from", dest="source_name", help="Start from a version name or a branch's recorded position.")
    disposition = branch.add_mutually_exclusive_group()
    disposition.add_argument("--stay", action="store_true", help="Create without entering; working contents and current branch stay unchanged.")
    disposition.add_argument("--leave-work", action="store_true", help="Protect unfinished covered work before entering an explicit different starting version.")
    branch.add_argument("--preview", action="store_true", help="Inspect a creation, rename, or removal without changes or reservation.")
    switch = commands.add_parser("switch", help="Enter an existing branch's recorded state with explicit protection of unfinished work.",
                                 epilog="No automatic carrying or replay of unfinished work. After --leave-work, use pvm history --all to find the recovery, then show/copy or deliberately restore its contents by ID. Pause editing while switching.")
    action = switch.add_mutually_exclusive_group(required=True)
    action.add_argument("name", nargs="?", help="Existing branch name, as shown by branch.")
    action.add_argument("--continue", dest="continue_switch", action="store_true", help="Finish the fixed pending switch; protect later edits before renewed displacement.")
    action.add_argument("--stop", action="store_true", help="Stop before context handoff, leaving current files and all protection; no rollback.")
    switch.add_argument("--leave-work", action="store_true", help="Retain unfinished work for recovery, then load the destination's recorded state.")
    switch.add_argument("--preview", action="store_true", help="Show destination, effects, and unfinished-work blockers without mutation.")
    merge = commands.add_parser("merge", help="Prepare recorded development from one branch; review before explicit completion.",
                                epilog="One shared base; no rename inference or structural conflict resolution. Save and pause writers during operations.")
    action = merge.add_mutually_exclusive_group(required=True)
    action.add_argument("name", nargs="?", help="Existing source branch; the current branch receives its recorded development.")
    action.add_argument("--complete", action="store_true", help="Record the whole reviewed result after explicit conflict resolution.")
    action.add_argument("--cancel", action="store_true", help="Protect candidate work and restore the receiving recorded contents; do not replay set-aside work.")
    action.add_argument("--continue", dest="continue_merge", action="store_true", help="Resume a fixed interrupted preparation, resolution, or cancellation; never implicitly complete.")
    merge.add_argument("--leave-work", action="store_true", help="Retain unfinished work for recovery before preparing the recorded-input merge.")
    merge.add_argument("--description", default="", help="Optional description for a new completed merge version; use with --complete.")
    resolve = commands.add_parser("resolve", help="Explicitly accept saved results for conflicted files; later changes require renewed acceptance.")
    resolve.add_argument("--only", action="append", required=True, help="Literal root-relative conflicted file; repeat for independent files. Deliberate absence is supported.")
    resolve.add_argument("--use", choices=("source", "receiving"), help="Protect displaced candidate work, apply the fixed input's whole-file alternative, then accept it.")
    name = commands.add_parser("name", help="List or manage fixed names for recorded versions; never record working contents.",
                               epilog="The first name requires project format 3 or newer. Older PVM versions may no longer open the folder. Removing a name leaves other names and branch history intact.")
    action = name.add_mutually_exclusive_group()
    action.add_argument("label", nargs="?", help="Assign this name to exactly one --id or --from source.")
    action.add_argument("--rename", metavar="OLD", help="Rename one version name, preserving its fixed identity.")
    action.add_argument("--remove", metavar="NAME", help="Remove only this label; retain the version and all other names.")
    source = name.add_mutually_exclusive_group()
    source.add_argument("--id", help="Full recorded version identifier, including a recovery version.")
    source.add_argument("--from", dest="source_name", help="An existing version name or branch position to name.")
    name.add_argument("--to", help="New name for --rename; names share uniqueness with branches.")
    name.add_argument("--preview", action="store_true", help="Check and describe an assignment/rename/removal without changes or reservation.")
    return result


def selected(entries, path):
    if not path:
        return entries
    if path.startswith("/") or any(p in ("", ".", "..") for p in path.rstrip("/").split("/")):
        raise core.Error("Use a literal project-root-relative path without . or .. components.")
    path = path.rstrip("/")
    if path not in entries:
        raise core.Error("That path is absent from this recorded version: " + quoted(path)
                         + ". --only paths start at the project folder, even from a subfolder; use show --id ID to list recorded paths.")
    return {p: v for p, v in entries.items() if p == path or p.startswith(path + "/")}


TEXT_LIMIT = 512 * 1024


def printable_text(data):
    if len(data) > TEXT_LIMIT or b"\0" in data:
        return None
    try:
        return visible(data.decode("utf-8"))
    except UnicodeError:
        return None


def byte_difference(old_bytes, new_bytes, old_label, new_label):
    """One bounded UTF-8 presentation for working and recorded comparisons."""
    if old_bytes == new_bytes:
        return ["  File bytes unchanged."], False
    old_text, new_text = printable_text(old_bytes), printable_text(new_bytes)
    if old_text is None or new_text is None:
        return ["  Byte difference; internal comparison unavailable for this format/size."], True
    lines = []
    for line in difflib.unified_diff(old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
                                     fromfile=old_label, tofile=new_label):
        lines.append(line[:-1] if line.endswith("\n") else line)
        if not line.endswith("\n"):
            lines.append("  (preceding line has no final newline)")
    return lines or ["  Byte difference; escaped text views are identical. Use copies for exact bytes."], False


def recorded_comparison(root, args):
    observed = comparison.prepare(root, args.from_name, args.from_id, args.to_name, args.to_id, args.only)
    before, after = observed["endpoints"]
    lines = ["Recorded comparison: From -> To", "Scope: " + scope_text(observed["paths"]),
             "Complete recorded states, including inherited contents; current work and current coverage are not inputs."]
    for side, endpoint in (("From", before), ("To", after)):
        source = quoted(endpoint["name"]) if endpoint["name"] is not None else endpoint["id"]
        lines += [side + ": " + source + " (" + endpoint["selector_kind"] + ") -> " + endpoint["id"],
                  "  Kind: " + endpoint["metadata"]["kind"] + "; description: " + quoted(endpoint["description"]),
                  "  Fixed recorded coverage in this comparison: include by default"]
        lines += ["    " + choice + " " + quoted(path) for path, choice in sorted(endpoint["scope"].items())]
        if endpoint["scope"]:
            lines.append("    Most specific location wins; included exceptions keep their parent containers.")
    if observed["paths"]:
        for path in observed["paths"]:
            lines += ["Selection " + quoted(path) + ": From " + comparison.state(before, path) + "; To " + comparison.state(after, path)]
    differences = core.changes(before["selected"], after["selected"])
    opaque = False
    for path, kind in differences:
        old, new = before["selected"].get(path), after["selected"].get(path)
        old_omitted = old is None and not coverage.included(path, before["metadata"].get("coverage", {}))
        new_omitted = new is None and not coverage.included(path, after["metadata"].get("coverage", {}))
        label = "omitted in To by recorded coverage" if new_omitted else "present in To; omitted in From by recorded coverage" if old_omitted else kind
        lines += [label + " " + quoted(path),
                  "  From: " + comparison.state(before, path) + "; To: " + comparison.state(after, path)]
        if old_omitted or new_omitted:
            lines.append("  Omission is not an empty file or evidence of a working-file deletion; no byte comparison across that omission.")
            continue
        old_file = old if old and old[0] != "040000" else None
        new_file = new if new and new[0] != "040000" else None
        if old_file is None and new_file is None:
            continue
        old_bytes = core.read_blob(root, old_file[1]) if old_file else b""
        new_bytes = core.read_blob(root, new_file[1]) if new_file else b""
        if not old_bytes and not new_bytes and (old_file is None or new_file is None):
            lines.append("  Empty file (0 bytes).")
        else:
            detail, is_opaque = byte_difference(old_bytes, new_bytes, "From/" + quoted(path), "To/" + quoted(path))
            lines.extend(detail)
            opaque |= is_opaque
        if old_file and new_file and old[0] != new[0]:
            lines.append("  Executable status changed: " + ("yes" if old[0] == "100755" else "no") + " -> " + ("yes" if new[0] == "100755" else "no"))
    scope_changed = before["scope"] != after["scope"]
    if scope_changed:
        lines.append("Recorded coverage differs within the comparison scope; see the fixed choices above. Equal file inventories do not erase that difference.")
    if not differences:
        lines.append("No content, executable-status, or folder differences within this scope." if scope_changed else
                     "No differences in recorded contents, executable status, folders, or coverage within this scope.")
    if opaque:
        lines += ["For application-level inspection, copy either fixed version to its own new folder:",
                  "  pvm copy --id " + before["id"] + " --to NEW_FROM_FOLDER",
                  "  pvm copy --id " + after["id"] + " --to NEW_TO_FOLDER"]
    lines.append("Endpoint comparison only; no intervening history analysis or merge-readiness claim. No working files, branch positions, coverage, pending operations, or retention changed.")
    comparison.check(root, observed)
    print("\n".join(lines))


PRESERVATION_LABELS = {"branch": "Active branch history", "name": "Fixed version name",
                       "recovery": "Recovery retention", "removed": "Retained after branch removal"}


def preservation_context(value):
    metadata = value["metadata"]
    return RECOVERY_PURPOSES[metadata["purpose"]] if metadata and metadata["kind"] == "recovery" else quoted(value["description"]) if value["description"] else "Description unavailable"


def retrieval_guidance(value):
    # A diagnostic interpretation can come from names or detached release evidence.
    # Do not turn physical availability into ordinary retrieval or project health.
    if not value["anchors"]:
        return "Ordinary retrieval: blocked; capture safeguard not observed, even if physical contents verify."
    if value["availability"] == "unavailable":
        return "Ordinary retrieval: blocked; required recorded contents are unavailable."
    if value["availability"] != "available" or value["issues"]:
        return "Ordinary retrieval: not established; recorded evidence is incomplete or uncertain."
    return "Ordinary retrieval: capture and contents verified in this observation; show/copy recheck on use."


def reason_context(reason):
    return PRESERVATION_LABELS[reason["kind"]] + ": " + quoted(reason["label"])


def retention_command(root, args):
    observed = retention.Inventory(root, args.id)
    identity = observed.select_name(args.source_name) if args.source_name is not None else args.id
    reason = None
    if args.reason is not None:
        reason = next((r for r in observed.reasons if r["id"] == args.reason), None)
        if reason is None and args.reason not in observed.ended and args.reason not in observed.pending_releases:
            raise core.Error("No such reason in the observed evidence. It may have changed or be missing; this does not establish release. Inspect retention again.")
    lines = ["Retention — observed preservation evidence (read-only)"]
    labels = PRESERVATION_LABELS

    def reason_lines(item, full=False):
        values = [observed.versions[v]["availability"] for v in item["scope"]]
        state = "unmet: recorded contents unavailable" if "unavailable" in values else "not fully verified" if item["issues"] or "unknown" in values else "available within observed scope"
        context = preservation_context(observed.versions[item["version"]]) if item["version"] in observed.versions else None
        lines.append(reason_context(item) + (" — " + context if context and not full else ""))
        if full:
            lines.append("  Commitment reference: " + item["id"])
        lines.append("  Contents availability: " + state + "; scope: " + ("tip and complete development ancestry" if item["ancestry"] else "one recorded state")
                     + " (" + str(len(item["scope"])) + " known IDs" + ("; incomplete evidence" if item["issues"] else "") + ").")
        if full:
            lines.append("  Fixed target: " + (item["version"] or "unknown"))
        if full and context:
            lines.append("  " + context)
        if not full:
            lines.append("  Inspect full scope: " + shlex.join(["pvm", "retention", "--reason", item["id"]]))
        if full and item["id"] in observed.records:
            lines.append("  Lifetime: active; this reference will remain ended after release, even if an equivalent commitment is recreated.")
        if full and item["kind"] == "removed":
            lines.append("  Origin: historical branch spelling, not a live alias. The commitment preserves the fixed tip and its complete development ancestry.")
        if full and item["kind"] == "recovery" and observed.versions[item["version"]]["metadata"]:
            metadata = observed.versions[item["version"]]["metadata"]
            lines.append("  Origin: " + RECOVERY_PURPOSES[metadata["purpose"]] + "; operation " + metadata["operation"])
            lines.append("  Historical branch: " + quoted(branches.display(metadata.get("branch", core.MAIN))) + "; requested scope: " + scope_text(metadata["paths"]))
            lines.append("  Preserves the full covered capture; request scope is not capture scope. Recorded source/base references add no separate promise.")
        lines.extend("  Evidence problem: " + visible(problem) for problem in item["issues"])
        if full:
            lines.append("  Supporting reference: " + item["ref"] + " -> " + item["target"])
            for version in sorted(item["scope"]):
                version_lines(version, detail=True)
            if item["kind"] in ("recovery", "removed"):
                lines.append("Preview ending only this commitment: " + shlex.join(["pvm", "release", "--reason", item["id"], "--preview"]))
                lines.append("Preview rechecks all continuing commitments and dependencies; inspection is not permission to release.")
            else:
                lines.append("This assignment is managed through branch/name commands, not release.")

    def version_lines(version, detail=False):
        value = observed.versions.get(version, {"availability": "unknown", "description": "", "metadata": None,
                                              "anchors": [], "issues": ["Recorded scope cannot be established from the observed evidence."]})
        reasons = [r for r in observed.reasons if version in r["scope"]]
        lines.append(version + " — " + preservation_context(value))
        lines.append("  Contents availability: " + value["availability"] + "; " + str(len(reasons)) + " observed product reason(s); capture safeguard: " + ("present" if value["anchors"] else "not observed"))
        lines.append("  " + retrieval_guidance(value))
        for reference, pending in observed.pending_releases.items():
            if version in pending["scope"]:
                lines.append("  Release pending; ending this commitment is not yet confirmed: " + reference)
        if not reasons and value["anchors"]:
            lines.append("  Capture safeguard still protects this state; no product reason was identified. No general cleanup is implied.")
        if any(version in op["prepared"] for op in observed.operations) and not value["anchors"]:
            lines.append("  Prepared capture: publication/retention is not established by its operation receipt alone.")
        if value["availability"] == "unavailable" and (reasons or value["anchors"]):
            lines.append("  Unmet preservation commitment; unavailability has not ended it.")
        lines.extend("  Evidence problem: " + visible(problem) for problem in value["issues"])
        if detail:
            if value["metadata"]:
                metadata = value["metadata"]
                lines.append("  Kind: " + metadata["kind"] + "; fixed capture scope: " + metadata["scope"])
                lines.append("  Recorded coverage: include by default; most specific choice wins.")
                lines.extend("    " + choice + " " + quoted(path) for path, choice in sorted(metadata.get("coverage", {}).items()))
            lines.append("  Observed preservation reasons:")
            for r in reasons:
                lines.append("    " + reason_context(r))
                lines.append("    Inspect commitment: " + shlex.join(["pvm", "retention", "--reason", r["id"]]))
            if not reasons:
                lines.append("  No product reason identified in this observation; this is not proof of no commitments or permission to remove contents.")
            lines.extend("  Technical capture safeguard: " + ref for ref in value["anchors"])
            dependencies = [r["id"] for r in observed.reasons if r["version"] and not r["ancestry"] and r["version"] != version and version in observed.lineage(r["version"])[0]]
            lines.extend("  Git ancestry dependency of " + dep + " (not an extra naming/recovery promise for this ancestor)." for dep in dependencies)
            anchors = [v for v in observed.anchors if v != version and version in observed.lineage(v)[0]]
            if anchors:
                lines.append("  Also reachable through descendant capture safeguards: " + ", ".join(sorted(anchors)))
            for operation in observed.operations:
                if version in operation["versions"]:
                    lines.append("  Operation reference: " + operation["file"] + " (" + operation["state"] + "); " + ("pending use, not a separate storage anchor" if operation["pending"] else "historical receipt, not a new commitment"))

        if detail and value["anchors"] and value["availability"] == "available" and not value["issues"]:
            lines.append("  Inspect recorded contents: " + shlex.join(["pvm", "show", "--id", version]))
        if not detail:
            lines.append("  Inspect preservation: " + shlex.join(["pvm", "retention", "--id", version]))

    if args.reason in observed.ended or args.reason in observed.pending_releases:
        record = (observed.ended | observed.pending_releases)[args.reason]
        lines.append("Commitment " + record["id"] + ": " + record["state"] + "; " + record["kind"] + " origin " + quoted(record["label"]))
        lines.append("This lifetime remains ended after recreation." if record["state"] == "ended" else
                     "Release is already pending; its fixed intent is not a new release proposal.")
        lines.append("Full fixed lifetime scope: %d recorded version(s), each listed below." % len(record["scope"]))
        lines.append("Capture protection removed/planned: " + (", ".join(record["released"]) or "none; other protection applies"))
        for version in record["scope"]:
            version_lines(version, detail=True)
        if record["state"] == "ending":
            lines.append("Release pending. Repeat: pvm release --reason " + record["id"])
        else:
            lines.append("Ending this lifetime does not establish that every version lost all protection or that any physical bytes were deleted.")
    elif identity is not None:
        version_lines(identity, detail=True)
    elif reason:
        reason_lines(reason, full=True)
    else:
        lines.append("Product reasons (overlapping commitments, not separate copies):")
        for kind, label in labels.items():
            group = [item for item in observed.reasons if item["kind"] == kind]
            if group:
                lines.append(label + ":")
                for item in group:
                    reason_lines(item)
        if not observed.reasons:
            lines.append("  No product reasons identified in this observation.")
        lines.append("Known capture identities, including any prepared captures (inspect with retention --id ID):")
        for version in observed.versions:
            version_lines(version)
        if not observed.versions:
            lines.append("  No recorded identities discovered; an initial branch may have no recording yet.")
    related_lifetimes = {ref: record for ref, record in (observed.ended | observed.pending_releases).items()
                         if (identity is None or identity in record["scope"]) and args.reason is None}
    if related_lifetimes:
        lines.append("Commitment lifetimes (ended references never identify a later recreated commitment):")
        for reference, record in sorted(related_lifetimes.items()):
            lines.append("  " + reference + ": " + record["state"] + "; " + record["kind"] + " " + quoted(record["label"]))
            lines.append("  Inspect lifetime: " + shlex.join(["pvm", "retention", "--reason", reference]))
            if record["state"] == "ending":
                lines.append("  Continue only this release: pvm release --reason " + reference)
    if observed.operations:
        lines.append("Operation receipts (never resumed or cleaned up by inspection):")
        lines.extend("  " + op["file"] + ": " + op["state"] + "; " + str(len(op["versions"])) + " referenced IDs" for op in observed.operations)
    if observed.technical:
        lines.append("Other Git protection (not additional product reasons; may include pending candidate trees):")
        lines.extend("  " + ref + " -> " + target + " (" + note + ")" for ref, target, note in observed.technical)
    if observed.issues:
        lines[1:1] = ["Evidence incomplete or uncertain; other commitments/dependencies may exist:",
                      *("  " + visible(issue) for issue in observed.issues)]
    if observed.initializing:
        lines.insert(1, "Retention initialization is pending or its evidence is incomplete. Repeat release with its exact reference; ordinary writes are paused.")
    if args.storage:
        code, values, problems = observed.storage()
        lines.append("Local Git object-store measurements (Git-reported KiB for size fields):")
        lines.extend("  " + visible(line) for line in values.splitlines())
        if code or problems:
            lines.append("  Measurement incomplete or warned: " + visible(problems))
        lines.append("Loose/packed objects may be shared, compressed, or unreferenced. This excludes working files and other management storage; alternates are separate. It is neither logical retained size nor reclaimable space; no per-version estimate or cleanup performed.")
    lines += ["Capture safeguards and product commitments are distinct. No automatic expiry or general safeguard cleanup.",
              "Recovery/removed references select specific lifetimes for release; branch/name references describe current assignments. A later recreated commitment gets a new reference.",
              "Missing evidence never proves absence of commitments. Git reachability, reflogs, and shared objects can preserve more than the logical reasons promise. This view does not calculate release safety or reclaimable space."]
    observed.check()
    print("\n".join(lines))


def release_command(root, args):
    result = release.perform(root, args.reason, args.preview)
    inspect = shlex.join(["pvm", "retention", "--reason", args.reason])
    if result.get("repeated"):
        print("Commitment already ended:", args.reason)
        print("No changes. This reference cannot end a later recreated commitment.")
        print("Inspect current protection and availability:", inspect)
        return
    if "reason" in result:
        reason = result["reason"]
        print("Release preview; nothing changed or reserved." if args.preview else "Commitment ended: " + args.reason)
        print("Selected:", reason_context(reason))
        print("Commitment reference:", reason["id"])
        observed = result["observed"]
        print("Recorded context:", preservation_context(observed.versions[reason["version"]]))
        continuing_scope = {v for v in reason["scope"] if any(v in r["scope"] for r in result["remaining"])}
        final = reason["scope"] - continuing_scope
        print("Consequences across %d recorded version(s): %d with continuing product commitments; %d losing their final observed product commitment." %
              (len(reason["scope"]), len(continuing_scope), len(final)))
        print("Capture safeguards %s for %d version(s); ordinary retrieval %s for those versions." %
              ("would be removed" if args.preview else "removed", len(result["dropping"]), "would end" if args.preview else "ends"))
        print("Other scope members keep safeguards for continuing commitments or dependencies; final logical release need not end retrieval.")
        print("Full scope and continuing protection (no versions omitted):")
        for version in sorted(reason["scope"]):
            value = observed.versions[version]
            continuing = [r for r in result["remaining"] if version in r["scope"]]
            print(version, "—", preservation_context(value))
            print("  Continuing product commitments:" if continuing else "  loses its final observed product commitment")
            for r in continuing:
                print("   ", reason_context(r))
                print("    Inspect commitment:", shlex.join(["pvm", "retention", "--reason", r["id"]]))
            print("  Capture protection:", ("would be removed; ordinary retrieval would end" if args.preview else "removed by release; ordinary retrieval ends") if version in result["dropping"] else
                  "kept for continuing reasons" if continuing else "kept as a required ancestry/dependency of other preserved captures")
            print("  Contents availability %s:" % ("at preview" if args.preview else "before release"), value["availability"])
            for issue in value["issues"]:
                print("  Evidence problem:", visible(issue))
        if args.preview:
            print("To deliberately end only this commitment after review:", shlex.join(["pvm", "release", "--reason", args.reason]))
            print("Execution rechecks all evidence; this preview reserves nothing.")
        if not release.enabled(root):
            print("Execution enables project format 5 before removing protection; preceding implementations will refuse the project.")
    elif "pending" in result:
        record = result["pending"]
        print("Fixed pending release preview:", record["id"])
        print("Origin:", record["kind"], quoted(record["label"]))
        print("Already started: this is the saved plan, not a new assessment or an undo opportunity.")
        print("Full fixed scope:", ", ".join(record["scope"]))
        print("Planned capture protection removal (ordinary retrieval ends):", ", ".join(record["released"]) or "none")
        print("Unavailable at preparation:", ", ".join(record["unavailable"]) or "none observed")
        print("Inspect current overlaps, availability and uncertainty:", inspect)
        print("Continue only this release:", shlex.join(["pvm", "release", "--reason", args.reason]))
        print("Continuation checks the fixed plan against current evidence; it may still refuse.")
    else:
        record = result["ended"]
        print("Commitment ended after continuation:", args.reason)
        print("Origin:", record["kind"], quoted(record["label"]))
        print("Full fixed scope:", ", ".join(record["scope"]))
        print("Capture protection removed (ordinary retrieval ends):", ", ".join(record["released"]) or "none; other protection applies")
        print("Unavailable at preparation:", ", ".join(record["unavailable"]) or "none observed")
    print("Inspect current protection and availability:", inspect)
    print("Preview changes no commitments, working files, branches, coverage or ancestry." if args.preview else
          "Only the selected commitment ended; continuing commitments and required safeguards were not released. Working files, branches, coverage, and ancestry are unchanged.")
    print("No physical deletion or Git collection performed. No reclaimed space or undo period promised. Later-unneeded or unrelated safeguards are not swept.")


RECOVERY_PURPOSES = {
    "before-restore": "Working contents before restoration",
    "before-switch": "Unfinished work left aside before switching",
    "before-merge": "Unfinished work left aside before merging",
    "before-resolve": "Candidate work before choosing a conflict alternative",
    "before-cancel": "Candidate work before cancelling a merge",
    "before-continue": "Additional work before continuation (may include partly applied contents)",
}


def recorded_details(root, identities):
    """Advisory commit dates/parents in one Git read; never a retention/availability test."""
    identities = list(dict.fromkeys(core.oid(value) for value in identities))
    if not identities:
        return {}
    result = core.git(root, "log", "--no-walk=unsorted", "--no-decorate", "--no-notes",
                      "--no-show-signature", "--format=%H%x00%cI%x00%P", "--stdin",
                      data=("\n".join(identities) + "\n").encode(), check=False)
    if result.returncode:
        return {}
    details, wanted = {}, set(identities)
    try:
        for line in core.text(result).splitlines():
            identity, date, parents = line.split("\0")
            if identity not in wanted or identity in details:
                raise ValueError("unexpected commit metadata")
            details[identity] = (date or "unavailable", [core.oid(value) for value in parents.split()])
    except (core.Error, ValueError):
        return {}  # Unknown context is explicitly reported, never interpreted as an empty state.
    return details


def navigation_labels(root):
    """Optional, freshly observed context; fixed IDs remain the only follow-up targets."""
    labels, issues = {}, []
    try:
        for label, identity, problem in names.listing(root):
            if problem:
                issues.append("Version-name evidence incomplete for " + quoted(label) + "; inspect pvm name or pvm retention.")
            else:
                labels.setdefault(identity, []).append("Fixed name: " + quoted(label))
    except (core.Error, OSError, ValueError, UnicodeError):
        issues.append("Version-name context unavailable; inspect pvm name or pvm retention. No name inferred.")
    try:
        for label, _, identity, _ in branches.listing(root):
            if identity:
                labels.setdefault(identity, []).append("Observed branch position: " + quoted(label))
    except (core.Error, OSError, ValueError, UnicodeError):
        issues.append("Branch-position context unavailable; inspect pvm branch or pvm retention. No branch inferred.")
    return labels, issues


def history_command(root, args):
    print("Branch:", quoted(branches.display(branches.current(root))))
    print("Recorded versions, including merged history (newest first):")
    items = core.history(root)
    other, removed, recoveries = [], [], []
    if args.all:
        current_ids = {identity for identity, _ in items}
        refs = core.text(core.git(root, "for-each-ref", "--sort=-creatordate", "--format=%(refname)", core.VERSIONS)).splitlines()
        for ref in refs:
            identity = core.oid(ref[len(core.VERSIONS):])
            if identity not in current_ids:
                other.append((identity, core.snapshot(root, identity)[1]))
        removed = branches.removed(root)
        recoveries = core.recovery_history(root)
    details = recorded_details(root, [identity for identity, _ in items + other] + [row[0] for row in recoveries])
    labels, issues = navigation_labels(root)
    print("Dates are recorded timestamps with offsets, not document dates. Branch positions are observed now; fixed names do not move with recording.")
    for issue in issues:
        print(issue)
    def context(identity):
        print("  Recorded:", details[identity][0] if identity in details else "date/parent context unavailable")
        for label in labels.get(identity, []):
            print("  " + label)
        print("  Inspect:", shlex.join(["pvm", "show", "--id", identity]))
    for identity, description in items:
        print(identity, quoted(description))
        context(identity)
    if not items:
        print("No recorded versions.")
    if args.all:
        print("Retained development outside current-branch history (also includes other active branches):")
        for identity, description in other:
            print(identity, quoted(description), "— retained development")
            context(identity)
        for label, identity in removed:
            print("Retained after branch removal:", quoted(label), "at", identity, "(historical name; not an active alias)")
            print("  Inspect former tip and follow its recorded parents:", shlex.join(["pvm", "show", "--id", identity]))
        print("Recovery versions (retained captures, not branch development; retention shows whether their recovery commitment remains active):")
        for identity, _, metadata in recoveries:
            recovery_context = "Historical branch name: " + quoted(branches.display(metadata.get("branch", core.MAIN)))
            if "switch_to" in metadata:
                recovery_context += " -> " + quoted(branches.display(metadata["switch_to"]))
            print(identity, RECOVERY_PURPOSES[metadata["purpose"]] + ".", recovery_context)
            context(identity)
        if not recoveries:
            print("No recovery versions.")
    if not args.all:
        print("Other branches, removed development, and set-aside work: pvm history --all.")
    print("Inspect: pvm show --id ID. Separate copy: pvm copy --id ID --to NEW_FOLDER. Use name to list memorable references.")
    print("Preservation reasons, ended commitments, and damaged/released identities: pvm retention [--id ID].")
    if args.all and release.enabled(root) and release.ready(root):
        for _, _, record in release.catalog(root).values():
            if record["state"] in ("ending", "ended"):
                print("Commitment", record["id"], record["state"], "— fixed recorded scope:", ", ".join(record["scope"]))


def show_followups(root, identity, path, omitted, details):
    if details is None:
        print("Recorded date/parent context unavailable; no ancestry inferred.")
    else:
        for parent in details[1]:
            print("Inspect recorded parent:", shlex.join(["pvm", "show", "--id", parent]))
    current = core.reference(root, core.CURRENT)
    if current and current != identity:
        command = ["pvm", "compare", "--from-id", identity, "--to-id", current]
        if path is not None:
            command.append("--only=" + path)
        print("Compare to the observed current recorded position (excludes unfinished work):")
        print("  " + shlex.join(command))
    print("Separate whole-version copy (replace NEW_FOLDER with a new outside destination; parent must exist):")
    print("  " + shlex.join(["pvm", "copy", "--id", identity, "--to", "NEW_FOLDER"]))
    if path is not None and not omitted:
        print("Preview bringing these contents into current work (does not switch branch or record):")
        print("  " + shlex.join(["pvm", "restore", "--id", identity, "--only=" + path, "--preview"]))
        print("Review the preview; remove --preview only to deliberately apply the protected restoration.")
    elif path is None:
        print("To inspect or restore particular contents, choose a listed project-relative file/folder:")
        print("  " + shlex.join(["pvm", "show", "--id", identity, "--only=PATH"]))
    print("Follow-ups keep fixed version IDs, not moving branch positions. Availability is rechecked; inspection/copy adds no retention commitment.")


def show_version(root, args):
    core.oid(args.id)
    try:
        entries, description, metadata = core.capture(root, args.id)
    except (core.Error, OSError) as exc:
        exc.add_note("Inspect source evidence: pvm retention --id " + args.id)
        raise
    omitted = args.only and coverage.path(args.only) not in entries and not coverage.included(coverage.path(args.only), metadata.get("coverage", {}))
    try:
        chosen = {} if omitted else selected(entries, args.only)
    except core.Error as exc:
        exc.add_note("List this version's recorded paths: pvm show --id " + args.id)
        raise
    details = recorded_details(root, [args.id]).get(args.id)
    print("Version:", args.id)
    print("Recorded:", details[0] if details else "date/parent context unavailable")
    if metadata["kind"] != "recovery":
        print("Description:", quoted(description))
    print("Kind:", metadata["kind"])
    print("Recorded state: complete project version; may inherit contents from preceding development.")
    print("Recorded coverage (fixed; does not replace current policy):")
    print_rules(metadata.get("coverage", {}))
    if omitted:
        print("Known coverage omission:", quoted(args.only), "— no recorded contents here; this does not establish a working-file deletion.")
    print("Retention: capture protection present; inspect current reasons, dependencies, and any ended commitments with pvm retention --id " + args.id)
    if metadata["kind"] == "recovery":
        print("Purpose:", RECOVERY_PURPOSES[metadata["purpose"]])
        print("Requested source:", metadata["source"])
        print("Requested scope:", scope_text(metadata["paths"]))
        if metadata["base"]:
            print("Inspect recorded base before recovery:", shlex.join(["pvm", "show", "--id", metadata["base"]]))
        if "branch" in metadata:
            print("Captured in branch:", quoted(branches.display(metadata["branch"])), "(historical name; not a live assignment)")
        if "switch_to" in metadata:
            print("Switch destination:", quoted(branches.display(metadata["switch_to"])))
    for path, (mode, obj) in sorted(chosen.items()):
        print("folder" if mode == "040000" else "executable" if mode == "100755" else "file", quoted(path))
    if args.only and len(chosen) == 1:
        mode, obj = next(iter(chosen.values()))
        if mode != "040000":
            size = int(core.text(core.git(root, "cat-file", "-s", obj)))
            if size > TEXT_LIMIT:
                core.verify_payloads(root, chosen)
                display = None
            else:
                data = core.read_blob(root, obj)
                display = printable_text(data)
                size = len(data)
            print("Contents (UTF-8 view; control characters escaped):" if display is not None else "Binary/non-UTF-8 or large file: %d bytes; use copy for exact contents." % size)
            if display is not None:
                print(display, end="" if display.endswith("\n") else "\n")

    show_followups(root, args.id, args.only, omitted, details)


def scope_text(paths):
    return "whole project" if paths is None else ", ".join(map(quoted, paths))


def print_rules(rules):
    print("  Default: include supported ordinary contents; .git is management storage.")
    for path, choice in sorted(rules.items()):
        print(" ", choice, quoted(path))
    if rules:
        print("  Most specific location wins; included exceptions keep necessary parent folders.")


def coverage_command(root, args):
    mutation = args.command != "coverage" or args.inherit is not None
    rules = coverage.current(root)
    if mutation:
        location = args.path if args.command != "coverage" else args.inherit
        choice = args.command if args.command != "coverage" else None
        outcome = coverage.mutate(root, location, choice, args.preview)
        rules = outcome["rules"]
        print("Coverage preview; nothing changed or reserved." if args.preview else
              "Coverage updated." if outcome["changed"] else "Coverage unchanged; no explicit choice changed.")
        print("Location:", quoted(outcome["path"]), "—", outcome["presence"])
        print("Working files, branch positions, previous versions, and retention are unchanged.")
    elif args.preview:
        raise core.Error("Coverage --preview needs --inherit PATH; inspection already changes nothing.")
    print("Project-wide coverage; branch changes and restoration do not replace these rules:")
    print_rules(rules)
    selectors = ([outcome["path"]] if mutation else [coverage.path(p) for p in args.only] if args.only else [])
    for name in selectors:
        choice, determining = coverage.decision(name, rules)
        print(quoted(name) + ":", choice, "by", quoted(determining) if determining else "default", "—", coverage.presence(root, name))
        for child, exception in sorted(rules.items()):
            if child != name and coverage.within(child, name):
                print("  More specific choice:", exception, quoted(child))
    identity = core.reference(root, core.CURRENT)
    previous = core.snapshot(root, identity)[0] if identity else {}
    omissions = sorted(set(previous) - set(coverage.project(previous, rules)))
    if omissions:
        print("Earlier recorded contents now excluded; pending coverage omissions:")
        for name in omissions:
            print(" ", quoted(name))
        print("Whole record, or selection of these paths, records their omission. Unrelated selective recording inherits them.")
    if coverage.compact(rules) != coverage.recorded(root, identity):
        print("Current policy differs from this branch's recorded scope; rule edits do not record versions.")
    print("Excluded working contents stay in place and receive no new recording or recovery capture; older retained contents remain available.")
    print("Include restores eligibility only. Unsupported included contents still block capture; ambient Git ignore rules are not used.")


def change_kind(path, kind, rules):
    return "pending coverage omission" if kind == "removed" and not coverage.included(path, rules) else kind


def cleanup_evidence(root, operation):
    """Presentation only: identify this receipt's residue, never authorize cleanup."""
    lock = root / ".git/index.lock"
    owned = lock.is_file() and not lock.is_symlink() and core.file_bytes(lock)[0] == restoration.guard_bytes(operation)
    return owned or restoration.stage_path(root, operation).exists() or (root / ".git/pvm" / ("restore-guard-" + operation["operation"])).exists()


def working_guidance(operation):
    command = restoration.command_name(operation)
    state = operation["state"]
    lines = ["Continue fixed operation: pvm " + command + " --continue"]
    if state == "active":
        lines += ["Working contents may be partly applied. Continuation rechecks and protects later covered changes before further writes.",
                  "To stop instead, leaving current files in place (not rollback): pvm " + command + " --stop"]
    elif state == "applied":
        lines += ["Switch contents were previously verified; only index/context handoff remains. Continuation does not reapply working files."]
    else:
        lines += ["Saved operation is " + state + "; retry only finishes owned cleanup, without replaying working contents."]
    lines += ["Inspect original protection and availability: pvm retention --id " + operation["protection"]]
    return lines


def merge_guidance(operation):
    state = operation["state"]
    if state == "review":
        return ["Inspect pending merge decisions: pvm status",
                "Review saved results before pvm merge --complete; pvm merge --cancel protects candidate work before cancellation."]
    action = "--complete" if state in ("completing", "completed") else "--cancel" if state == "cancelled" else "--continue"
    lines = ["Continue fixed operation: pvm merge " + action]
    if state == "completing":
        lines += ["Finish the fixed captured result without --description; later edits are not recaptured. Publication may already have occurred."]
    elif state in merging.TERMINAL:
        lines += ["Saved merge is " + state + "; retry only finishes owned cleanup, without replaying working contents."]
    else:
        lines += ["Working contents may be partly applied; continuation follows the saved request.",
                  "For protected cancellation instead: pvm merge --cancel"]
    return lines


def refusal_guidance(root, args):
    """Read validated intent for relevant failures; continuation still validates afresh."""
    command = args.command
    if command not in ("status", "compare", "record", "restore", "switch", "branch", "merge", "resolve", "name", "include", "exclude", "coverage", "release"):
        return
    if command == "compare" and any(value is not None for value in (args.from_name, args.from_id, args.to_name, args.to_id)):
        return  # An endpoint comparison does not depend on pending working operations.
    lines = []
    try:
        rename = branches.rename_pending(root)
        if rename:
            lines = ["Branch rename " + rename["state"] + "; working contents are not replayed.",
                     "Continue fixed operation: " + shlex.join(["pvm", "branch", "--rename=" + branches.display(rename["old"]), "--to=" + branches.display(rename["new"])])]
        else:
            merge = merging.read(root)
            if merge and (merge["state"] not in merging.TERMINAL or cleanup_evidence(root, merge) or core.reference(root, merging.candidate_ref(merge))):
                if command not in ("status", "compare"):
                    lines = ["Pending merge: " + merge["state"], *merge_guidance(merge)]
            else:
                operation = restoration.read_operation(root)
                record = root / ".git/pvm/record.json"
                if operation and (operation["state"] in ("active", "applied") or cleanup_evidence(root, operation)):
                    if command not in ("status", "compare"):
                        lines = ["Saved working operation: " + restoration.command_name(operation) + " " + operation["state"], *working_guidance(operation)]
                elif record.exists():
                    prepared = core.validate_prepared_record(core.read_json(record))
                    lines = ["Recording has a fixed captured result: " + prepared["new"],
                             "Publication/index handoff may remain; later edits will not be recaptured.",
                             "Continue fixed operation: pvm record"]
    except (core.Error, OSError, ValueError, UnicodeError):
        lines = ["Saved operation evidence could not be interpreted reliably; no continuation is inferred.",
                 "Keep working contents and .git management files intact. Read-only preservation diagnostics: pvm retention"]
    for line in lines:
        print(visible(line), file=sys.stderr)


def working(root, compare=False, only=None):
    print("Project:", root)
    pending = root / ".git" / "pvm" / "record.json"
    if pending.exists():
        raise core.Error("Working-state comparison is paused until the interrupted recording is resolved.")
    merge = merging.read(root)
    pending_merge = merge and (merge["state"] not in merging.TERMINAL or cleanup_evidence(root, merge) or core.reference(root, merging.candidate_ref(merge)))
    if pending_merge:
        report_merge(root, merge)
        if merge["state"] != "review":
            for line in merge_guidance(merge):
                print(line)
            raise core.Error("Merge working preparation, publication, or cleanup is pending; follow the fixed operation's recovery guidance.")
        merging.check_context(root, merge)
    operation = restoration.read_operation(root) if not pending_merge else None
    pending_restore = operation and (operation["state"] in ("active", "applied") or cleanup_evidence(root, operation))
    if pending_restore:
        command = restoration.command_name(operation)
        print("Working operation:", command, "pending; contents may be partly applied" if operation["state"] == "active" else operation["state"] + "; handoff/cleanup may remain")
        if operation.get("switch_to"):
            print("Branch transition:", quoted(branches.display(operation["branch"])), "to", quoted(branches.display(operation["switch_to"])))
        print("Fixed source:", operation["source"])
        print("Fixed scope:", scope_text(operation["paths"]))
        print("Original protection reference:", operation["protection"])
        for recovery in operation["recoveries"]:
            print("Recovery reference:", recovery)
        for line in working_guidance(operation):
            print(line)
        if operation["state"] == "applied":
            raise core.Error("Switch contents were verified; context handoff is pending. Continue will not reapply working files.")
    print("Branch:", quoted(branches.display(branches.current(root))))
    guard = restoration.guard_bytes(merge) if pending_merge else restoration.guard_bytes(operation) if pending_restore else None
    identity, earlier = core.baseline(root, index_lock=guard)
    current = core.scan(root)
    print("From:", identity or "no recorded version")
    print("To: proposed complete recorded state" if only and not pending_merge and not pending_restore else "To: current saved working contents")
    rules = coverage.current(root)
    print("Coverage: supported ordinary contents by default; %d explicit choices. Use coverage for rules and exceptions." % len(rules))
    if rules:
        print("Excluded working contents are not compared or captured; they remain in place.")
    proposed = current
    differences = core.changes(earlier, current)
    if only:
        paths = core.normalize_paths(only)
        if pending_merge or pending_restore:
            if paths is not None and any(p not in earlier and p not in current for p in paths):
                raise core.Error("Unknown comparison path; use literal project-root-relative contents.")
            differences = [(path, kind) for path, kind in differences if core.in_scope(path, paths)]
            print("Inspection scope:", scope_text(paths), "(inspection only; completion still integrates the whole result)" if pending_merge else "(inspection only; restoration is pending)")
        else:
            coverage.check_selection(earlier, current, rules, paths)
            proposed = core.selected_state(earlier, current, paths)
            differences = core.changes(earlier, proposed)
            print("Recording preview:", scope_text(paths))
            print("Unselected contents are inherited from the preceding version; new parent folders are included when needed.")
            print("Nothing selected persistently. Repeat --only with record to use this scope; coverage stays unchanged.")
    proposed_scope = coverage.compose(coverage.recorded(root, identity), rules, core.normalize_paths(only))
    if not pending_merge and not pending_restore and proposed_scope != coverage.recorded(root, identity):
        print("Recorded coverage context would change with this recording, even where file contents do not.")
    if not differences:
        if pending_merge:
            print("No content differences from the receiving version in this inspection scope. The merge is still pending; inspect its decisions above.")
        elif pending_restore:
            print("No content differences in this inspection scope. The working operation is still pending; follow its continuation guidance above.")
        elif only:
            print("No differences in the selected contents. Use status to inspect the whole project.")
        else:
            print("No included changes.")
    opaque = False
    for path, kind in differences:
        label = change_kind(path, kind, rules)
        print(label, quoted(path))
        if label == "pending coverage omission":
            print("  Omit from the next selected recorded state; working contents and earlier versions stay intact.")
            continue
        if not compare:
            continue
        before, after = earlier.get(path), proposed.get(path)
        if (before and before[0] == "040000") or (after and after[0] == "040000"):
            continue
        old_bytes = core.read_blob(root, before[1]) if before else b""
        new_bytes = core.file_bytes(root / path)[0] if after else b""
        detail, is_opaque = byte_difference(old_bytes, new_bytes, "recorded/" + quoted(path), "working/" + quoted(path))
        for line in detail:
            print(line)
        opaque |= is_opaque
        if before and after and before[0] != after[0]:
            print("  Executable status changed.")
    if opaque and identity:
        print("To inspect the recorded files in your usual application, copy the version to a new folder:")
        print("  pvm copy --id", identity, "--to NEW_FOLDER")
        print("This copies the whole version; NEW_FOLDER must be outside the project. Working files stay unchanged.")
    if only and not pending_merge and not pending_restore:
        report_remaining(proposed, current, preview=True, rules=rules, recorded_scope=proposed_scope)
    if not compare and differences and not pending_restore and not pending_merge:
        print("Next: pvm compare reviews changes; pvm record records all covered saved project contents.")
        print("For selected completed work, use compare --only PATH, then record --only PATH (repeat for more paths).")
    if pending_restore:
        raise core.Error("Restoration or its cleanup is pending; current differences above are not a completion claim.")


def report_remaining(recorded, current, preview=False, rules=None, recorded_scope=None):
    rules = rules or {}
    differences = core.changes(recorded, current)
    print("Would remain unrecorded:" if preview else "Remaining unrecorded work (checked now):")
    for path, kind in differences:
        print(" ", change_kind(path, kind, rules), quoted(path))
    if not differences:
        print("  None.")
    elif not preview:
        print("Working files were left unchanged. Use status or compare to review remaining work.")
    if recorded_scope is not None and recorded_scope != coverage.compact(rules):
        print("Coverage context also remains to be recorded outside this selection; use coverage to inspect it.")


def record_command(root, args):
    identity, resumed = core.record(root, args.description, args.only)
    if identity:
        print("Completed interrupted recording:" if resumed else "Recorded:", identity)
        print("Complete project state retained. Working files unchanged.")
        if resumed:
            print("This finished the earlier fixed capture; later working edits were not recaptured.")
        elif args.only:
            print("Recorded selected changes; unselected contents inherit their preceding recorded state.")
    else:
        print("No selected changes; no version created." if args.only else "No included changes; no version created.")
    # Recording is already complete. A later observation failure must not turn it into a failed recording.
    try:
        current_id, recorded = core.baseline(root)
        if identity and current_id != identity:
            raise core.Error("The recorded position changed after this recording.")
        print("Branch:", quoted(branches.display(branches.current(root))))
        recorded_scope = coverage.recorded(root, current_id)
        if identity and (args.only or resumed or coverage.enabled(root)):
            parents = core.text(core.git(root, "rev-list", "--parents", "-n", "1", identity)).split()[1:]
            previous = core.snapshot(root, parents[0])[0] if parents else {}
            print("Changes in this recorded version:")
            for path, kind in core.changes(previous, recorded):
                label = "coverage omission" if kind == "removed" and not coverage.included(path, recorded_scope) else kind
                print(" ", label, quoted(path))
            if coverage.recorded(root, parents[0] if parents else None) != recorded_scope:
                print("  Recorded coverage context updated; earlier versions are unchanged.")
        report_remaining(recorded, core.scan(root), rules=coverage.current(root), recorded_scope=recorded_scope)
    except (core.Error, OSError) as error:
        print("Remaining work could not be checked; recording outcome above still stands. Use status.")
        print("Reason:", visible(str(error)))


def report_restoration(operation, repeated=False):
    if operation is None:
        print("Selected contents already match; no working changes or recovery version needed.")
        return
    if operation["state"] == "stopped":
        print("Restoration stopped. Current working contents left in place; no rollback performed.")
    elif repeated:
        print("Restoration was already completed. No working changes reapplied.")
    else:
        print("Restoration completed and verified. Result remains unrecorded; branch position unchanged.")
    print("Source:", operation["source"])
    print("Scope:", scope_text(operation["paths"]))
    print("Original protection reference:", operation["protection"])
    for recovery in operation["recoveries"]:
        role = "original" if recovery == operation["protection"] else "additional"
        print("Recovery version:", recovery, "(%s covered-project protection; excluded bytes not captured; no automatic release)" % role)
    print("Inspect protection with show/copy by ID; history --all lists recovery versions. Retrieval does not release them.")


def restore_command(root, args):
    resolve_source(root, args)
    if args.id is not None:
        if not args.all and not args.only:
            raise core.Error("Restoration needs an explicit --all or --only scope; nothing changed.")
        outcome = restoration.restore(root, args.id, args.only, preview=args.preview)
        if args.preview:
            print("Restoration preview; no changes, protection capture, or reservation.")
            print("Source:", args.id)
            print("Scope:", scope_text(core.normalize_paths(args.only)))
            for path, kind in outcome["changes"]:
                print(kind, quoted(path))
            if not outcome["changes"]:
                print("Selected contents already match; no recovery version needed.")
            elif outcome["new_recovery"]:
                print("Protection: retain a recovery of covered project contents before changing selected contents; excluded bytes are not captured.")
            else:
                print("Protection: reuse verified recorded contents from", outcome["protection"])
        else:
            report_restoration(outcome)
    else:
        if args.all or args.only or args.preview:
            raise core.Error("Continue/stop use the fixed restoration receipt, without a new scope or preview.")
        if args.stop:
            operation = restoration.stop_restore(root)
            report_restoration(operation, repeated=operation["state"] == "completed")
        else:
            operation, repeated = restoration.continue_restore(root)
            report_restoration(operation, repeated=repeated)


def branch_command(root, args):
    if args.rename is not None or args.remove is not None:
        if args.id is not None or args.source_name is not None or args.stay or args.leave_work:
            raise core.Error("Branch rename/removal takes no new source or work-disposition option.")
        if (args.rename is not None) != (args.to is not None):
            raise core.Error("Use branch --rename OLD --to NEW, or branch --remove NAME without --to.")
        outcome = branches.mutate(root, "rename" if args.rename is not None else "remove",
                                  args.rename if args.rename is not None else args.remove, args.to, args.preview)
        if args.preview:
            print("Branch preview; nothing changed or reserved.")
        print("Branch:", quoted(outcome["name"]), "at", outcome["identity"])
        if outcome["action"] == "remove":
            print("Would remove branch." if args.preview else "Removed branch.")
            if outcome["retained"]:
                print("Unique recorded development remains retained after removal; find its former name and fixed tip with history --all.")
            else:
                print("Development is also included by branch:", quoted(outcome["included_by"]))
            print("No recorded version or recovery was released; no disk space reclamation is implied.")
        else:
            print("Already named:" if outcome["action"] == "unchanged" else "Would rename to:" if args.preview else "Renamed to:", quoted(outcome["to"]))
            print("Recorded position and ancestry stay fixed; a current branch stays current under its new name.")
        print("Working contents, coverage, version names, and recovery captures are unchanged.")
    elif args.name is not None:
        if args.to is not None:
            raise core.Error("--to belongs to branch --rename OLD --to NEW.")
        outcome = branches.create(root, args.name, args.stay, args.id, args.source_name, args.leave_work, args.preview)
        print("Branch creation preview; nothing changed or reserved." if args.preview else "Created branch:", quoted(outcome["name"]), "at", outcome["identity"])
        if args.preview:
            print("Stay on current branch." if outcome["stay"] else "Enter the new branch.")
            for path, kind in outcome["changes"]:
                print(kind, quoted(path))
            if outcome["blocked"]:
                print("Blocked by unfinished work: record first, use --stay, or explicitly use --leave-work.")
            elif outcome["dirty"]:
                print("Protect covered unfinished work for recovery before entry; excluded bytes are not captured.")
        elif outcome["operation"]:
            report_switch(root, outcome["operation"])
        else:
            print("Current branch:", quoted(branches.display(branches.current(root))))
            print("Working contents unchanged; nothing recorded. Branch names do not preserve unfinished edits.")
        if outcome["stay"]:
            print("Entry has not been attempted or validated against working contents. Use switch NAME --preview before entering.")
    else:
        if args.stay or args.leave_work or args.id is not None or args.source_name is not None or args.to is not None or args.preview:
            raise core.Error("Choose a branch creation, rename, or removal for these options.")
        rename = branches.rename_pending(root)
        if rename:
            print("Pending branch rename:", quoted(branches.display(rename["old"])), "->", quoted(branches.display(rename["new"])))
            print("Fixed recorded position:", rename["tip"])
            print("Repeat branch --rename OLD --to NEW with those spellings; no working files will be replayed.")
            return  # Equivalent spellings may coexist until the guarded rename finishes.
        for name, _, identity, selected in branches.listing(root):
            print("*" if selected else " ", quoted(name), identity or "no recorded version")
            if identity:
                print("  Inspect observed position without switching:", shlex.join(["pvm", "show", "--id", identity]))
        operation = restoration.read_operation(root)
        if operation and operation["state"] in ("active", "applied"):
            print("Pending working operation:", restoration.command_name(operation), operation["state"])
        merge = merging.read(root)
        if merge and merge["state"] not in merging.TERMINAL:
            print("Pending merge:", merge["state"], "from", quoted(branches.display(merge["source_branch"])))
        print("Branches identify recorded development; they do not store private unfinished folders. Use history --all for retained development and recovery.")
        print("Inspect retained ancestry, removed lines, and availability: pvm retention.")
        print("Manage alternatives: branch --rename OLD --to NEW; branch --remove NAME. Start earlier: branch NAME --from VERSION_NAME [--stay].")


def report_switch(root, operation, repeated=False):
    if operation is None:
        print("Already on that branch; working contents unchanged, no recovery created.")
        return
    if operation["state"] == "stopped":
        print("Switch stopped. Current files left in place; no rollback. Outgoing branch remains selected.")
    elif repeated:
        print("Switch was already completed; no working contents reapplied.")
    else:
        print("Switch completed. Destination branch selected; neither branch advanced.")
    print("Current branch:", quoted(branches.display(branches.current(root))))
    print("Fixed destination:", quoted(branches.display(operation["switch_to"])), operation["source"])
    print("Original protection reference:", operation["protection"])
    for recovery in operation["recoveries"]:
        print("Recovery version:", recovery, "(covered project; excluded bytes not captured; no automatic release)")
    print("Use history --all, show/copy, or deliberate restore by ID. Returning to a branch never replays recovery.")
    for identity, _, metadata in core.recovery_history(root):
        if metadata.get("branch") == branches.current(root):
            print("Recovery recorded under this historical branch name (not a live assignment):", identity)


def switch_command(root, args):
    if args.name is not None:
        outcome = branches.switch(root, args.name, args.leave_work, args.preview)
        if args.preview:
            print("Switch preview; no changes, recovery capture, or reservation.")
            print("From:", quoted(branches.display(outcome["branch"])))
            print("To:", quoted(branches.display(outcome["switch_to"])), outcome["source"] or "no recorded version")
            for path, kind in outcome["changes"]:
                print(kind, quoted(path))
            print("Already current; no changes." if outcome["noop"] else
                  "Blocked by unfinished work: record it or explicitly use --leave-work." if outcome["blocked"] else
                  "Protect whole unfinished state for recovery; do not carry it." if outcome["dirty"] else
                  "Reuse verified recorded protection; no new recovery needed.")
        else:
            report_switch(root, outcome)
    else:
        if args.leave_work or args.preview:
            raise core.Error("Continue/stop use the fixed switch receipt, without new disposition flags or preview.")
        if args.stop:
            operation = restoration.stop_restore(root, switching=True)
            report_switch(root, operation, repeated=operation["state"] == "completed")
        else:
            operation, repeated = restoration.continue_restore(root, switching=True)
            report_switch(root, operation, repeated)


def report_merge(root, operation):
    if operation is None:
        print("Source history is already included; no merge pending and working contents unchanged.")
        return
    print("Merge:", operation["state"])
    print("Receiving:", quoted(branches.display(operation["branch"])), operation["receiving"])
    print("Source:", quoted(branches.display(operation["source_branch"])), operation["source"])
    for identity in operation["recoveries"]:
        print("Recovery version:", identity, "(covered project; excluded bytes not captured; retained, never automatically replayed)")
    if operation["state"] == "review":
        current = core.scan(root)
        unresolved = merging.unresolved(operation, current)
        for path, kind in operation["conflicts"].items():
            print("Conflict:" if path in unresolved else "Accepted:", quoted(path), "(" + kind + ")")
            if path in unresolved:
                print("  Inspect receiving contents:", shlex.join(["pvm", "show", "--id", operation["receiving"], "--only=" + path]))
                print("  Inspect source contents:", shlex.join(["pvm", "show", "--id", operation["source"], "--only=" + path]))
        if unresolved:
            print("Conflicted files initially keep receiving contents/absence; no markers were inserted.")
            print("Inspection leaves working files unchanged; a path may be absent from one input. Save a result and use pvm resolve --only PATH, or choose a whole-file input with pvm resolve --only PATH --use source or --use receiving.")
        else:
            print("No unresolved decisions observed. Review with compare; merge --complete captures the whole saved result.")
        print("Neither branch has advanced. merge --cancel protects candidate work before restoring receiving contents.")
    elif operation["state"] == "completed":
        print("Completed version:", operation["result"], "(existing descendant reused)" if operation["reused"] else "(new integrated development)")
        print("Source branch unchanged. Repeating completion does not recapture or overwrite later edits.")
    elif operation["state"] == "cancelled":
        print("Cancellation established. Branch positions unchanged; set-aside work was not replayed. A retry only finishes cleanup.")
    elif operation["state"] == "completing":
        print("Fixed captured result:", operation["completion"]["new"], "(publication may still be pending)")
        print("Completion has a fixed captured result. Repeat merge --complete without a description; later edits will not be recaptured.")
    else:
        print("Working contents may be partly applied. Use merge --continue for the fixed request, or merge --cancel for protected cancellation.")


def merge_command(root, args):
    if args.name is not None:
        if args.description:
            raise core.Error("Use --description with merge --complete, after reviewing the candidate.")
        operation = merging.prepare(root, args.name, args.leave_work)
    else:
        if args.leave_work or (args.description and not args.complete):
            raise core.Error("--leave-work belongs to preparation; --description belongs to completion.")
        operation = merging.complete(root, args.description) if args.complete else merging.cancel(root) if args.cancel else merging.continue_merge(root)
    report_merge(root, operation)


def resolve_source(root, args):
    if args.source_name is not None:
        args.id = names.resolve(root, args.source_name)
        print("Resolved:", quoted(args.source_name), "->", args.id)


def name_command(root, args):
    if args.label is not None:
        if args.to is not None:
            raise core.Error("--to belongs to name --rename OLD --to NEW.")
        result = names.mutate(root, "assign", args.label, identity=args.id, source=args.source_name, preview=args.preview)
    elif args.rename is not None or args.remove is not None:
        if args.id is not None or args.source_name is not None:
            raise core.Error("Rename/removal use the existing assignment; do not provide a new source.")
        if (args.rename is not None) != (args.to is not None):
            raise core.Error("Rename needs --to NEW; removal takes no destination.")
        result = names.mutate(root, "rename" if args.rename is not None else "remove",
                              args.rename if args.rename is not None else args.remove, to=args.to, preview=args.preview)
    else:
        if args.id is not None or args.source_name is not None or args.to is not None or args.preview:
            raise core.Error("Choose a name assignment, rename, or removal for these options.")
        rows = names.listing(root)
        print("Recorded-version names (fixed identities; branches are listed with branch):")
        for label, identity, problem in rows:
            print(quoted(label), identity or "identity unavailable", "— unavailable; naming commitment remains: " + visible(problem) if problem else "— retained")
            if identity:
                command = "retention" if problem else "show"
                print("  Inspect evidence:" if problem else "  Inspect fixed version:", shlex.join(["pvm", command, "--id", identity]))
        if not rows:
            print('No version names. Use name "First draft" --from main, or name NAME --id ID.')
        print("Use show/copy/restore --from NAME. Names do not include unfinished working contents.")
        print("Inspect overlapping preservation reasons and availability: pvm retention --from NAME.")
        return
    if result["preview"]:
        print("Name preview; no changes or reservation.")
    print({"assign": "Assign" if result["preview"] else "Named", "rename": "Rename to" if result["preview"] else "Renamed to",
           "remove": "Remove" if result["preview"] else "Removed name", "unchanged": "Already assigned"}[result["action"]] + ":",
          quoted(result["name"]), "->", result["identity"])
    print("Only the label ends; the recorded version remains retained by ID and any other names." if result["action"] == "remove" else
          "The name retains this fixed recorded version. Working contents and branch positions are unchanged; nothing was recorded.")
    if result["action"] == "assign":
        print("First assignment enables at least project format 3; older PVM implementations then refuse the project." if result["preview"] else
              "Project format: %d; older implementations may refuse this project." % core.read_json(root / ".git/pvm/project.json")["format"])


def main(argv=None):
    args, root = None, None
    try:
        args = parser().parse_args(argv)
        implementation.runtime_metadata()
        if args.command == "init":
            root, created = core.init(args.path)
            print("Initialized:" if created else "Already managed:", root)
            if created:
                print("Branch: main. No recorded versions. Use record to preserve saved contents.")
                print("Coverage: include supported ordinary contents by default. Inspect with coverage; use include/exclude for deliberate choices.")
            return 0
        root = core.find_root(Path.cwd())
        if args.command == "compare" and any(value is not None for value in (args.from_name, args.from_id, args.to_name, args.to_id)):
            recorded_comparison(root, args)
        elif args.command in ("status", "compare"):
            working(root, compare=args.command == "compare", only=getattr(args, "only", None))
        elif args.command == "record":
            record_command(root, args)
        elif args.command in ("coverage", "include", "exclude"):
            coverage_command(root, args)
        elif args.command == "retention":
            retention_command(root, args)
        elif args.command == "release":
            release_command(root, args)
        elif args.command == "history":
            try:
                history_command(root, args)
            except (core.Error, OSError) as exc:
                exc.add_note("History could not be read completely. Inspect preservation evidence and availability: pvm retention")
                raise
        elif args.command == "show":
            resolve_source(root, args)
            show_version(root, args)
        elif args.command == "copy":
            resolve_source(root, args)
            destination = core.copy_version(root, args.id, args.to)
            print("Copied version", args.id, "to", destination)
            print("Exact supported bytes and structure verified. Source project unchanged; no history in the copy.")
            if coverage.recorded(root, args.id):
                print("Only recorded contents were retrieved; coverage omissions contain no file bytes. Use show for this version's fixed scope.")
        elif args.command == "restore":
            restore_command(root, args)
        elif args.command == "branch":
            branch_command(root, args)
        elif args.command == "switch":
            switch_command(root, args)
        elif args.command == "merge":
            merge_command(root, args)
        elif args.command == "resolve":
            report_merge(root, merging.resolve(root, args.only, args.use))
        elif args.command == "name":
            name_command(root, args)
        return 0
    except (core.Error, implementation.Error, OSError, UnicodeError, ValueError) as exc:
        print("pvm:", visible(str(exc)), file=sys.stderr)
        for note in getattr(exc, "__notes__", ()):
            print(visible(note), file=sys.stderr)
        if root is not None:
            refusal_guidance(root, args)
        return 1
    except KeyboardInterrupt:
        print("pvm: Interrupted. No completion claimed; inspect status/history before retrying.", file=sys.stderr)
        if root is not None and args is not None:
            refusal_guidance(root, args)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
