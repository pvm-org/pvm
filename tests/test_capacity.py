"""Validate optional qualification mechanics without adding large benchmarks to the gate."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("capacity_measure", ROOT / "experiments/capacity/measure.py")
capacity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capacity)


class CapacityMeasurementTests(unittest.TestCase):
    def test_worker_keeps_cli_exit_status_and_separates_process_resources(self):
        with tempfile.TemporaryDirectory(prefix="pvm-capacity-worker-") as temporary:
            root = Path(temporary)
            metrics = root / "metrics.json"
            command = [sys.executable, str(ROOT / "experiments/capacity/worker.py"), str(metrics)]
            result = subprocess.run(command + ["status"], cwd=root, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("pvm:", result.stderr)
            failed = json.loads(metrics.read_text())
            self.assertGreater(failed["pvm_peak_rss_bytes"], 0)
            result = subprocess.run(command + ["init"], cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Initialized:", result.stdout)
            measured = json.loads(metrics.read_text())
            self.assertGreater(measured["pvm_peak_rss_bytes"], 0)
            self.assertGreater(measured["child_max_rss_bytes"], 0)
            self.assertGreater(measured["children_cpu_seconds"], 0)
            self.assertIn("not simultaneous sum", measured["rss_units"])

    def test_independent_inventory_detects_content_structure_and_property_changes(self):
        with tempfile.TemporaryDirectory(prefix="pvm-capacity-oracle-") as temporary:
            root = Path(temporary)
            (root / "Empty").mkdir()
            (root / "Opaque").write_bytes(b"\0\xfforiginal")
            (root / ".git").mkdir()
            (root / ".git/marker").write_text("private")
            original = capacity.inventory(root)
            self.assertEqual(set(original), {"Empty", "Opaque"})
            self.assertIn(".git/marker", capacity.inventory(root, management=True))
            (root / "Opaque").write_bytes(b"\0\xffmodified")
            self.assertNotEqual(capacity.inventory(root), original)
            (root / "Opaque").write_bytes(b"\0\xfforiginal")
            (root / "Opaque").chmod(0o755)
            self.assertNotEqual(capacity.inventory(root), original)
            (root / "Empty").rmdir()
            self.assertNotEqual(capacity.inventory(root), original)

    def test_default_profiles_remain_bounded_and_payload_generation_is_deterministic(self):
        self.assertLessEqual(len(capacity.PROFILES), 12)
        for profile in capacity.PROFILES:
            self.assertLessEqual(profile["files"], 1500)
            self.assertLessEqual(profile["asset_bytes"], 128 * capacity.MIB)
            if profile.get("all_assets"):
                self.assertLessEqual(profile["files"] * profile["asset_bytes"], 256 * capacity.MIB)
        with tempfile.TemporaryDirectory(prefix="pvm-capacity-data-") as temporary:
            first, second = Path(temporary)/"A", Path(temporary)/"B"
            capacity.write_asset(first, capacity.MIB + 31, 7)
            capacity.write_asset(second, capacity.MIB + 31, 7)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(first.stat().st_size, capacity.MIB + 31)
            capacity.write_asset(second, capacity.MIB + 31, 8)
            self.assertNotEqual(first.read_bytes(), second.read_bytes())
