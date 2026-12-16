"""Contract tests for the isolated, synthetic Obsidian export benchmark."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


BENCH = Path(__file__).resolve().parents[1] / "benchmarks" / "run_export_benchmark.py"


class ExportBenchmarkTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, str(BENCH), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PYTHONUTF8": "1"}, timeout=120)

    def test_isolated_export_reports_checked_scenarios(self):
        result = self.cli("--notes", 10)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["result"], "passed")
        self.assertTrue(data["synthetic_only"])
        self.assertEqual(data["scope"], "publish_notes")
        self.assertEqual(data["generated_notes"], 10)
        self.assertEqual(data["initial_payload_bytes"], 10240)
        self.assertFalse(data["profile_enabled"])
        for name, expected in (("initial", (10, 0, 0, 0)),
                               ("unchanged", (0, 0, 10, 0)),
                               ("small_update", (0, 2, 7, 1))):
            stage = data["stages"][name]
            self.assertEqual(tuple(stage[key] for key in
                                   ("created", "updated", "unchanged", "conflicts")), expected)
            self.assertEqual(stage["stale"], 0)
            self.assertTrue(stage["verified"])
            self.assertGreaterEqual(stage["seconds"], 0)
            self.assertGreaterEqual(stage["verify_seconds"], 0)
            self.assertNotIn("profile", stage)
        self.assertTrue(data["manual_note_preserved"])
        self.assertTrue(data["unmanaged_note_preserved"])
        self.assertTrue(data["workspace_preserved"])

    def test_profile_reports_work_without_exposing_paths(self):
        result = self.cli("--notes", 10, "--profile")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["profile_enabled"])
        profile = data["stages"]["unchanged"]["profile"]
        self.assertGreater(profile["publish_notes"]["calls"], 0)
        self.assertGreater(profile["publish_notes"]["cumulative_seconds"], 0)
        for key in ("path_stat", "path_lstat", "path_resolve", "path_read_bytes",
                    "checked_path", "reject_links", "checksum", "replace_bytes"):
            self.assertGreaterEqual(profile[key]["calls"], 0)
            self.assertGreaterEqual(profile[key]["cumulative_seconds"], 0)
        self.assertEqual(data["stages"]["small_update"]["conflicts"], 1)
        self.assertNotIn("plm-export-bench-", result.stdout)

    def test_shared_parent_checks_scale_with_directories_not_notes(self):
        result = self.cli("--notes", 200, "--profile")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        for name in ("initial", "unchanged", "small_update"):
            with self.subTest(stage=name):
                stage = data["stages"][name]
                self.assertTrue(stage["verified"])
                profile = stage["profile"]
                # Four managed directories. A few extra checks for writes are
                # fine, but resolving every individual note defeats batching.
                self.assertLessEqual(profile["path_resolve"]["calls"], 20)
                self.assertLessEqual(profile["path_mkdir"]["calls"], 20)
                if name != "initial":
                    # Full content validation, never an mtime/size shortcut.
                    self.assertGreaterEqual(profile["path_read_bytes"]["calls"], 200)

    def test_refuses_out_of_range_counts(self):
        for count in (9, 50001):
            with self.subTest(count=count):
                result = self.cli("--notes", count)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('"result": "passed"', result.stdout)


if __name__ == "__main__":
    unittest.main()
