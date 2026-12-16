"""Workspace regression tests using synthetic files only."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts" / "library.py"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "books"
        self.root.mkdir()
        self.workspace = self.base / "library-work"
        self.taxonomy = self.base / "taxonomy.json"
        self.taxonomy.write_text(json.dumps({"categories": [
            ["Mathematics", "Linear Algebra"], ["Physics", "Quantum Mechanics"]
        ]}), encoding="utf-8")
        self.label_path = self.workspace / "classifications.json"
        self.profile_path = self.workspace / "profile.json"
        self.patch = self.base / "patch.json"
        self.a = self.root / "algebra.mobi"
        self.a.write_bytes(b"example algebra book")
        self.sha_a = hashlib.sha256(self.a.read_bytes()).hexdigest()

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CLI), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def initialize(self, *args):
        self.cli("init-workspace", "--root", self.root, "--workspace", self.workspace,
                 "--taxonomy", self.taxonomy, *args)

    def refresh(self, *args):
        return self.cli("refresh-workspace", "--workspace", self.workspace, *args)

    def pending(self, *args):
        return json.loads(self.cli("pending", "--workspace", self.workspace, *args).stdout)

    def merge(self, updates, ok=True):
        self.patch.write_text(json.dumps({"books": updates}, ensure_ascii=False), encoding="utf-8")
        return self.cli("merge-labels", "--workspace", self.workspace, "--updates", self.patch, ok=ok)

    def label_a(self, status="reading"):
        return {"category": ["Mathematics", "Linear Algebra"], "confidence": "high",
                "status": status, "tags": ["matrices"]}

    def test_init_and_legacy_adoption(self):
        self.workspace.mkdir()
        initial = {"books": {self.sha_a: self.label_a()}}
        self.label_path.write_text(json.dumps(initial), encoding="utf-8")
        self.initialize("--batch-size", 1)
        self.assertEqual(load(self.profile_path)["batch_size"], 1)
        self.assertEqual(load(self.label_path), initial)
        self.cli("init-workspace", "--root", self.root, "--workspace", self.workspace, ok=False)
        self.refresh()
        self.assertEqual(self.pending()["pending_total"], 0)
        self.assertEqual(load(self.label_path), initial)

    def test_new_renamed_and_removed_books(self):
        self.initialize()
        self.refresh()
        self.assertEqual(self.pending()["selected"][0]["sha256"], self.sha_a)
        self.merge({self.sha_a: self.label_a()})
        renamed = self.root / "renamed.mobi"
        self.a.rename(renamed)
        b = self.root / "physics.mobi"
        b.write_bytes(b"example physics book")
        sha_b = hashlib.sha256(b.read_bytes()).hexdigest()
        self.refresh()
        result = self.pending()
        self.assertEqual(result["pending_total"], 1)
        self.assertEqual(result["selected"][0]["sha256"], sha_b)
        a = next(x for x in load(self.workspace / "inventory.json")["files"] if x["sha256"] == self.sha_a)
        self.assertEqual(a["metadata"]["title"], "renamed")  # filename fallback must follow the rename
        self.assertEqual(load(self.label_path)["books"][self.sha_a]["status"], "reading")
        renamed.unlink()
        self.refresh()
        self.assertEqual(self.pending()["pending_total"], 1)
        self.assertIn(self.sha_a, load(self.label_path)["books"])
        renamed.write_bytes(b"example algebra book")
        self.refresh()
        self.assertEqual(self.pending()["pending_total"], 1)
        self.assertEqual(load(self.label_path)["books"][self.sha_a]["status"], "reading")

    def test_batching_review_and_partial_updates(self):
        self.initialize("--batch-size", 1)
        second = self.root / "second.mobi"
        second.write_bytes(b"second book")
        self.refresh()
        p = self.pending()
        self.assertEqual(p["pending_total"], 2)
        self.assertEqual(len(p["selected"]), 1)
        second_batch = self.pending("--offset", 1)
        self.assertNotEqual(p["selected"][0]["sha256"], second_batch["selected"][0]["sha256"])
        self.merge({self.sha_a: {"category": ["Unclassified"], "confidence": "low", "status": "reading"}})
        self.assertEqual(self.pending()["pending_total"], 1)
        review = self.pending("--review")
        self.assertEqual(review["review_total"], 1)
        self.assertEqual(review["selected"][0]["sha256"], self.sha_a)
        self.merge({self.sha_a: {"category": ["Mathematics", "Linear Algebra"], "confidence": "high"}})
        self.assertEqual(load(self.label_path)["books"][self.sha_a]["status"], "reading")
        self.assertEqual(self.pending()["review_total"], 0)

    def test_merge_rejects_invalid_and_keeps_prior_state(self):
        self.initialize()
        self.refresh()
        self.merge({self.sha_a: self.label_a()})
        before = self.label_path.read_bytes()
        self.merge({self.sha_a: {"category": ["History"]}}, ok=False)
        self.merge({self.sha_a: {"status": "unread"}, "a" * 64: self.label_a()}, ok=False)
        self.merge({self.sha_a: {"category": [".."]}}, ok=False)
        self.merge({self.sha_a: {"title": {"invalid": True}}}, ok=False)
        self.assertEqual(self.label_path.read_bytes(), before)

    def test_taxonomy_change_holds_stale_labels_for_review(self):
        self.initialize()
        self.refresh()
        self.merge({self.sha_a: self.label_a()})
        profile = load(self.profile_path)
        profile["taxonomy"] = [["Physics", "Quantum Mechanics"]]
        self.profile_path.write_text(json.dumps(profile), encoding="utf-8")
        result = self.pending()
        self.assertEqual(result["pending_total"], 1)
        self.assertEqual(result["selected"][0]["reason"], "taxonomy_changed")
        plan = self.base / "plan.json"
        self.cli("plan", "--workspace", self.workspace, "--destination", self.base / "organized", "--out", plan)
        self.assertEqual(load(plan)["operations"], [])
        self.assertEqual(len(load(plan)["review"]), 1)
        self.assertEqual(load(self.label_path)["books"][self.sha_a]["category"], ["Mathematics", "Linear Algebra"])

    def test_profile_export_and_safe_output(self):
        self.initialize()
        self.refresh()
        self.merge({self.sha_a: self.label_a()})
        self.cli("catalog", "--workspace", self.workspace, "--out", self.base / "catalog.csv")
        self.cli("obsidian", "--workspace", self.workspace, "--out-dir", self.base / "notes")
        destination, plan = self.base / "organized", self.base / "plan.json"
        self.cli("plan", "--workspace", self.workspace, "--destination", destination, "--out", plan)
        self.assertEqual(len(load(plan)["operations"]), 1)
        self.cli("apply", "--plan", plan, ok=False)
        self.cli("apply", "--plan", plan, "--confirm-copy")
        target = destination / load(plan)["operations"][0]["target"]
        self.assertEqual(target.read_bytes(), self.a.read_bytes())
        self.assertEqual(self.a.read_bytes(), b"example algebra book")
        self.cli("pending", "--workspace", self.workspace, "--out", self.profile_path, ok=False)
        self.cli("catalog", "--workspace", self.workspace, "--out", self.label_path, ok=False)
        self.cli("pending", "--workspace", self.workspace, "--out", self.root / "bad.json", ok=False)
        self.cli("plan", "--workspace", self.workspace, "--destination", self.workspace,
                 "--out", self.base / "bad-plan.json", ok=False)
        self.cli("init-workspace", "--root", self.root, "--workspace", self.root / "bad", ok=False)
        self.assertFalse((self.root / "bad.json").exists())
        self.assertFalse((self.root / "bad").exists())
        self.assertEqual(load(self.label_path)["books"][self.sha_a]["status"], "reading")

    def test_workspace_report_rejects_descendants_of_reserved_state_files(self):
        self.initialize()
        self.refresh()
        reading = self.workspace / "reading.json"
        study = self.workspace / "study.json"
        self.cli("catalog", "--workspace", self.workspace, "--out", reading / "catalog.csv", ok=False)
        self.cli("pending", "--workspace", self.workspace, "--out", study / "pending.json", ok=False)
        self.cli("obsidian", "--workspace", self.workspace, "--out-dir", study / "notes", ok=False)
        self.assertFalse(reading.exists())
        self.assertFalse(study.exists())

    def test_invalid_taxonomy_refused(self):
        self.taxonomy.write_text(json.dumps({"categories": [["Math"], ["math"]]}), encoding="utf-8")
        self.cli("init-workspace", "--root", self.root, "--workspace", self.workspace, "--taxonomy", self.taxonomy, ok=False)
        self.assertFalse(self.profile_path.exists())
        self.taxonomy.write_text(json.dumps({"categories": [["Math", "Algebra"], ["math", "Statistics"]]}), encoding="utf-8")
        self.cli("init-workspace", "--root", self.root, "--workspace", self.workspace, "--taxonomy", self.taxonomy, ok=False)
        self.assertFalse(self.profile_path.exists())

    def test_default_taxonomy(self):
        self.cli("init-workspace", "--root", self.root, "--workspace", self.workspace)
        self.assertIn(["Mathematics", "Linear Algebra"], load(self.profile_path)["taxonomy"])
        self.refresh()
        self.assertEqual(self.pending()["pending_total"], 1)

    def test_pending_before_scan_and_profile_root_mismatch(self):
        self.initialize()
        self.cli("pending", "--workspace", self.workspace, ok=False)
        self.refresh()
        inventory = self.workspace / "inventory.json"
        data = load(inventory)
        data["source_root"] = str(self.base / "another")
        inventory.write_text(json.dumps(data), encoding="utf-8")
        self.cli("refresh-workspace", "--workspace", self.workspace, ok=False)


if __name__ == "__main__":
    unittest.main()
