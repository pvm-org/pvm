"""One read pass over immutable Git objects; no references, policies, or persistent cache."""
from collections import OrderedDict
from contextlib import suppress
import hashlib
import subprocess
import tempfile

from . import core

CHUNK = 64 * 1024
CACHE_BYTES = 4 * 1024 * 1024


class Reader:
    """Own a lazy batch process. Cache bounded metadata, never file payload bytes.

    Successful blob verification is reused only until this reader closes. Callers
    must establish their own mutable observation and never carry this scope across
    a working write or reference publication.
    """
    def __init__(self, root):
        self.root = root
        self.process = self.errors = None
        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.verified = set()
        self.closed = False

    def __enter__(self):
        if self.closed:
            raise core.Error("The object read pass has ended.")
        return self

    def __exit__(self, kind, value, traceback):
        try:
            self._close(check=kind is None)
        finally:
            self.closed = True
            self.cache.clear()
            self.verified.clear()
            self.cache_bytes = 0

    def _start(self):
        if self.closed:
            raise core.Error("The object read pass has ended.")
        if self.process is None:
            command, env = core.git_command(self.root, "cat-file", "--batch")
            self.errors = tempfile.TemporaryFile()
            try:
                self.process = subprocess.Popen(command, cwd=self.root, env=env,
                                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                stderr=self.errors)
            except BaseException:
                self.errors.close()
                self.errors = None
                raise

    def _close(self, check=False):
        process, errors = self.process, self.errors
        self.process = self.errors = None
        if process is None:
            return
        problem = None
        try:
            if check:
                try:
                    process.stdin.close()
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    problem = "Git's object reader did not finish cleanly."
            if process.poll() is None:
                process.kill()
            process.wait()
            if check and process.stdout.read(1):
                problem = "Unexpected trailing output from Git's object reader."
            errors.seek(0)
            detail = errors.read(4096).decode("utf-8", "replace").strip()
            if process.returncode or detail:
                problem = "Git's object reader failed" + (": " + detail if detail else ".")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            for stream in (process.stdin, process.stdout, errors):
                with suppress(OSError):
                    stream.close()
        if check and problem:
            raise core.Error(problem)

    def _request(self, identity, kind, keep):
        """Consume and hash one complete frame; a broken stream is never reused."""
        core.oid(identity)
        self._start()
        try:
            self.process.stdin.write((identity + "\n").encode("ascii"))
            self.process.stdin.flush()
            header = self.process.stdout.readline(256)
            if header == (identity + " missing\n").encode():
                raise core.Error("Recorded object is unavailable: " + identity)
            fields = header.rstrip(b"\n").split(b" ")
            if (not header.endswith(b"\n") or len(fields) != 3 or fields[0] != identity.encode()
                    or fields[1] != kind.encode() or not fields[2].isdigit()):
                raise core.Error("Invalid Git object response (identity, type, or size): " + identity)
            size = int(fields[2])
            digest = hashlib.sha1(kind.encode() + b" " + str(size).encode() + b"\0")
            remaining, parts = size, []
            while remaining:
                data = self.process.stdout.read(min(CHUNK, remaining))
                if not data:
                    raise core.Error("Truncated recorded object: " + identity)
                remaining -= len(data)
                digest.update(data)
                if keep:
                    parts.append(data)
            if self.process.stdout.read(1) != b"\n":
                raise core.Error("Truncated Git object frame: " + identity)
            if digest.hexdigest() != identity:
                raise core.Error("Recorded object bytes failed their Git identity check: " + identity)
            return b"".join(parts) if keep else None
        except (OSError, ValueError) as exc:
            self._close()
            raise core.Error("Git could not read recorded object: " + identity) from exc
        except BaseException:
            self._close()
            raise

    def read(self, identity, kind):
        """Read metadata. Raw trees/tags/commits share one byte-bounded LRU."""
        if self.closed:
            raise core.Error("The object read pass has ended.")
        if kind not in ("tree", "tag", "commit"):
            raise core.Error("File payloads must be streamed through verification.")
        key = (core.oid(identity), kind)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        data = self._request(identity, kind, keep=True)
        if len(data) <= CACHE_BYTES:
            while self.cache and self.cache_bytes + len(data) > CACHE_BYTES:
                _, previous = self.cache.popitem(last=False)
                self.cache_bytes -= len(previous)
            self.cache[key] = data
            self.cache_bytes += len(data)
        return data

    def verify_payloads(self, entries):
        if self.closed:
            raise core.Error("The object read pass has ended.")
        for _, identity in core.files_only(entries).values():
            if identity not in self.verified:
                self._request(identity, "blob", keep=False)
                self.verified.add(identity)

    def tree(self, identity):
        """Decode Git's SHA-1 tree framing; shared core validation checks paths/modes."""
        raw, offset, children = self.read(identity, "tree"), 0, []
        try:
            while offset < len(raw):
                space = raw.index(b" ", offset)
                end = raw.index(b"\0", space + 1)
                mode = raw[offset:space].decode("ascii")
                name = raw[space + 1:end].decode("utf-8")
                child = raw[end + 1:end + 21]
                if len(child) != 20:
                    raise ValueError("truncated tree identity")
                mode = "040000" if mode == "40000" else mode
                children.append((name, mode, "tree" if mode == "040000" else "blob", child.hex()))
                offset = end + 21
        except (ValueError, UnicodeError) as exc:
            raise core.Error("Recorded tree is malformed or outside supported UTF-8 scope.") from exc
        return children
