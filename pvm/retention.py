"""Observed preservation evidence, independent of availability; never a release planner."""
import hashlib

from . import branches, core, merging, names, restoration, release, objects

RECEIPTS = ("record.json", "restore.json", "merge.json", "branch-rename.json")


def observation(root):
    result = core.git(root, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)", check=False)
    files = {}
    for name in (*RECEIPTS, "project.json"):
        path = root / ".git/pvm" / name
        try:
            files[name] = b"unreadable symbolic receipt" if path.is_symlink() else path.read_bytes()
        except FileNotFoundError:
            files[name] = None
        except OSError as exc:
            files[name] = str(exc).encode()
    return result.returncode, result.stdout, result.stderr, files


def reason_id(kind, ref, target):
    # Identifies this evidence and fixed scope, not a branch/name lifetime or release token.
    return kind + ":" + hashlib.sha256((ref + "\0" + target).encode()).hexdigest()


class Inventory:
    def __init__(self, root, identity=None):
        self.reader = None
        try:
            with objects.Reader(root) as reader:
                self.reader = reader
                self._inspect(root, identity)
        finally:
            self.reader = None

    def _inspect(self, root, identity):
        self.root = root
        self.observed = observation(root)
        self.reasons, self.issues, self.technical, self.operations = [], [], [], []
        self.seals, self.anchors, self.versions, self.commits = {}, {}, {}, {}
        self.lineages = {}
        self.records, self.ended, self.evidence, self.pending_releases = {}, {}, {}, {}
        self.initializing = False
        lifetime_mode = False
        if release.enabled(root):
            try:
                lifetime_mode = release.ready(root)
                self.initializing = not lifetime_mode
                records = release.catalog(root)
                if not lifetime_mode and any(r["state"] != "active" for _, _, r in records.values()):
                    raise core.Error("Initialization evidence is missing despite release records; no legacy commitments inferred.")
                if lifetime_mode:
                    self.records = records
            except (core.Error, OSError, ValueError) as exc:
                lifetime_mode = True
                self.issues.append(str(exc))
        self.lifetime_mode = lifetime_mode
        self.refs = {}
        code, output, errors, _ = self.observed
        if code or errors:
            self.issues.append("Reference inventory may be incomplete: " + errors.decode("utf-8", "replace").strip())
        for line in output.decode("utf-8", "replace").splitlines():
            try:
                ref, target, symbolic = line.split("\0")
                self.refs[ref] = (core.oid(target), symbolic)
            except (ValueError, core.Error) as exc:
                self.issues.append("Unreadable reference row: " + str(exc))
        shared = {}
        try:
            rename = branches.rename_pending(root)
        except (core.Error, OSError, ValueError):
            rename = None  # The receipt inspection below reports the uncertainty.
        rename_refs = {rename["old"], rename["new"]} if rename and rename["state"] == "active" else set()
        rename_seen = False
        for ref, (target, symbolic) in self.refs.items():
            try:
                if symbolic:
                    self.technical.append((ref, target, "symbolic reference to " + symbolic))
                    if ref.startswith(("refs/heads/", names.PREFIX, core.VERSIONS, core.RECOVERIES, branches.REMOVED)):
                        raise core.Error("Unexpected symbolic preservation reference; interpretation incomplete.")
                    continue
                if ref == release.READY or ref.startswith(release.PREFIX):
                    if not lifetime_mode and not self.initializing:
                        self.issues.append("Commitment records exist without completed initialization: " + ref)
                    continue
                if ref.startswith((core.VERSIONS, core.RECOVERIES)):
                    prefix = core.RECOVERIES if ref.startswith(core.RECOVERIES) else core.VERSIONS
                    version = core.oid(ref[len(prefix):])
                    kind = "recovery" if prefix == core.RECOVERIES else "development"
                    self.add_seal(version, target, kind)
                    self.anchors.setdefault(version, []).append(ref)
                    if kind == "recovery" and lifetime_mode and not any(r["source"] == ref for _, _, r in self.records.values()):
                        self.issues.append("Recovery capture lacks commitment lifetime evidence: " + version)
                    if kind == "recovery" and not lifetime_mode:
                        self.add_reason("recovery", ref, target, version, "Recovery capture", False)
                elif ref.startswith("refs/heads/"):
                    label = branches.display(ref)
                    shared.setdefault(branches.key(label), []).append(ref)
                    if ref in rename_refs and target == rename["tip"] and all(self.refs.get(r, (target, "")) == (target, "") for r in rename_refs):
                        if not rename_seen:
                            self.add_reason("branch", ref, target, target, branches.display(rename["old"]) + " -> " + branches.display(rename["new"]) + " (rename pending)", True)
                            self.reasons[-1]["aliases"] = [branches.display(r) for r in rename_refs if r in self.refs]
                            rename_seen = True
                        continue
                    self.add_reason("branch", ref, target, target, label, True)
                elif ref.startswith(names.PREFIX):
                    label = names.display(ref)
                    shared.setdefault(branches.key(label), []).append(ref)
                    try:
                        version = names.target(root, target, reader=self.reader)
                    except (core.Error, OSError, UnicodeError):
                        self.add_reason("name", ref, target, None, label, False)
                        raise
                    self.add_seal(version, target, None)
                    self.add_reason("name", ref, target, version, label, False)
                elif ref.startswith(branches.REMOVED):
                    encoded, version = ref[len(branches.REMOVED):].split("/")
                    label = bytes.fromhex(encoded).decode("utf-8")
                    if branches.spelling(label).encode().hex() != encoded:
                        raise core.Error("Noncanonical historical branch spelling.")
                    core.oid(version)
                    self.add_seal(version, target, "development")
                    if not lifetime_mode:
                        self.add_reason("removed", ref, target, version, label, True)
                    elif not any(r["state"] in ("active", "ending") and r["source"] == ref and r["seal"] == target for _, _, r in self.records.values()):
                        self.issues.append("Removal marker lacks an active lifetime: " + ref)
                    if names.target(root, target, reader=self.reader) != version:
                        raise core.Error("Removal marker disagrees with its fixed tip.")
                else:
                    self.technical.append((ref, target, "Git protection, not an additional product commitment"))
            except (core.Error, ValueError, UnicodeError, OSError) as exc:
                self.issues.append(ref + ": " + str(exc))
                for reason in self.reasons:
                    if reason["ref"] == ref:
                        reason["issues"].append(str(exc))
        for refs in shared.values():
            if len(refs) > 1 and not (rename_seen and set(refs) == rename_refs):
                self.issues.append("Ambiguous shared naming evidence: " + ", ".join(refs))
        for commitment_id, (ref, target, record) in self.records.items():
            if record["state"] in ("ending", "ended"):
                (self.ended if record["state"] == "ended" else self.pending_releases)[commitment_id] = record
                for version, raw in record["evidence"].items():
                    self.evidence.setdefault(version, set()).add(raw)
                continue
            issues = []
            if self.refs.get(record["source"]) != (record["seal"], ""):
                issues.append("Supporting protection disagrees with the active lifetime.")
            if record["kind"] == "removed":
                scope, problems = self.lineage(record["tip"])
                issues.extend(problems)
                if scope != set(record["scope"]):
                    issues.append("Observed ancestry differs from the lifetime's fixed scope.")
            self.reasons.append({"id": commitment_id, "kind": record["kind"], "ref": ref, "target": target,
                                 "version": record["tip"], "label": record["label"], "scope": set(record["scope"]),
                                 "issues": issues, "ancestry": record["kind"] == "removed"})
        self.read_operations()
        known = set(self.seals) | set(self.evidence)
        for reason in self.reasons:
            known.update(reason["scope"])
        for operation in self.operations:
            known.update(operation["versions"])
        if identity is not None:
            known.add(core.oid(identity))
        for version in sorted(known):
            self.versions[version] = self.inspect_version(version)
        for reason in self.reasons:
            if reason["ancestry"]:
                for version in reason["scope"]:
                    metadata = self.versions[version]["metadata"]
                    if metadata and metadata["kind"] != "development":
                        reason["issues"].append(version + ": recovery capture in development ancestry; outside state is inconsistent.")
        # Raw ancestry exposes Git dependencies without turning names into ancestry promises.
        for version in self.seals:
            _, problems = self.lineage(version)
            self.issues.extend("Git ancestry dependency incomplete: " + problem for problem in problems)
        self.check()

    def add_seal(self, version, seal, kind):
        self.seals.setdefault(version, set()).add((seal, kind))

    def commit(self, version):
        if version not in self.commits:
            try:
                data = self.reader.read(version, "commit") if self.reader else core.git(self.root, "cat-file", "commit", version).stdout
                actual = hashlib.sha1(b"commit " + str(len(data)).encode() + b"\0" + data).hexdigest()
                if actual != version:
                    raise core.Error("Commit bytes failed their recorded identity check.")
                headers = data.split(b"\n\n", 1)[0].splitlines()
                if not headers or not headers[0].startswith(b"tree "):
                    raise core.Error("Unknown commit structure.")
                core.oid(headers[0][5:].decode("ascii"))
                parents = [core.oid(line[7:].decode("ascii")) for line in headers if line.startswith(b"parent ")]
                self.commits[version] = (parents, None)
            except (core.Error, UnicodeError, OSError) as exc:
                self.commits[version] = ([], str(exc))
        return self.commits[version]

    def lineage(self, tip):
        if tip not in self.lineages:
            seen, problems, todo = set(), [], [tip]
            while todo:
                version = todo.pop()
                if version in seen:
                    continue
                seen.add(version)
                parents, error = self.commit(version)
                if error:
                    problems.append(version + ": " + error)
                else:
                    todo.extend(parents)
            self.lineages[tip] = (seen, problems)
        return self.lineages[tip]

    def add_reason(self, kind, ref, target, version, label, ancestry):
        scope, issues = (set(), ["Target identity is unknown."]) if version is None else self.lineage(version) if ancestry else ({version}, [])
        self.reasons.append({"id": reason_id(kind, ref, target), "kind": kind, "ref": ref,
                             "target": target, "version": version, "label": label,
                             "scope": set(scope), "issues": list(issues), "ancestry": ancestry})

    def inspect_version(self, version):
        value = {"id": version, "availability": "unknown", "issues": [], "metadata": None,
                 "description": "", "anchors": self.anchors.get(version, [])}
        candidates, parsed = [], {}
        for seal, required_kind in sorted(self.seals.get(version, set()), key=lambda item: (item[0], item[1] or "")):
            try:
                # Kind can be learned from an attached name even if its primary anchor is missing.
                tag = self.reader.read(seal, "tag")
                raw = core.decode_json(tag.split(b"\n\n", 1)[1])
                kind = required_kind or raw["kind"]
                if kind not in ("development", "recovery"):
                    raise core.Error("Unknown recorded kind.")
                if (seal, kind) not in parsed:
                    parsed[seal, kind] = core.parse_capture(self.root, version, tag, kind, reader=self.reader)
                candidates.append(parsed[seal, kind])
            except (core.Error, ValueError, TypeError, KeyError, IndexError, OSError) as exc:
                value["issues"].append("Capture evidence: " + str(exc))
        for raw in self.evidence.get(version, set()):
            try:
                metadata = core.decode_json(raw.split("\n\n", 1)[1])
                candidates.append(core.parse_capture(self.root, version, raw.encode(), metadata["kind"], reader=self.reader))
            except (core.Error, ValueError, KeyError, TypeError, OSError) as exc:
                value["issues"].append("Detached released evidence: " + str(exc))
        if not value["anchors"]:
            value["issues"].append("Capture protection was removed by an explicit release; ordinary PVM retrieval is unavailable. Physical objects may still exist."
                                   if version in self.evidence else "Prototype capture reference missing or not observed; other commitments are not thereby ended.")
        _, commit_error = self.commit(version)
        if commit_error:
            value["availability"] = "unavailable"
            value["issues"].append(commit_error)
        elif not candidates:
            value["issues"].append("Recorded scope cannot be established; object presence alone is insufficient.")
        elif any(candidate != candidates[0] for candidate in candidates):
            value["issues"].append("Conflicting capture interpretations; no scope chosen.")
        else:
            tree, value["description"], value["metadata"] = candidates[0]
            try:
                entries = core.capture_entries(self.root, tree, value["metadata"], reader=self.reader)
                self.reader.verify_payloads(entries)
                value["availability"] = "available"
            except (core.Error, OSError, ValueError, UnicodeError) as exc:
                value["availability"] = "unavailable"
                value["issues"].append(str(exc))
        return value

    def read_operations(self):
        # Existing validators supply fixed role IDs; receipts are requirements, not new anchors.
        for filename in RECEIPTS:
            data = self.observed[3][filename]
            if data is None:
                continue
            try:
                raw = core.decode_json(data)
                versions, prepared = set(), set()
                if filename == "restore.json":
                    raw = restoration.validate_operation(raw)
                    versions.update(v for v in (raw["source"], raw["base"], raw["protection"], *raw["recoveries"]) if v)
                elif filename == "merge.json":
                    raw = merging.validate_work_source(self.root, merging.validate_operation(raw))
                    versions.update([raw["receiving"], raw["source"], raw["ancestor"], *raw["recoveries"]])
                    if raw["work"]:
                        versions.update(raw["work"]["capture"]["recoveries"])
                        protection = raw["work"]["capture"]["protection"]
                        if protection:
                            versions.add(protection)
                    if raw["completion"]:
                        versions.add(raw["completion"]["new"])
                        prepared.add(raw["completion"]["new"])
                        if raw["state"] not in merging.TERMINAL:
                            self.add_seal(raw["completion"]["new"], raw["completion"]["seal"], "development")
                elif filename == "branch-rename.json":
                    raw = branches.validate_rename(raw)
                    versions.add(raw["tip"])
                else:
                    raw = core.validate_prepared_record(raw)
                    versions.add(raw["new"])
                    prepared.add(raw["new"])
                    if raw["old"] is not None:
                        versions.add(raw["old"])
                    self.add_seal(raw["new"], raw["seal"], "development")
                state = raw.get("state", "prepared")
                self.operations.append({"file": filename, "state": state, "versions": versions,
                                        "pending": state not in ("completed", "stopped", "cancelled"), "prepared": prepared})
            except (core.Error, ValueError, TypeError, KeyError, OSError) as exc:
                self.issues.append(filename + ": pending-operation evidence unreadable; dependencies unknown: " + str(exc))

    def select_name(self, label):
        matches = [r for r in self.reasons if r["kind"] in ("name", "branch") and any(branches.key(alias) == branches.key(label) for alias in r.get("aliases", [r["label"]]))]
        if len(matches) != 1 or matches[0]["version"] is None:
            raise core.Error("No unambiguous observed name or recorded branch position. Inspect retention or use --id.")
        return matches[0]["version"]

    def check(self):
        if observation(self.root) != self.observed:
            raise core.Error("Retention evidence changed during inspection; retry. No complete report produced.")

    def storage(self):
        result = core.git(self.root, "count-objects", "-v", check=False)
        return result.returncode, result.stdout.decode("utf-8", "replace"), result.stderr.decode("utf-8", "replace")
