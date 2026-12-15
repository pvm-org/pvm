"""Practitioner walkthrough of synthetic ordinary projects through PATH-selected CLI.

Run inside make dev. No PVM internals are imported; copies use independent inventories.
This is scripted usage, not a participant study or an application rendering check.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import zipfile
from xml.sax.saxutils import escape


CHECKOUT = Path(__file__).resolve().parents[2]


def inventory(root):
    return {str(p.relative_to(root)): ("folder" if p.is_dir() else
            [hashlib.sha256(p.read_bytes()).hexdigest(), bool(p.stat().st_mode & 0o111)])
            for p in root.rglob("*") if ".git" not in p.relative_to(root).parts}


def document(path, paragraph):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text", compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:text><text:p>' + escape(paragraph) + '</text:p></office:text></office:body></office:document-content>')
        archive.writestr("META-INF/manifest.xml", '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')


def run(output, baseline=False):
    report = {"run_utc": datetime.now(timezone.utc).isoformat(), "selected_command": shutil.which("pvm"),
              "scope": "Synthetic ordinary-project practitioner walkthrough; no participant or application-rendering study.",
              "commands": [], "observations": {}, "source_sha256": {str(p.relative_to(CHECKOUT)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in [*sorted((CHECKOUT / "pvm").glob("*.py")), Path(__file__)]}}
    with tempfile.TemporaryDirectory(prefix="pvm-ordinary-experience-") as temporary:
        base = Path(temporary).resolve()
        def command(project, *args, success=True, subfolder=None):
            cwd = project / subfolder if subfolder else project
            result = subprocess.run(["pvm", *args], cwd=cwd, text=True, capture_output=True)
            stdout, stderr = (s.replace(str(base), "<fixture>") for s in (result.stdout, result.stderr))
            print(f"\n[{cwd.relative_to(base)}] $ pvm {shlex.join(args)}\n{stdout}{stderr}", flush=True)
            report["commands"].append({"cwd": str(cwd.relative_to(base)), "args": args,
                                       "exit": result.returncode, "stdout": stdout, "stderr": stderr})
            assert (result.returncode == 0) == success, stdout + stderr
            return stdout

        def recorded(project, description):
            return command(project, "record", "--description", description).splitlines()[0].split()[-1]

        def copied(project, identity, destination, expected):
            command(project, "copy", "--id", identity, "--all", "--to", str(base / destination))
            assert inventory(base / destination) == expected
            assert not (base / destination / ".git").exists()

        # Booklet: write/revise, revisit an opening, try another direction, integrate it.
        original = base / "Original booklet"
        (original / "Chapters").mkdir(parents=True)
        (original / "Research").mkdir()
        (original / "Photographs").mkdir()
        (original / "Chapters/River crossing.txt").write_text("The old ferry linked the two villages.\n\nThe bridge opened in 1924.\n")
        (original / "Research/Interviews.csv").write_text("Speaker,Memory\nMira,Schoolchildren took the ferry\n")
        original_inventory = inventory(original)
        book = base / "Working booklet"
        shutil.copytree(original, book)
        report["identity"] = json.loads(command(book, "--diagnostics"))
        assert report["identity"]["context"] == "development" and report["identity"]["checkout"] == str(CHECKOUT)
        command(book, "--help")
        command(book, "init")
        command(book, "status")
        first = recorded(book, "First complete booklet draft")
        (book / "Chapters/River crossing.txt").write_text("The ferry carried children and traders.\n\nThe bridge opened in 1925.\n")
        (book / "Research/Interviews.csv").write_text("Speaker,Memory\nMira,Schoolchildren took the ferry\nJon,Date needs checking\n")
        command(book, "status")
        command(book, "compare", "--only", "Chapters/River crossing.txt")
        command(book, "record", "--only", "Chapters", success=not baseline)
        recorded(book, "Revised crossing account and unfinished interview notes")
        command(book, "history")
        command(book, "show", "--id", first[:8], success=False)
        command(book, "show", "--id", first, "--only", "Chapters/River crossing.txt")
        command(book, "copy", "--id", first, "--to", str(base / "Earlier booklet"), success=not baseline)
        if baseline:
            copied(book, first, "Earlier booklet", original_inventory)
        else:
            assert inventory(base / "Earlier booklet") == original_inventory
            assert not (base / "Earlier booklet/.git").exists()
        (book / "Research/Interviews.csv").write_text("Speaker,Memory\nMira,Schoolchildren took the ferry\nJon,Asked sister to verify\n")
        before_restore = inventory(book)
        command(book, "restore", "--id", first, "--only", "Chapters/River crossing.txt", "--preview")
        assert inventory(book) == before_restore
        command(book, "restore", "--id", first, "--only", "Chapters/River crossing.txt")
        assert inventory(book)["Research/Interviews.csv"] == before_restore["Research/Interviews.csv"]
        command(book, "history", "--all")
        recorded(book, "Return to the ferry opening; keep interview progress")
        command(book, "branch", "Short opening")
        (book / "Chapters/River crossing.txt").write_text("Before the bridge, there was the ferry.\n\nThe bridge opened in 1924.\n")
        source = recorded(book, "Shorter opening")
        command(book, "switch", "main")
        (book / "Chapters/River crossing.txt").write_text("For two villages, the ferry was a daily meeting place.\n\nThe bridge opened in 1925.\n")
        recorded(book, "Expanded opening and verified bridge date")
        command(book, "merge", "Short opening")
        command(book, "status")
        command(book, "compare")
        command(book, "show", "--id", source, "--only", "River crossing.txt", subfolder="Chapters", success=False)
        command(book, "show", "--id", source, "--only", "Chapters/River crossing.txt", subfolder="Chapters")
        (book / "Chapters/River crossing.txt").write_text("Before the bridge, the ferry brought two villages together.\n\nThe bridge opened in 1925.\n")
        command(book, "resolve", "--only", "Chapters/River crossing.txt")
        merged = command(book, "merge", "--complete", "--description", "Reviewed booklet opening")
        merged_id = re.search(r"Completed version: ([0-9a-f]{40})", merged)[1]
        copied(book, merged_id, "Booklet for proofreading", inventory(book))
        command(book, "history")
        command(book, "branch")
        assert inventory(original) == original_inventory
        report["observations"]["booklet"] = {"source_copy_unchanged": True, "earlier_copy_exact": True,
            "preview_read_only": True, "unrelated_research_preserved": True, "reviewed_copy_exact": True}

        # Event pack: mixed document types and unfinished budget beside settled invitation.
        original = base / "Original event pack"
        original.mkdir()
        (original / "Posters").mkdir()
        document(original / "Invitation.odt", "Neighbourhood lunch: Saturday, 12:00, village hall. Bring a dish.")
        (original / "Budget.csv").write_text("Item,Amount\nHall,80\nDrinks,25\n")
        (original / "Venue.txt").write_text("Village hall; 30 seats; step-free entrance.\n")
        source_inventory = inventory(original)
        pack = base / "Working event pack"
        shutil.copytree(original, pack)
        command(pack, "init")
        first = recorded(pack, "Indoor lunch pack")
        (pack / ".~lock.Invitation.odt#").write_text("Simulated editor lock; incidental project content")
        (pack / "Budget.csv").write_text("Item,Amount\nHall,80\nDrinks,30\nFlowers,unknown\n")
        document(pack / "Invitation.odt", "Neighbourhood lunch: Saturday, 12:30, village hall. Bring a dish and a cup.")
        command(pack, "status")
        command(pack, "compare", "--only", "Invitation.odt")
        (pack / ".~lock.Invitation.odt#").unlink()  # Closing the simulated editor removes its lock.
        recorded(pack, "Settled invitation with budget still in progress")
        command(pack, "branch", "Garden venue")
        document(pack / "Invitation.odt", "Neighbourhood lunch: Saturday, 12:30, community garden. Bring a picnic blanket.")
        (pack / "Venue.txt").write_text("Community garden; bring chairs; hall if raining.\n")
        source = recorded(pack, "Garden option")
        command(pack, "switch", "main")
        document(pack / "Invitation.odt", "Neighbourhood lunch: Saturday, 13:00, village hall. Bring a dish and a cup.")
        recorded(pack, "Later start at the hall")
        (pack / "Budget.csv").write_text("Item,Amount\nHall,80\nDrinks,30\nFlowers,12\n")
        unfinished = inventory(pack)
        command(pack, "switch", "Garden venue", success=False)
        switched = command(pack, "switch", "Garden venue", "--leave-work")
        recovery = re.findall(r"Recovery version: ([0-9a-f]{40})", switched)[0]
        command(pack, "switch", "main")
        assert inventory(pack) != unfinished
        command(pack, "history", "--all")
        command(pack, "show", "--id", recovery)
        copied(pack, recovery, "Saved budget work", unfinished)
        command(pack, "restore", "--id", recovery, "--only", "Budget.csv")
        assert inventory(pack) == unfinished
        recorded(pack, "Confirmed flower cost")
        command(pack, "merge", "Garden venue")
        command(pack, "compare", "--only", "Invitation.odt")
        command(pack, "show", "--id", source, "--only", "Invitation.odt")
        command(pack, "copy", "--id", source, "--all", "--to", str(base / "Garden pack to inspect"))
        with zipfile.ZipFile(base / "Garden pack to inspect/Invitation.odt") as archive:
            assert b"community garden" in archive.read("content.xml")
        document(pack / "Invitation.odt", "Review note: use garden invitation but reconsider the time.")
        reviewed = inventory(pack)
        cancelled = command(pack, "merge", "--cancel")
        recovery = re.findall(r"Recovery version: ([0-9a-f]{40})", cancelled)[-1]
        copied(pack, recovery, "Cancelled invitation review", reviewed)
        command(pack, "merge", "Garden venue")
        command(pack, "resolve", "--only", "Invitation.odt", "--use", "source")
        command(pack, "compare")
        merged = command(pack, "merge", "--complete", "--description", "Use garden venue; preserve confirmed budget")
        copied(pack, re.search(r"Completed version: ([0-9a-f]{40})", merged)[1], "Event pack to use", inventory(pack))
        command(pack, "status")
        assert inventory(original) == source_inventory
        report["observations"]["event_pack"] = {"source_copy_unchanged": True, "unfinished_copy_exact": True,
            "return_did_not_replay_work": True, "deliberate_budget_restoration_exact": True,
            "opaque_source_copy_readable_as_zip": True, "cancelled_review_copy_exact": True, "final_copy_exact": True}
    report["fixtures_removed"] = True
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nVerified {len(report['commands'])} CLI interactions; report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", action="store_true", help="Expect the prior CLI to require --all for copy.")
    args = parser.parse_args()
    run(args.output.resolve(), args.baseline)
