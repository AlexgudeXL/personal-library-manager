"""Regression checks for synthetic fixture and benchmark tooling."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


class BenchmarkTests(unittest.TestCase):
    def cli(self, script, *args, ok=True):
        result = subprocess.run([sys.executable, str(BENCH / script), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8", timeout=120,
                                env={**os.environ, "PYTHONUTF8": "1"})
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_deterministic_mixed_fixtures_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "first", Path(tmp) / "second"
            for path in (first, second):
                self.cli("generate_dataset.py", "--output", path, "--books", 25)
            initial = (first / "manifest.json").read_bytes()
            self.assertEqual(initial, (second / "manifest.json").read_bytes())
            data = json.loads(initial)
            self.assertEqual(data["unique_books"], 25)
            self.assertEqual(data["physical_files"], 26)
            self.assertEqual({x["kind"] for x in data["books"]}, {"epub", "broken_epub", "placeholder"})
            self.assertEqual({x["language"] for x in data["books"]}, {"en", "zh", "fr"})
            self.cli("generate_dataset.py", "--output", first, "--books", 30, ok=False)
            self.assertEqual(initial, (first / "manifest.json").read_bytes())
            self.cli("generate_dataset.py", "--output", Path(tmp) / "too-many",
                     "--books", 10001, ok=False)
            self.assertFalse((Path(tmp) / "too-many").exists())

    def test_mixed_smoke_copy_and_report_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            result = self.cli("run_benchmark.py", "--books", 25, "--copy", "--report", report)
            saved = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(saved, json.loads(result.stdout))
            self.assertEqual(saved["result"], "passed")
            self.assertEqual(saved["pending_after_refresh"], 4)
            self.assertEqual(saved["review_after_refresh"], 1)
            self.assertEqual(saved["historical_labels_preserved"], 25)
            self.assertTrue(saved["copy_verified"])
            original = report.read_bytes()
            self.cli("run_benchmark.py", "--books", 10, "--report", report, ok=False)
            self.assertEqual(original, report.read_bytes())

    def test_fast_profile_preview(self):
        result = self.cli("run_benchmark.py", "--books", 10, "--profile", "fast", "--scan-mode", "fast")
        data = json.loads(result.stdout)
        self.assertEqual(data["profile"], "fast")
        self.assertEqual(data["scan_mode"], "fast")
        self.assertEqual(data["scan_counts"]["initial_scan"]["reused_hashes"], 0)
        self.assertEqual(data["plan_copies"], 8)
        self.assertFalse(data["copy_verified"])

    def test_learning_benchmark_smoke_and_observable_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            report = base / "learning.json"
            preview = base / "demo-vault"
            result = self.cli("run_learning_benchmark.py", "--books", 10, "--profile", "fast",
                              "--report", report, "--obsidian-preview", preview)
            data = json.loads(result.stdout)
            self.assertEqual(data, json.loads(report.read_text(encoding="utf-8")))
            self.assertEqual(data["result"], "passed")
            self.assertEqual(data["unique_books_initial"], 10)
            self.assertEqual(data["planned_steps"], 8)
            self.assertEqual(data["unresolved_goals"], 2)
            self.assertEqual(data["recorded_minutes"], 155)
            self.assertEqual(data["recorded_sessions"], 11)
            self.assertEqual(data["historical_minutes"], 15)
            self.assertTrue(data["manual_note_preserved"])
            self.assertTrue(data["export_verified"])
            self.assertTrue(data["sources_verified"])
            self.assertTrue((preview / "Dashboard.md").is_file())
            self.assertFalse((preview / ".plm-export.json").exists())
            before = report.read_bytes()
            self.cli("run_learning_benchmark.py", "--books", 10, "--report", report, ok=False)
            self.assertEqual(report.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
