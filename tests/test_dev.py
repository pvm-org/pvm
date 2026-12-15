"""Real uv lifecycle exercises in disposable checkouts and isolated tool directories."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


SOURCE = Path(__file__).resolve().parents[1]


class DeveloperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pvm-lifecycle-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.checkout = self.base / "checkout with spaces"
        self.checkout.mkdir()
        for name in ("LICENSE", "pyproject.toml", "uv.lock", "Makefile", "bin", "pvm", "scripts", "examples", "tests"):
            source, target = SOURCE / name, self.checkout / name
            if source.is_dir():
                shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                shutil.copy2(source, target)
        # Test discovery also loads optional measurement/experiment helpers.
        # Include their source without duplicating historical reports or fixtures.
        for source in (SOURCE / "experiments").rglob("*.py"):
            target = self.checkout / source.relative_to(SOURCE)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        self.project = self.base / "ordinary project"
        self.project.mkdir()
        self.bin = self.base / "tool bin"
        self.installed = self.bin / "pvm"
        self.development = self.checkout / ".venv/bin/pvm"
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("UV_", "PVM_")) and k not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")}
        self.env.update(UV_TOOL_DIR=str(self.base / "tools"), UV_TOOL_BIN_DIR=str(self.bin),
                        UV_CACHE_DIR=str(self.base / "cache"), UV_PYTHON=sys._base_executable,
                        UV_PYTHON_DOWNLOADS="never", UV_NO_CONFIG="1",
                        PATH=os.pathsep.join((str(self.bin), str(Path(shutil.which("uv")).parent),
                                              "/usr/bin", "/bin", "/usr/sbin", "/sbin")))
        if "UV_OFFLINE" in os.environ:
            self.env["UV_OFFLINE"] = os.environ["UV_OFFLINE"]

    def run_command(self, *args, cwd=None, ok=True, input=None):
        result = subprocess.run([str(a) for a in args], cwd=cwd or self.checkout, env=self.env,
                                input=input, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def info(self, executable):
        return json.loads(self.run_command(executable, "--diagnostics", cwd=self.project).stdout)

    def test_independent_same_version_install_and_source_removal(self):
        self.run_command("make", "setup")
        self.assertFalse(self.installed.exists())
        first = self.info(self.development)
        self.run_command("make", "install")
        self.assertEqual(self.info(self.installed)["implementation"], first["implementation"])
        resource = self.checkout / "pvm/new resource.bin"
        resource.write_bytes(b"Uncommitted runtime resource\0")
        cli = self.checkout / "pvm/cli.py"
        cli.write_text(cli.read_text().replace("Version control for your files and folders", "Edited development implementation"))
        self.assertIn("Edited development implementation", self.run_command(self.development, "--help", cwd=self.project).stdout)
        self.assertNotIn("Edited development implementation", self.run_command(self.installed, "--help", cwd=self.project).stdout)
        changed = self.info(self.development)
        self.assertEqual(changed["application_version"], first["application_version"])
        self.assertNotEqual(changed["implementation"], first["implementation"])
        self.assertEqual(self.info(self.installed)["implementation"], first["implementation"])
        self.run_command("make", "install")
        installed = self.info(self.installed)
        self.assertEqual(installed["implementation"], changed["implementation"])
        self.assertIn("Edited development implementation", self.run_command(self.installed, "--help", cwd=self.project).stdout)
        self.assertEqual(installed["context"], "installed")
        package = Path(installed["package"])
        self.assertNotEqual(resource.stat().st_ino, (package / resource.name).stat().st_ino)
        self.checkout.rename(self.base / "moved checkout")
        shutil.rmtree(self.base / "moved checkout")
        self.assertEqual(self.info(self.installed)["implementation"], changed["implementation"])
        self.run_command("uv", "tool", "uninstall", "pvm", cwd=self.base)
        self.assertFalse(os.path.lexists(self.installed))

    def test_shell_context_multiple_checkouts_and_uninstall(self):
        self.run_command("make", "install")  # Installation does not create a development environment.
        self.assertFalse((self.checkout / ".venv").exists())
        installed = self.info(self.installed)
        (self.checkout / "pvm/development.txt").write_text("Only in this checkout.\n")
        self.run_command("make", "setup")
        current = self.info(self.development)
        shell = self.run_command("make", "dev", input=f'cd "{self.project}"\npvm --version\nexit\n')
        self.assertIn(current["implementation_short"], shell.stdout)
        self.assertEqual(self.info(self.installed)["implementation"], installed["implementation"])
        other = self.base / "second checkout"
        shutil.copytree(self.checkout, other, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
        (other / "pvm/development.txt").write_text("Only in the second checkout.\n")
        self.run_command("make", "setup", cwd=other)
        second = self.info(other / ".venv/bin/pvm")
        self.assertNotEqual(second["implementation"], current["implementation"])
        self.assertEqual(self.info(self.development)["implementation"], current["implementation"])
        focused = self.run_command("make", "test", "TEST=whole_loop")
        self.assertIn("Ran 1 test", focused.stderr)
        unmatched = self.run_command("make", "test", "TEST=typo_no_such_test", ok=False)
        self.assertIn("No tests matched", unmatched.stderr)
        self.run_command("make", "uninstall")
        self.run_command("make", "uninstall")
        self.assertFalse(os.path.lexists(self.installed))
        self.assertEqual(self.info(self.development)["implementation"], current["implementation"])

    def test_version_only_change_and_stale_metadata_refusal(self):
        self.run_command("make", "setup")
        self.run_command("make", "install")
        before = self.info(self.development)
        # A patch bump advances both development and prerelease designations.
        # A bare dev bump from an alpha sorts backwards and uv correctly refuses.
        self.run_command("make", "version", "BUMP=patch")
        after = self.info(self.development)
        self.assertNotEqual(after["application_version"], before["application_version"])
        self.assertEqual(after["implementation"], before["implementation"])
        self.assertEqual(self.info(self.installed)["application_version"], before["application_version"])
        project = self.checkout / "pyproject.toml"
        project.write_text(project.read_text().replace(after["application_version"], "0.9.0.dev5"))
        result = self.run_command(self.development, "--version", cwd=self.project, ok=False)
        self.assertIn("Packaging metadata changed", result.stderr)
        self.run_command("make", "setup")
        self.assertEqual(self.info(self.development)["implementation"], before["implementation"])
        self.assertEqual(self.info(self.development)["application_version"], "0.9.0.dev5")

    def test_foreign_entries_and_legacy_migration_with_failed_build(self):
        self.bin.mkdir()
        for kind in ("file", "directory", "foreign link", "broken link"):
            with self.subTest(kind=kind):
                if kind == "file":
                    self.installed.write_text("Do not replace.\n")
                elif kind == "directory":
                    self.installed.mkdir()
                else:
                    self.installed.symlink_to(SOURCE / "bin/pvm" if kind == "foreign link" else self.base / "missing")
                before = self.installed.lstat()
                self.run_command("make", "install", ok=False)
                self.run_command("make", "uninstall", ok=False)
                self.assertEqual(self.installed.lstat().st_ino, before.st_ino)
                if kind == "directory":
                    self.installed.rmdir()
                else:
                    self.installed.unlink()
        self.installed.symlink_to(self.checkout / "bin/pvm")
        project = self.checkout / "pyproject.toml"
        valid = project.read_text()
        project.write_text(valid.replace('build-backend = "uv_build"', 'build-backend = "missing_backend"'))
        self.run_command("make", "install", ok=False)
        self.assertEqual(self.installed.resolve(), self.checkout / "bin/pvm")
        project.write_text(valid)
        self.run_command("make", "install")
        self.assertEqual(self.info(self.installed)["context"], "installed")

    def test_failed_preparation_and_installed_tampering(self):
        diagnostic = self.run_command("make", "doctor")
        self.assertIn("not prepared", diagnostic.stdout)
        self.assertFalse((self.checkout / ".venv").exists())
        project = self.checkout / "pyproject.toml"
        valid = project.read_text()
        project.write_text("Invalid TOML [")
        self.run_command("make", "setup", ok=False)
        self.assertFalse(self.installed.exists())
        project.write_text(valid)
        self.run_command("make", "setup")
        self.run_command("make", "install")
        first = self.info(self.installed)
        package = Path(first["package"])
        (package / "unexpected-resource.bin").write_bytes(b"changed after installation")
        self.assertNotEqual(self.info(self.installed)["implementation"], first["implementation"])
        (package / "unexpected-resource.bin").unlink()
        self.assertEqual(self.info(self.installed)["implementation"], first["implementation"])
        metadata = next(package.parent.glob("pvm-*.dist-info/METADATA"))
        metadata.unlink()
        self.run_command(self.installed, "--diagnostics", cwd=self.project, ok=False)
        diagnostic = self.run_command("make", "doctor", ok=False)
        self.assertIn("unavailable", diagnostic.stdout)
        self.assertIn("package metadata is missing", diagnostic.stderr)

    def test_shared_storage_and_unknown_format_refusal(self):
        self.run_command("make", "setup")
        self.run_command("make", "install")
        self.run_command(self.installed, "init", cwd=self.project)
        (self.project / "notes.txt").write_text("Retain this.\n")
        self.run_command(self.development, "record", cwd=self.project)
        self.assertIn("No included changes", self.run_command(self.installed, "status", cwd=self.project).stdout)
        marker = self.project / ".git/pvm/project.json"
        value = json.loads(marker.read_text())
        self.assertEqual(value["format"], 1)
        value["format"] = 999
        marker.write_text(json.dumps(value))
        before = {str(p.relative_to(self.project)): p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        for executable in (self.development, self.installed):
            for command in ("status", "record"):
                result = self.run_command(executable, command, cwd=self.project, ok=False)
                self.assertIn("Unsupported PVM project format", result.stderr)
        after = {str(p.relative_to(self.project)): p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_interrupted_uv_preparation_and_installation_can_be_retried(self):
        project = self.checkout / "pyproject.toml"
        valid = project.read_text()
        marker = self.checkout / "build-paused"
        backend = self.checkout / "paused_backend.py"
        backend.write_text(
            "from pathlib import Path\nimport time\n"
            "def pause(*args, **kwargs):\n"
            "    Path(__file__).with_name('build-paused').touch()\n"
            "    time.sleep(60)\n"
            "    raise RuntimeError('Test build should have been interrupted')\n"
            "build_wheel = build_editable = pause\n")
        broken = valid.replace('requires = ["uv_build>=0.12.18,<0.13"]', 'requires = []').replace(
            'build-backend = "uv_build"', 'build-backend = "paused_backend"\nbackend-path = ["."]')
        for action in ("setup", "install"):
            project.write_text(broken)
            process = subprocess.Popen(["make", action], cwd=self.checkout, env=self.env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                       start_new_session=True)
            try:
                deadline = time.monotonic() + 15
                while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(marker.exists(), "uv did not reach the controlled build boundary")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate(timeout=10)
            project.write_text(valid)
            marker.unlink()
            if action == "setup":
                self.assertFalse(self.installed.exists())
                self.run_command("make", "setup")
                self.run_command("make", "install")
                installed = self.info(self.installed)
            else:
                self.assertEqual(self.info(self.installed)["implementation"], installed["implementation"])
                self.run_command("make", "install")
                self.assertEqual(self.info(self.installed)["implementation"], installed["implementation"])

    def test_demo_keeps_disposable_project(self):
        self.env["TMPDIR"] = str(self.base)
        result = self.run_command("uv", "run", "python", "examples/first_loop.py", "--keep")
        report = json.loads(result.stdout)
        example = Path(report["example_directory"])
        self.assertEqual(example.parent, self.base)
        self.assertFalse(report["disposable_projects_removed"])
        self.assertEqual(report["observations"]["retrieved_matches_original"], True)
        self.assertEqual(report["observations"]["copy_has_no_management_state"], True)
        self.assertFalse((example / "First draft copy/.git").exists())
        self.assertEqual((example / "First draft copy/intro.txt").read_bytes(), b"First introduction.\r\n")
        print(f"Integrated CLI example verified: {len(report['commands'])} commands; retained destination and exact retrieved contents checked; fixture removed by test cleanup.", flush=True)


if __name__ == "__main__":
    unittest.main()
