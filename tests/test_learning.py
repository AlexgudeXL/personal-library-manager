"""Test evidence-based learning assessments through the real local CLI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"


class LearningTests(unittest.TestCase):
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
        self.state = self.work / "learning.json"
        self.patch = self.base / "assessments.json"
        self.cli("library", "init-workspace", "--root", self.root, "--batch-size", 1)
        self.refresh()

    def cli(self, script, *args, ok=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / (script + ".py")), *map(str, args),
             "--workspace", str(self.work)], capture_output=True, text=True,
            encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"},
        )
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        if not ok:
            self.assertTrue(result.stderr.startswith(("Error:", "usage:")), result.stderr)
        return result

    def refresh(self):
        self.cli("library", "refresh-workspace")

    def learning(self, *args, ok=True):
        result = self.cli("learning", *args, ok=ok)
        return json.loads(result.stdout) if ok else result

    def assessment(self):
        return {
            "difficulty": "L2", "confidence": "high",
            "prerequisites": [{"topic": "矩阵运算", "importance": "required"},
                              {"topic": "Proof writing", "importance": "recommended"}],
            "topics": ["Eigenvalues", "Inner products"], "background": "First-year university mathematics",
            "rationale": "The reviewed synthetic contents introduce foundational linear algebra.",
            "evidence": [{"source": "toc", "detail": "Test fixture: chapters introduce vector spaces."}],
        }

    def merge(self, updates, ok=True):
        self.patch.write_text(json.dumps({"schema": 1, "books": updates}, ensure_ascii=False),
                              encoding="utf-8")
        return self.learning("merge-assessments", "--updates", self.patch, ok=ok)

    def show(self, sha=None):
        return self.learning("show", "--sha256", sha or self.sha)

    def test_legacy_workspace_has_pending_books_without_creating_learning_state(self):
        result = self.learning("pending")
        self.assertEqual(result["pending_total"], 1)
        self.assertEqual(result["selected"][0]["sha256"], self.sha)
        self.assertIsNone(self.show()["assessment"])
        self.assertFalse(self.state.exists())

    def test_assessment_persists_without_changing_existing_state(self):
        self.cli("reading", "progress", "--sha256", self.sha, "--percent", 25)
        before = {name: (self.work / name).read_bytes() for name in
                  ("profile.json", "inventory.json", "classifications.json", "reading.json")}
        self.merge({self.sha: self.assessment()})
        self.assertEqual(self.show()["assessment"], self.assessment())
        self.assertEqual(self.learning("pending")["pending_total"], 0)
        self.assertEqual(self.learning("pending", "--review")["review_total"], 0)
        for name, value in before.items():
            self.assertEqual((self.work / name).read_bytes(), value)
        self.assertEqual(self.book.read_bytes(), b"synthetic algebra")

    def test_unknown_is_distinct_from_explicit_no_prerequisites(self):
        assessment = {"difficulty": None, "confidence": "low", "prerequisites": None,
                      "topics": None, "background": None, "rationale": "Insufficient evidence",
                      "evidence": []}
        self.merge({self.sha: assessment})
        result = self.learning("pending", "--review")
        self.assertEqual((result["pending_total"], result["review_total"]), (0, 1))
        self.assertIsNone(self.show()["assessment"]["prerequisites"])
        revised = self.assessment()
        revised["prerequisites"] = []
        self.merge({self.sha: revised})
        self.assertEqual(self.show()["assessment"]["prerequisites"], [])
        self.assertEqual(self.learning("pending", "--review")["review_total"], 0)

    def test_partial_unknown_fields_are_held_for_review(self):
        assessment = self.assessment()
        assessment["prerequisites"] = None
        assessment["confidence"] = "medium"
        self.merge({self.sha: assessment})
        self.assertEqual(self.learning("pending", "--review")["review_total"], 1)

    def test_low_confidence_and_missing_evidence_limits(self):
        assessment = self.assessment()
        assessment["evidence"] = [{"source": "filename", "detail": "algebra.mobi"}]
        for confidence in ("high", "medium"):
            assessment["confidence"] = confidence
            self.merge({self.sha: assessment}, ok=False)
            self.assertFalse(self.state.exists())
        assessment["confidence"] = "low"
        self.merge({self.sha: assessment})
        self.assertEqual(self.learning("pending", "--review")["review_total"], 1)
        saved = self.state.read_bytes()
        assessment["evidence"] = []
        self.merge({self.sha: assessment}, ok=False)
        self.assertEqual(self.state.read_bytes(), saved)

    def test_invalid_batch_does_not_partially_overwrite_previous_assessment(self):
        other = self.root / "other.mobi"
        other.write_bytes(b"another book")
        other_sha = hashlib.sha256(other.read_bytes()).hexdigest()
        self.refresh()
        self.merge({self.sha: self.assessment()})
        before = self.state.read_bytes()
        revised = self.assessment()
        revised["difficulty"] = "L3"
        invalid = [
            {"difficulty": "L6"}, {"confidence": "unknown"}, {"evidence": [{"source": "invented", "detail": "x"}]},
            {"topics": ["Eigenvalues", " eigenvalues "]},
            {"prerequisites": [{"topic": "calculus", "importance": "optional"}]},
            {"prerequisites": [{"topic": "calculus", "importance": "required"},
                               {"topic": " calculus ", "importance": "recommended"}]},
            {"background": ""}, {"rationale": " "}, {"difficulty": None, "confidence": "high"},
            {"extra_field": "unexpected"},
        ]
        for patch in invalid:
            with self.subTest(patch=patch):
                other_record = {**self.assessment(), **patch}
                self.merge({self.sha: revised, other_sha: other_record}, ok=False)
                self.assertEqual(self.state.read_bytes(), before)

    def test_distinct_hash_queue_is_bounded_and_supports_offset(self):
        (self.root / "duplicate.mobi").write_bytes(self.book.read_bytes())
        (self.root / "other.mobi").write_bytes(b"other book")
        self.refresh()
        first = self.learning("pending")
        second = self.learning("pending", "--offset", 1)
        self.assertEqual(first["pending_total"], 2)
        self.assertEqual(len(first["selected"]), 1)
        self.assertNotEqual(first["selected"][0]["sha256"], second["selected"][0]["sha256"])
        self.learning("pending", "--offset", -1, ok=False)

    def test_rename_absence_and_content_change_keep_distinct_histories(self):
        self.merge({self.sha: self.assessment()})
        renamed = self.root / "renamed.mobi"
        self.book.rename(renamed)
        self.refresh()
        self.assertEqual(self.learning("pending")["pending_total"], 0)
        renamed.write_bytes(b"changed edition")
        self.refresh()
        self.assertFalse(self.show()["present"])
        self.assertEqual(self.show()["assessment"], self.assessment())
        self.assertEqual(self.learning("pending")["pending_total"], 1)
        sha = self.learning("pending")["selected"][0]["sha256"]
        self.assertIsNone(self.show(sha)["assessment"])
        self.merge({self.sha: self.assessment()}, ok=False)

    def test_unknown_hash_and_malformed_state_fail_closed(self):
        self.merge({"0" * 64: self.assessment()}, ok=False)
        self.assertFalse(self.state.exists())
        self.state.write_text('{"schema":99,"books":{}}', encoding="utf-8")
        before = self.state.read_bytes()
        self.merge({self.sha: self.assessment()}, ok=False)
        self.assertEqual(self.state.read_bytes(), before)

    def test_report_cannot_overwrite_state_or_source(self):
        self.cli("library", "catalog", "--out", self.state, ok=False)
        self.learning("pending", "--out", self.work / "classifications.json", ok=False)
        self.learning("pending", "--out", self.book, ok=False)
        self.learning("pending", "--out", self.state, ok=False)
        self.assertFalse(self.state.exists())
        report = self.base / "pending.json"
        self.cli("learning", "pending", "--out", report)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["pending_total"], 1)


if __name__ == "__main__":
    unittest.main()
