"""Integration tests for local reading statistics and safe Markdown export."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "books"
        self.root.mkdir()
        self.work = self.base / "work"
        self.out = self.base / "export"
        self.sha = {}
        for name in ("algebra", "operators", "untracked"):
            data = name.encode()
            (self.root / (name + ".mobi")).write_bytes(data)
            self.sha[name] = hashlib.sha256(data).hexdigest()
        (self.root / "duplicate.mobi").write_bytes(b"algebra")
        self.cli("library", "init-workspace", "--root", self.root)
        self.refresh()

    def cli(self, script, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPTS / (script + ".py")), *map(str, args),
                                 "--workspace", str(self.work)], capture_output=True, text=True,
                                encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        self.assertEqual(result.returncode, 0 if ok else 2, result.stdout + result.stderr)
        if not ok:
            self.assertTrue(result.stderr.startswith(("Error:", "usage:")), result.stderr)
        return result

    def dashboard(self, *args, ok=True):
        r = self.cli("dashboard", *args, ok=ok)
        return json.loads(r.stdout) if ok else r

    def refresh(self):
        self.cli("library", "refresh-workspace")

    def assessment(self, topic, required, level):
        return {"difficulty": level, "confidence": "high",
                "prerequisites": [{"topic": t, "importance": "required"} for t in required],
                "topics": [topic], "background": "Synthetic reader", "rationale": "Synthetic",
                "evidence": [{"source": "user", "detail": "Test fixture"}]}

    def prepare(self):
        patch = self.base / "labels.json"
        patch.write_text(json.dumps({"books": {self.sha["algebra"]: {
            "title": "线性代数", "category": ["Mathematics", "Linear Algebra"],
            "status": "reading", "confidence": "high"}}}), encoding="utf-8")
        self.cli("library", "merge-labels", "--updates", patch)
        a = self.base / "assessment.json"
        a.write_text(json.dumps({"schema": 1, "books": {
            self.sha["algebra"]: self.assessment("Linear algebra", [], "L2"),
            self.sha["operators"]: self.assessment("Neural operators", ["linear ALGEBRA"], "L4"),
        }}), encoding="utf-8")
        self.cli("learning", "merge-assessments", "--updates", a)
        self.cli("study", "save", "--id", "operators", "--title", "Operator study",
                 "--goal-topic", "Neural operators", "--review-date", "2025-02-03")
        self.cli("reading", "progress", "--sha256", self.sha["algebra"], "--percent", 100)
        for name, minutes, day in [("algebra", 30, "2025-02-01"), ("algebra", 45, "2025-02-02"),
                                   ("operators", 15, "2025-02-03")]:
            self.cli("reading", "session", "--sha256", self.sha[name], "--minutes", minutes,
                     "--date", day, "--note", "PRIVATE SESSION TEXT")

    def book_path(self, name):
        return self.out / "Books" / ("plm-book-" + self.sha[name] + ".md")

    def export(self, *args, ok=True):
        return self.dashboard("obsidian", "--out-dir", self.out, *args, ok=ok)

    def test_empty_reading_state_distinct_book_counts_and_no_writes(self):
        result = self.dashboard("stats")
        self.assertEqual(result["library"]["distinct_books"], 3)
        self.assertEqual(result["library"]["physical_files"], 4)
        self.assertEqual(result["library"]["status_counts"]["unknown"], 3)
        self.assertEqual(result["activity"]["total_minutes"], 0)
        self.assertEqual(result["plans"], [])
        for name in ("reading.json", "learning.json", "study.json"):
            self.assertFalse((self.work / name).exists())

    def test_date_filtered_activity_and_current_distributions(self):
        self.prepare()
        result = self.dashboard("stats", "--since", "2025-02-02", "--until", "2025-02-03")
        self.assertEqual(result["activity"]["total_minutes"], 60)
        self.assertEqual(result["activity"]["session_count"], 2)
        self.assertEqual(result["activity"]["minutes_by_day"], {"2025-02-02": 45, "2025-02-03": 15})
        self.assertEqual(result["library"]["category_counts"]["Mathematics / Linear Algebra"], 1)
        self.assertEqual(result["library"]["difficulty_counts"]["L2"], 1)
        self.assertEqual(result["library"]["difficulty_counts"]["L4"], 1)
        self.assertEqual(result["library"]["difficulty_counts"]["unknown"], 1)
        plan = result["plans"][0]
        self.assertEqual(plan["read_complete_steps"], 1)
        self.assertEqual(plan["confirmed_goal_topics"], [])
        self.assertIsNone(plan["next_sha256"])

    def test_historical_sessions_are_counted_once_but_not_current_books(self):
        self.prepare()
        (self.root / "algebra.mobi").unlink()
        (self.root / "duplicate.mobi").unlink()
        self.refresh()
        result = self.dashboard("stats")
        self.assertEqual(result["library"]["distinct_books"], 2)
        self.assertEqual(result["activity"]["total_minutes"], 90)
        self.assertEqual(result["activity"]["historical_minutes"], 75)
        self.assertTrue(result["plans"][0]["needs_replan"])

    def test_invalid_date_range_and_protected_output_fail(self):
        self.dashboard("stats", "--since", "2025-03-01", "--until", "2025-02-01", ok=False)
        self.dashboard("stats", "--since", "2025-02-30", ok=False)
        self.dashboard("stats", "--out", self.work / "reading.json", ok=False)
        self.dashboard("stats", "--out", self.root / "algebra.mobi", ok=False)

    def test_export_cards_topics_plans_and_dashboard_with_reciprocal_links(self):
        self.prepare()
        report = self.export()
        self.assertGreater(report["created"], 4)
        self.assertEqual(report["conflicts"], [])
        algebra = self.book_path("algebra").read_text(encoding="utf-8")
        topic = self.out / "Topics" / ("plm-topic-" + hashlib.sha256(b"linear algebra").hexdigest() + ".md")
        self.assertTrue(topic.is_file())
        self.assertIn("[[" + topic.stem + "|", algebra)
        self.assertIn("[[" + self.book_path("algebra").stem + "|", topic.read_text(encoding="utf-8"))
        self.assertIn("[[" + self.book_path("operators").stem + "|", topic.read_text(encoding="utf-8"))
        plan = next((self.out / "Plans").glob("*.md"))
        self.assertIn("[[" + plan.stem + "|", algebra)
        self.assertIn("[[" + self.book_path("algebra").stem + "|", plan.read_text(encoding="utf-8"))
        self.assertIn("90", (self.out / "Dashboard.md").read_text(encoding="utf-8"))
        all_text = "\n".join(p.read_text(encoding="utf-8") for p in self.out.rglob("*.md"))
        self.assertNotIn("PRIVATE SESSION TEXT", all_text)
        self.assertNotIn(str(self.root), all_text)

    def test_dashboard_shows_live_book_progress_and_bibliographic_card(self):
        self.prepare()
        self.export()
        card = self.book_path("algebra").read_text(encoding="utf-8")
        self.assertIn("category:", card)
        self.assertIn("authors:", card)
        self.assertIn("format:", card)
        dashboard = (self.out / "Dashboard.md").read_text(encoding="utf-8")
        self.assertIn("Books with recorded progress: 1", dashboard)
        self.assertIn("100%", dashboard)
        self.assertIn("reading", dashboard)

    def test_manifest_from_another_workspace_cannot_be_reused(self):
        self.export()
        manifest = self.out / ".plm-export.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["workspace_key"] = "0" * 64
        manifest.write_text(json.dumps(data), encoding="utf-8")
        before = manifest.read_bytes()
        self.export(ok=False)
        self.assertEqual(manifest.read_bytes(), before)

    def test_untrusted_markdown_is_not_emitted_as_active_link_or_html(self):
        patch = self.base / "dangerous.json"
        patch.write_text(json.dumps({"books": {self.sha["algebra"]: {
            "title": "Title [[Unexpected]] <script>alert(1)</script> ![[Embed]]"}}}), encoding="utf-8")
        self.cli("library", "merge-labels", "--updates", patch)
        self.export()
        card = self.book_path("algebra").read_text(encoding="utf-8")
        body = card.split("---", 2)[-1]
        self.assertNotIn("[[Unexpected]]", body)
        self.assertNotIn("<script>", body)
        self.assertNotIn("![[Embed]]", body)

    def test_rerun_updates_only_unedited_managed_files_and_preserves_notes(self):
        self.prepare()
        self.export()
        original = self.book_path("algebra").read_bytes()
        self.book_path("algebra").write_bytes(original + b"\nMy notes")
        mynote = self.out / "My handwritten notes.md"
        mynote.write_bytes(b"Keep me")
        other = self.book_path("operators")
        old = other.read_bytes()
        self.cli("reading", "progress", "--sha256", self.sha["operators"], "--percent", 25)
        report = self.export()
        self.assertIn("Books/" + self.book_path("algebra").name, report["conflicts"])
        self.assertEqual(self.book_path("algebra").read_bytes(), original + b"\nMy notes")
        self.assertEqual(mynote.read_bytes(), b"Keep me")
        self.assertNotEqual(other.read_bytes(), old)
        self.assertGreater(report["updated"], 0)

    def test_unmanaged_collision_and_stale_files_never_overwritten_or_deleted(self):
        self.book_path("algebra").parent.mkdir(parents=True)
        self.book_path("algebra").write_text("My preexisting note", encoding="utf-8")
        first = self.export()
        self.assertIn("Books/" + self.book_path("algebra").name, first["conflicts"])
        self.assertEqual(self.book_path("algebra").read_text(encoding="utf-8"), "My preexisting note")
        stale = self.book_path("untracked")
        original = stale.read_bytes()
        (self.root / "untracked.mobi").unlink()
        self.refresh()
        result = self.export()
        self.assertIn("Books/" + stale.name, result["stale"])
        self.assertEqual(stale.read_bytes(), original)

    def test_unchanged_export_is_idempotent(self):
        self.prepare()
        first = self.export()
        self.assertGreater(first["created"], 0)
        second = self.export()
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 0)
        self.assertEqual(second["conflicts"], [])
        self.assertEqual(second["unchanged"], first["created"])

    def test_source_and_manifest_validation_refuse_unsafe_writes(self):
        self.dashboard("obsidian", "--out-dir", self.root, ok=False)
        self.dashboard("obsidian", "--out-dir", self.work, ok=False)
        self.out.mkdir()
        manifest = self.out / ".plm-export.json"
        manifest.write_text('{"schema":99}', encoding="utf-8")
        before = manifest.read_bytes()
        self.export(ok=False)
        self.assertEqual(manifest.read_bytes(), before)
        self.assertFalse((self.out / "Dashboard.md").exists())

    def test_protected_workspace_state_names_cannot_become_directories(self):
        self.dashboard("obsidian", "--out-dir", self.work / "reading.json", ok=False)
        self.dashboard("obsidian", "--out-dir", self.work / "study.json" / "export", ok=False)
        self.dashboard("stats", "--out", self.work / "learning.json" / "report.json", ok=False)
        for name in ("reading.json", "study.json", "learning.json"):
            self.assertFalse((self.work / name).exists())

    def test_os_parent_alias_resolves_but_source_alias_still_refused(self):
        actual = self.base / "actual"
        actual.mkdir()
        alias = self.base / "alias"
        try:
            alias.symlink_to(actual, target_is_directory=True)
            (self.base / "source-alias").symlink_to(self.root, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.dashboard("obsidian", "--out-dir", alias / "export")
        self.assertTrue((actual / "export" / "Dashboard.md").is_file())
        self.dashboard("obsidian", "--out-dir", self.base / "source-alias" / "export", ok=False)
        self.assertFalse((self.root / "export").exists())
        self.dashboard("obsidian", "--out-dir", alias, ok=False)

    def test_same_size_same_mtime_manual_edit_is_preserved(self):
        self.export()
        path = self.book_path("algebra")
        before = path.read_bytes()
        info = path.stat()
        changed = bytes([before[0] ^ 1]) + before[1:]
        path.write_bytes(changed)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        result = self.export()
        self.assertIn("Books/" + path.name, result["conflicts"])
        self.assertEqual(path.read_bytes(), changed)

    def test_non_directory_managed_parent_refused_before_any_write(self):
        self.out.mkdir()
        (self.out / "Books").write_bytes(b"keep this file")
        self.export(ok=False)
        self.assertEqual((self.out / "Books").read_bytes(), b"keep this file")
        self.assertEqual(list(self.out.iterdir()), [self.out / "Books"])

    def test_linked_leaf_refused_before_any_write(self):
        self.book_path("operators").parent.mkdir(parents=True)
        target = self.base / "absent"
        try:
            self.book_path("operators").symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.export(ok=False)
        self.assertFalse(target.exists())
        self.assertFalse((self.out / "Dashboard.md").exists())
        self.assertFalse((self.out / ".plm-export.json").exists())
        self.assertFalse(self.book_path("algebra").exists())

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_junction_managed_parent_refused_before_any_write(self):
        self.out.mkdir()
        target = self.base / "outside"
        target.mkdir()
        junction = self.out / "Books"
        result = subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(junction), str(target)],
                                capture_output=True)
        if result.returncode != 0:
            self.skipTest("Junction creation unavailable")
        try:
            self.export(ok=False)
            self.assertEqual(list(target.iterdir()), [])
            self.assertFalse((self.out / ".plm-export.json").exists())
            self.assertFalse((self.out / "Dashboard.md").exists())
        finally:
            junction.rmdir()

    def test_symlinked_generated_subdirectory_refused(self):
        self.out.mkdir()
        target = self.base / "outside"
        target.mkdir()
        try:
            (self.out / "Books").symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.export(ok=False)
        self.assertEqual(list(target.iterdir()), [])
        self.assertFalse((self.out / "Dashboard.md").exists())


if __name__ == "__main__":
    unittest.main()
