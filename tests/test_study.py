"""Integration tests for evidence-aware, local learning paths."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"


class StudyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "books"
        self.root.mkdir()
        self.work = self.base / "work"
        self.state = self.work / "study.json"
        self.hashes = {}
        for name in ("algebra", "calculus", "operators", "cycle", "uncertain", "missing"):
            data = name.encode()
            (self.root / (name + ".mobi")).write_bytes(data)
            self.hashes[name] = hashlib.sha256(data).hexdigest()
        self.cli("library", "init-workspace", "--root", self.root)
        self.refresh()
        self.assessments = {
            self.hashes["algebra"]: self.assess("Linear algebra", [], "L2"),
            self.hashes["calculus"]: self.assess("Calculus", [], "L2"),
            self.hashes["operators"]: self.assess("Neural operators", ["Linear algebra", "Calculus"], "L4"),
            self.hashes["cycle"]: self.assess("Cyclic topic", ["Cyclic topic"], "L3"),
            self.hashes["uncertain"]: self.assess("Uncertain topic", [], "L2", "low"),
            self.hashes["missing"]: self.assess("Missing topic", ["Unowned topic"], "L3"),
        }
        self.merge()

    def assess(self, topic, required, level, confidence="high"):
        return {"difficulty": level, "confidence": confidence,
                "prerequisites": [{"topic": t, "importance": "required"} for t in required],
                "topics": [topic], "background": "Synthetic test",
                "rationale": "Synthetic fixture", "evidence": [{"source": "user", "detail": "Test fixture"}]}

    def cli(self, script, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPTS / (script + ".py")), *map(str, args),
                                 "--workspace", str(self.work)], capture_output=True, text=True,
                                encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        if not ok:
            self.assertTrue(result.stderr.startswith(("Error:", "usage:")), result.stderr)
        return result

    def study(self, *args, ok=True):
        r = self.cli("study", *args, ok=ok)
        return json.loads(r.stdout) if ok else r

    def merge(self):
        file = self.base / "assessments.json"
        file.write_text(json.dumps({"schema": 1, "books": self.assessments}), encoding="utf-8")
        self.cli("learning", "merge-assessments", "--updates", file)

    def refresh(self):
        self.cli("library", "refresh-workspace")

    def profile(self, *topics):
        args = [a for t in topics for a in ("--known-topic", t)]
        return self.study("set-profile", "--background", "Synthetic reader", *args)

    def preview(self, *topics):
        args = [a for t in topics for a in ("--goal-topic", t)]
        return self.study("preview", "--title", "Study plan", *args)

    def save(self, *args, ok=True):
        return self.study("save", "--id", "operator-plan", "--title", "Operators",
                          "--goal-topic", "Neural operators", *args, ok=ok)

    def show(self):
        return self.study("show", "--id", "operator-plan")

    def test_read_only_preview_orders_prerequisites_and_skips_unrelated_books(self):
        result = self.preview("Neural operators")
        steps = [b["sha256"] for b in result["steps"]]
        self.assertEqual(set(steps), {self.hashes[t] for t in ("algebra", "calculus", "operators")})
        self.assertEqual(steps[-1], self.hashes["operators"])
        self.assertEqual(result["unresolved_goals"], [])
        self.assertFalse(self.state.exists())

    def test_profile_uses_explicit_knowledge_and_normalized_exact_matches(self):
        self.profile(" linear ALGEBRA ")
        result = self.preview("neural OPERATORS")
        self.assertEqual([s["sha256"] for s in result["steps"]],
                         [self.hashes["calculus"], self.hashes["operators"]])
        self.assertEqual(self.preview("Linear algebra")["steps"], [])

    def test_cycle_unknown_and_missing_prerequisite_remain_unresolved(self):
        result = self.preview("Cyclic topic", "Uncertain topic", "Missing topic", "No matching topic")
        self.assertEqual(result["steps"], [])
        self.assertEqual(result["unresolved_goals"],
                         ["Cyclic topic", "Uncertain topic", "Missing topic", "No matching topic"])
        gaps = {x["topic"]: x for x in result["goal_gaps"]}
        self.assertEqual(gaps["Missing topic"]["candidates"][0]["missing_required_topics"], ["Unowned topic"])
        self.assertEqual(gaps["Cyclic topic"]["candidates"][0]["missing_required_topics"], ["Cyclic topic"])
        self.assertEqual(gaps["Uncertain topic"]["reason"], "only_review_candidates")
        self.assertEqual(gaps["No matching topic"]["reason"], "no_current_assessment_match")

    def test_reachable_alternative_selected_over_unreachable_candidate(self):
        self.assessments[self.hashes["missing"]] = self.assess("Neural operators", ["Unowned topic"], "L1")
        self.merge()
        result = self.preview("Neural operators")
        self.assertEqual(result["steps"][-1]["sha256"], self.hashes["operators"])

    def test_reading_complete_does_not_unlock_prerequisite(self):
        self.profile("Calculus")
        self.save()
        self.cli("reading", "progress", "--sha256", self.hashes["algebra"], "--percent", 100)
        steps = self.show()["steps"]
        self.assertTrue(steps[0]["read_complete"])
        self.assertFalse(steps[1]["ready"])
        self.assertEqual(steps[1]["missing_required_topics"], ["Linear algebra"])
        self.assertIsNone(self.show()["next_sha256"])
        self.profile("Calculus", "Linear algebra")
        self.assertEqual(self.show()["next_sha256"], self.hashes["operators"])

    def test_save_list_due_review_and_explicit_replace(self):
        self.save("--review-date", "2025-02-03")
        previous = self.state.read_bytes()
        self.assertEqual(self.study("list")["plans"][0]["id"], "operator-plan")
        self.assertEqual(self.study("reviews", "--on", "2025-02-02")["due"], [])
        self.assertEqual(self.study("reviews", "--on", "2025-02-03")["due"][0]["id"], "operator-plan")
        self.save(ok=False)
        self.assertEqual(self.state.read_bytes(), previous)
        self.profile("Linear algebra", "Calculus")
        self.assertEqual(len(self.show()["steps"]), 3)
        self.save("--replace")
        self.assertEqual(len(self.show()["steps"]), 1)

    def test_absent_or_changed_assessment_requires_replanning(self):
        self.save()
        (self.root / "algebra.mobi").unlink()
        self.refresh()
        steps = {s["sha256"]: s for s in self.show()["steps"]}
        self.assertFalse(steps[self.hashes["algebra"]]["present"])
        self.assertFalse(steps[self.hashes["algebra"]]["ready"])
        self.assessments[self.hashes["operators"]]["rationale"] = "Updated evidence"
        del self.assessments[self.hashes["algebra"]]
        self.merge()
        steps = {s["sha256"]: s for s in self.show()["steps"]}
        self.assertTrue(steps[self.hashes["operators"]]["assessment_changed"])
        self.assertTrue(self.show()["needs_replan"])

    def test_removed_known_topic_invalidates_saved_order(self):
        self.profile("Linear algebra", "Calculus")
        self.save()
        self.assertEqual(len(self.show()["steps"]), 1)
        self.profile("Calculus")
        result = self.show()
        self.assertFalse(result["steps"][0]["ready"])
        self.assertTrue(result["needs_replan"])

    def test_rounded_percentage_is_not_exact_read_completion(self):
        self.cli("reading", "progress", "--sha256", self.hashes["algebra"],
                 "--page", 99999, "--total", 100000)
        row = next(s for s in self.preview("Neural operators")["steps"]
                   if s["sha256"] == self.hashes["algebra"])
        self.assertEqual(row["progress"]["percent"], 100)
        self.assertFalse(row["read_complete"])

    def test_recommended_prerequisite_does_not_block_or_claim_mastery(self):
        self.assessments[self.hashes["operators"]]["prerequisites"] = [
            {"topic": "Statistics", "importance": "recommended"}]
        self.merge()
        result = self.preview("Neural operators")
        self.assertEqual(len(result["steps"]), 1)
        self.assertTrue(result["steps"][0]["ready"])
        self.assertEqual(result["steps"][0]["missing_recommended_topics"], ["Statistics"])

    def test_invalid_profile_and_plan_input_fail_without_replacing_state(self):
        self.profile("Linear algebra")
        before = self.state.read_bytes()
        self.study("set-profile", "--known-topic", "x", "--known-topic", " X ", ok=False)
        self.save("--review-date", "2025-02-30", ok=False)
        self.study("preview", "--title", "x", "--goal-topic", " ", ok=False)
        self.assertEqual(self.state.read_bytes(), before)

    def test_invalid_saved_state_and_protected_report(self):
        self.cli("library", "catalog", "--out", self.state, ok=False)
        self.study("preview", "--title", "x", "--goal-topic", "Calculus",
                   "--out", self.work / "learning.json", ok=False)
        self.assertFalse(self.state.exists())
        self.state.write_text('{"schema":99}', encoding="utf-8")
        before = self.state.read_bytes()
        self.save(ok=False)
        self.assertEqual(self.state.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
