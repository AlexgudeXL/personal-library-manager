"""Real CLI regression tests for persistent reading records."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "books"
        self.root.mkdir()
        self.work = self.base / "workspace"
        self.book = self.root / "algebra.mobi"
        self.book.write_bytes(b"synthetic algebra")
        self.sha = hashlib.sha256(self.book.read_bytes()).hexdigest()
        self.state = self.work / "reading.json"
        self.labels = self.work / "classifications.json"
        self.cli("library", "init-workspace", "--root", self.root)
        self.refresh()

    def cli(self, script, *args, ok=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / (script + ".py")), *map(str, args),
             "--workspace", str(self.work)],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        return result

    def refresh(self):
        self.cli("library", "refresh-workspace")

    def read(self, *args, ok=True):
        result = self.cli("reading", *args, ok=ok)
        if not ok:
            self.assertTrue(result.stderr.startswith(('Error:', 'usage:')), result.stderr)
        return json.loads(result.stdout) if ok else result

    def record(self, *args, ok=True):
        return self.read("progress", "--sha256", self.sha, *args, ok=ok)

    def show(self):
        return self.read("show", "--sha256", self.sha)

    def test_legacy_workspace_read_does_not_create_state(self):
        self.assertEqual(self.read("summary")["tracked_books"], 0)
        self.assertIsNone(self.show()["progress"])
        self.assertFalse(self.state.exists())

    def test_page_progress_persists_and_reuses_explicit_total(self):
        self.record("--page", 30, "--total", 120)
        self.assertEqual(self.show()["progress"]["percent"], 25)
        self.record("--page", 60)
        progress = self.show()["progress"]
        self.assertEqual((progress["unit"], progress["current"], progress["total"],
                          progress["percent"]), ("page", 60, 120, 50))

    def test_chapter_and_percent_do_not_invent_totals(self):
        self.record("--chapter", 3)
        self.assertIsNone(self.show()["progress"]["percent"])
        self.record("--chapter", 3, "--total", 12)
        self.assertEqual(self.show()["progress"]["percent"], 25)
        self.record("--percent", 42.5)
        self.assertEqual(self.show()["progress"]["percent"], 42.5)
        self.assertIsNone(self.show()["progress"]["total"])

    def test_invalid_progress_cannot_overwrite_saved_progress(self):
        self.record("--page", 5, "--total", 10)
        before = self.state.read_bytes()
        for args in [("--page", 11), ("--page", -1), ("--chapter", 1, "--total", 0),
                     ("--percent", "nan"), ("--percent", "inf"), ("--percent", 101),
                     ("--percent", 25, "--total", 99), ("--page", 1, "--chapter", 2)]:
            with self.subTest(args=args):
                self.record(*args, ok=False)
                self.assertEqual(self.state.read_bytes(), before)

    def test_progress_is_independent_of_label_status(self):
        patch = self.base / "patch.json"
        patch.write_text(json.dumps({"books": {self.sha: {"status": "reference"}}}), encoding="utf-8")
        self.cli("library", "merge-labels", "--updates", patch)
        before = self.labels.read_bytes()
        self.record("--percent", 100)
        self.assertEqual(self.show()["status"], "reference")
        self.assertEqual(self.labels.read_bytes(), before)

    def test_sessions_log_date_note_and_minutes_once_per_id(self):
        self.read("session", "--sha256", self.sha, "--minutes", 45, "--date", "2025-01-02",
                  "--note", "线性代数", "--session-id", "session-a")
        self.read("session", "--sha256", self.sha, "--minutes", 15, "--date", "2025-01-03",
                  "--session-id", "session-b")
        before = self.state.read_bytes()
        self.read("session", "--sha256", self.sha, "--minutes", 45, "--date", "2025-01-02",
                  "--note", "线性代数", "--session-id", "session-a")
        self.assertEqual(self.state.read_bytes(), before)
        self.read("session", "--sha256", self.sha, "--minutes", 46, "--date", "2025-01-02",
                  "--note", "线性代数", "--session-id", "session-a", ok=False)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(self.show()["sessions"][0]["note"], "线性代数")
        summary = self.read("summary")
        self.assertEqual((summary["tracked_books"], summary["session_count"],
                          summary["total_minutes"]), (1, 2, 60))

    def test_invalid_session_does_not_create_state(self):
        for args in [("--minutes", 0), ("--minutes", -15), ("--minutes", 1441),
                     ("--minutes", 30, "--date", "2025-02-30"), ("--minutes", 30, "--date", "20250102"),
                     ("--minutes", 30, "--session-id", "bad/id")]:
            with self.subTest(args=args):
                self.read("session", "--sha256", self.sha, *args, ok=False)
                self.assertFalse(self.state.exists())

    def test_rename_duplicate_absence_and_return_preserve_history(self):
        self.record("--percent", 50)
        renamed = self.root / "renamed.mobi"
        self.book.rename(renamed)
        self.book.write_bytes(b"synthetic algebra")
        self.refresh()
        self.assertEqual(self.read("summary")["tracked_books"], 1)
        self.assertEqual(self.show()["progress"]["percent"], 50)
        renamed.unlink()
        self.book.unlink()
        self.refresh()
        self.assertFalse(self.show()["present"])
        self.assertEqual(self.show()["progress"]["percent"], 50)
        self.book.write_bytes(b"modified content")
        new_sha = hashlib.sha256(self.book.read_bytes()).hexdigest()
        self.refresh()
        self.assertIsNone(self.read("show", "--sha256", new_sha)["progress"])
        self.book.write_bytes(b"synthetic algebra")
        self.refresh()
        self.assertTrue(self.show()["present"])
        self.assertEqual(self.show()["progress"]["percent"], 50)

    def test_unknown_hash_is_rejected(self):
        self.read("progress", "--sha256", "0" * 64, "--percent", 25, ok=False)
        self.assertFalse(self.state.exists())

    def test_invalid_saved_state_is_not_silently_replaced(self):
        self.state.write_text('{"schema": 99, "books": {}}', encoding="utf-8")
        before = self.state.read_bytes()
        self.record("--percent", 50, ok=False)
        self.assertEqual(self.state.read_bytes(), before)

    def test_report_cannot_overwrite_reading_state(self):
        self.cli("library", "catalog", "--out", self.state, ok=False)
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
