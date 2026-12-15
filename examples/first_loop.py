#!/usr/bin/env python3
"""Exercise the real CLI; optionally show a readable transcript or keep the project."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


CHECKOUT = Path(__file__).resolve().parents[1]
CLI = CHECKOUT / "bin" / "pvm"


def digest_sources():
    files = [CLI, CHECKOUT / "pyproject.toml", *sorted((CHECKOUT / "pvm").glob("*.py")),
             *sorted((CHECKOUT / "tests").glob("test_*.py")), Path(__file__)]
    return {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def inventory(root):
    result = {}
    for folder, dirs, files in os.walk(root):
        if Path(folder) == root and ".git" in dirs:
            dirs.remove(".git")
        for name in dirs:
            result[str((Path(folder) / name).relative_to(root))] = {"kind": "folder"}
        for name in files:
            p = Path(folder) / name
            result[str(p.relative_to(root))] = {"kind": "file", "bytes": len(p.read_bytes()),
                                               "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                                               "executable": bool(p.stat().st_mode & 0o111)}
    return result


def exercise(base, report, human):
    project = base / "Book"
    project.mkdir()
    (project / "intro.txt").write_bytes(b"First introduction.\r\n")
    (project / "notes.txt").write_bytes(b"Research notes.\n")
    (project / "cover.bin").write_bytes(bytes(range(256)) * 4096)
    (project / "sources").mkdir()
    (project / "sources" / "empty folder").mkdir()
    original = inventory(project)

    def command(*args, succeeds=True):
        result = subprocess.run([sys.executable, str(CLI), *args], cwd=project, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        report["commands"].append({"args": list(args), "exit": result.returncode,
                                   "stdout": result.stdout.replace(str(base), "<fixture>"),
                                   "stderr": result.stderr.replace(str(base), "<fixture>")})
        if human:
            print("$ pvm " + shlex.join(args), flush=True)
            print(result.stdout.replace(str(base), "<fixture>"), end="", flush=True)
            if result.stderr:
                print(result.stderr.replace(str(base), "<fixture>"), end="", flush=True)
        if (result.returncode == 0) != succeeds:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    command("init")
    command("status")
    first = command("record", "--description", "First draft").splitlines()[0].split()[-1]
    command("name", "First draft", "--from", "main")
    if human:
        print("\nThe example now edits saved contents: revises intro.txt, removes notes.txt,")
        print("and adds outline.txt. Compare reviews these changes before recording.\n")
    (project / "intro.txt").write_bytes(b"Revised introduction.\n")
    (project / "notes.txt").unlink()
    (project / "outline.txt").write_bytes(b"Opening, argument, conclusion.\n")
    command("compare")
    if human:
        print("\nRecord just the completed introduction. The note deletion and new outline stay unfinished.\n")
    working_before_selection = inventory(project)
    command("compare", "--only", "intro.txt")
    selected_version = command("record", "--only", "intro.txt", "--description", "Introduction ready").splitlines()[0].split()[-1]
    output = command("compare", "--from", "First draft", "--to-id", selected_version)
    assert '+Revised introduction.' in output and 'removed "notes.txt"' not in output
    command("copy", "--id", selected_version, "--to", "../Introduction ready")
    assert inventory(base / "Introduction ready") == dict(original, **{"intro.txt": working_before_selection["intro.txt"]})
    assert inventory(project) == working_before_selection
    if human:
        print("\nWhen the remaining changes are ready, ordinary record captures them together.\n")
    command("record", "--description", "Revised draft")
    command("status")
    development = command("history")
    command("show", "--from", "First draft", "--only", "intro.txt")
    before_copy = inventory(project)
    command("copy", "--from", "First draft", "--to", "../First draft copy")
    retrieved = inventory(base / "First draft copy")
    assert retrieved == original
    assert inventory(project) == before_copy
    assert not (base / "First draft copy" / ".git").exists()
    report["observations"] = {"retrieved_matches_original": True, "working_contents_unchanged_by_copy": True,
                              "selective_copy_inherited_unselected_contents": True, "selection_left_working_files_unchanged": True,
                              "copy_has_no_management_state": True, "original_inventory": original,
                              "largest_fixture_file_bytes": max(v.get("bytes", 0) for v in original.values())}
    if human:
        print("\nNow save unfinished work, try the earlier introduction, and recover that work.")
        print("Restoration will leave the other current contents and recorded development in place.\n")
    (project / "intro.txt").write_bytes(b"Unfinished introduction, not recorded.\n")
    (project / "outline.txt").write_bytes(b"Unrelated unfinished outline.\n")
    (project / "new notes.txt").write_bytes(b"New unrecorded notes.\n")
    unfinished = inventory(project)
    command("restore", "--from", "First draft", "--only", "intro.txt", "--preview")
    assert inventory(project) == unfinished
    restored = command("restore", "--from", "First draft", "--only", "intro.txt")
    recovery = next(line.split()[2] for line in restored.splitlines() if line.startswith("Recovery version:"))
    expected = dict(unfinished, **{"intro.txt": original["intro.txt"]})
    assert inventory(project) == expected
    command("history", "--all")
    command("copy", "--id", recovery, "--all", "--to", "../Protected working copy")
    assert inventory(base / "Protected working copy") == unfinished
    command("restore", "--id", recovery, "--only", "intro.txt")
    assert inventory(project) == unfinished
    assert command("history") == development
    command("status")
    report["observations"].update(selected_restore_preserved_unrelated_work=True,
                                  recovery_copy_matches_unfinished_state=True,
                                  recovery_restore_round_trip=True, development_history_unchanged=True,
                                  original_recovery=recovery)
    if human:
        print("\nCreate an alternative with the unfinished work unchanged, then record it there.")
        print("A later dirty switch pauses until we explicitly leave that work protected.\n")
    command("branch", "Alternative ending")
    assert inventory(project) == unfinished
    alternative = command("record", "--description", "Alternative draft").splitlines()[0].split()[-1]
    alternative_inventory = inventory(project)
    (project / "intro.txt").write_bytes(b"More unfinished alternative work.\n")
    (project / "alternative notes.txt").write_bytes(b"Not recorded yet.\n")
    outgoing = inventory(project)
    command("switch", "main", "--preview")
    command("switch", "main", succeeds=False)
    assert inventory(project) == outgoing
    switched = command("switch", "main", "--leave-work")
    switch_recovery = next(line.split()[2] for line in switched.splitlines() if line.startswith("Recovery version:"))
    assert inventory(project) == before_copy
    assert command("history") == development
    command("copy", "--id", switch_recovery, "--all", "--to", "../Unfinished alternative copy")
    assert inventory(base / "Unfinished alternative copy") == outgoing
    returned = command("switch", "Alternative ending")
    assert switch_recovery in returned
    assert inventory(project) == alternative_inventory
    command("restore", "--id", switch_recovery, "--all")
    assert inventory(project) == outgoing
    command("branch")
    assert alternative in command("history")
    report["observations"].update(branch_creation_preserved_unfinished_work=True,
                                  dirty_switch_paused=True, branch_development_independent=True,
                                  outgoing_work_copied=True, return_did_not_replay_recovery=True,
                                  explicit_recovery_restored_work=True, switch_recovery=switch_recovery)
    if human:
        print("\nRecord the recovered alternative, develop main differently, then merge with explicit review.")
        print("The introduction conflicts: saving a result and resolving it precedes completion.\n")
    source = command("record", "--description", "Alternative ready for integration").splitlines()[0].split()[-1]
    command("switch", "main")
    (project / "intro.txt").write_bytes(b"Main develops a different introduction.\n")
    (project / "main notes.txt").write_bytes(b"Main-only research.\n")
    receiving = command("record", "--description", "Main development before integration").splitlines()[0].split()[-1]
    output = command("merge", "Alternative ending")
    assert 'Conflict: "intro.txt"' in output
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip() == receiving
    command("merge", "--complete", succeeds=False)
    command("show", "--id", source, "--only", "intro.txt")
    (project / "intro.txt").write_bytes(b"Reviewed introduction combining both intentions.\n")
    command("resolve", "--only", "intro.txt")
    command("compare", "--only", "intro.txt")
    expected_merge = inventory(project)
    output = command("merge", "--complete", "--description", "Combine the reviewed drafts")
    merged = next(line.split()[2] for line in output.splitlines() if line.startswith("Completed version:"))
    parents = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", merged], cwd=project, text=True).split()[1:]
    assert parents == [receiving, source]
    assert source in command("branch")
    command("copy", "--id", merged, "--all", "--to", "../Integrated draft copy")
    assert inventory(base / "Integrated draft copy") == expected_merge
    command("status")
    report["observations"].update(merge_preparation_did_not_advance_receiving=True,
                                  unresolved_conflict_blocked_completion=True,
                                  explicit_resolution_then_completion=True,
                                  both_input_ancestries_recorded=True, source_branch_unchanged=True,
                                  merged_copy_matches_reviewed_state=True, merged_version=merged)
    command("name", "--rename", "First draft", "--to", "Original draft")
    command("name")
    command("copy", "--from", "Original draft", "--to", "../Named original copy")
    assert inventory(base / "Named original copy") == original
    command("name", "--remove", "Original draft")
    command("show", "--id", first)
    if human:
        print("\nKeep generated previews in the project, but manage only the selected handout in that folder.\n")
    (project / "Exports").mkdir()
    (project / "Exports/preview.bin").write_bytes(b"Disposable generated preview\0")
    (project / "Exports/Handout.txt").write_text("The handout belongs in project history.\n")
    command("exclude", "Exports")
    command("include", "Exports/Handout.txt")
    command("coverage", "--only", "Exports")
    covered = inventory(project)
    del covered["Exports/preview.bin"]
    command("record", "--description", "Manage handout, leave preview outside coverage")
    command("name", "Ready to print", "--from", "main")
    command("copy", "--from", "Ready to print", "--to", "../Covered copy")
    assert inventory(base / "Covered copy") == covered
    (project / "intro.txt").write_bytes(b"Unfinished after coverage change.\n")
    before_covered_restore = inventory(project)
    output = command("restore", "--from", "Ready to print", "--only", "intro.txt")
    covered_recovery = next(line.split()[2] for line in output.splitlines() if line.startswith("Recovery version:"))
    command("copy", "--id", covered_recovery, "--to", "../Covered recovery")
    del before_covered_restore["Exports/preview.bin"]
    assert inventory(base / "Covered recovery") == before_covered_restore
    assert (project / "Exports/preview.bin").read_bytes() == b"Disposable generated preview\0"
    command("status")
    report["observations"].update(excluded_preview_remained_in_working_folder=True,
                                  included_exception_was_recorded=True, recovery_omitted_excluded_bytes=True)
    if human:
        print("\nTry an earlier draft, rename the direction, then remove its branch while retaining the work.\n")
    (project / "intro.txt").write_bytes(b"Later main introduction.\n")
    command("record", "--description", "Continue main after the print draft")
    command("branch", "Earlier direction", "--from", "Ready to print")
    command("branch", "--rename", "Earlier direction", "--to", "Shorter direction")
    (project / "intro.txt").write_bytes(b"A unique shorter introduction.\n")
    output = command("record", "--description", "Explore a shorter introduction")
    unique = output.splitlines()[0].split()[-1]
    unique_contents = inventory(project)
    del unique_contents["Exports/preview.bin"]
    command("switch", "main")
    command("branch", "--remove", "Shorter direction")
    output = command("history", "--all")
    assert unique in output and 'Retained after branch removal: "Shorter direction"' in output
    command("copy", "--id", unique, "--to", "../Removed direction copy")
    assert inventory(base / "Removed direction copy") == unique_contents
    assert (project / "intro.txt").read_bytes() == b"Later main introduction.\n"
    assert (project / "Exports/preview.bin").read_bytes() == b"Disposable generated preview\0"
    before_comparison = inventory(project)
    management_before = inventory(project / ".git")
    output = command("compare", "--from", "Ready to print", "--to-id", unique, "--only", "intro.txt")
    assert '+A unique shorter introduction.' in output
    output = command("compare", "--from", "Ready to print", "--to-id", covered_recovery)
    assert 'Kind: recovery' in output and '+Unfinished after coverage change.' in output
    output = command("retention", "--from", "Ready to print")
    assert 'availability: available' in output and 'Fixed version name' in output
    output = command("retention", "--id", unique)
    assert 'Retained after branch removal' in output
    reason = next(shlex.split(line.strip().split(": ", 1)[1])[-1] for line in output.splitlines()
                  if line.strip().startswith("Inspect commitment: pvm retention --reason removed:"))
    output = command("retention", "--reason", reason)
    assert unique in output and 'tip and complete development ancestry' in output
    output = command("retention", "--id", covered_recovery, "--storage")
    assert 'Recovery retention' in output and 'size-pack:' in output
    assert inventory(project) == before_comparison and inventory(project / ".git") == management_before
    if human:
        print("\nEnd only the removed direction's commitment after inspecting its full scope.\n")
    output = command("release", "--reason", reason, "--preview")
    assert unique in output and "would be removed" in output
    assert inventory(project / ".git") == management_before
    command("release", "--reason", reason)
    assert "ended" in command("retention", "--reason", reason)
    assert "already ended" in command("release", "--reason", reason)
    command("copy", "--from", "Ready to print", "--to", "../Print draft after release")
    assert inventory(base / "Print draft after release") == covered
    assert inventory(project) == before_comparison
    report["observations"].update(specific_removed_commitment_ended=True, continuing_named_copy_exact=True,
                                  release_left_work_and_excluded_preview_unchanged=True)
    report["observations"].update(retention_inspection_readonly=True, overlapping_retention_and_fixed_scopes_visible=True)
    report["observations"].update(recorded_comparison_readonly=True, recorded_comparison_inherited_contents=True)
    report["observations"].update(earlier_named_branch_entered=True, current_branch_renamed_without_recording=True,
                                  removed_unique_development_retrieved=True, lifecycle_kept_excluded_preview=True)
    report["observations"].update(name_fixed_across_development_and_merging=True,
                                  renamed_copy_matches_original=True, removed_name_version_still_inspectable=True)


def run(keep=False, human=False):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "source_sha256": digest_sources(),
              "profile": {"platform": platform.platform(), "python": platform.python_version(),
                          "git": subprocess.check_output(["git", "--version"], text=True).strip()},
              "scope": "Executed record/inspect/retrieve/restore/branch/switch/merge demonstration; not full PVM validation or a usability study.",
              "commands": []}
    context = (nullcontext(tempfile.mkdtemp(prefix="pvm-example-")) if keep
               else tempfile.TemporaryDirectory(prefix="pvm-example-"))
    with context as temporary:
        base = Path(temporary).resolve()
        if keep:
            print(f"Keeping disposable example at: {base}", file=sys.stderr, flush=True)
        exercise(base, report, human)
    report["disposable_projects_removed"] = not keep
    if keep:
        report["example_directory"] = str(base)
    if human:
        print("Verified: earlier copy matches original bytes, folders, and executable status;")
        print("copying left current work unchanged; copies have no PVM management state.")
        print("Protected restoration and recovery returned to the unfinished work; recorded development stayed unchanged.")
        print("Branch creation kept unfinished work; switching protected it; returning loaded recorded development without replay.")
        print("Merge review blocked unresolved completion, then recorded both ancestries and retrieved the exact reviewed result.")
        print("The original version's name stayed fixed, survived rename, and removing its label retained the version.")
        if keep:
            print("Continue exploring inside make dev (or an activated checkout environment):")
            print(f"  cd {shlex.quote(str(base / 'Book'))}")
            print("  pvm history --all")
            print(f"When finished, delete only this disposable example folder: {base}")
        else:
            print("Disposable example removed. Use make demo KEEP=1 to keep one for editing.")
    else:
        print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--human", action="store_true", help="show commands, output, and verification")
    parser.add_argument("--keep", action="store_true", help="keep a new temporary example for manual use")
    args = parser.parse_args()
    run(keep=args.keep, human=args.human)
