"""Integration tests using synthetic, non-copyrighted book fixtures."""
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

CLI = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts" / "library.py"


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.source = self.base / "library"
        self.source.mkdir()
        self.work = self.base / "work"
        self.work.mkdir()
        self.inventory = self.work / "inventory.json"
        self.labels = self.work / "labels.json"
        self.plan = self.work / "plan.json"
        self.dest = self.base / "organized"
        self.epub = self.source / "线性代数.epub"
        with zipfile.ZipFile(self.epub, "w") as archive:
            archive.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="package.opf"/></rootfiles></container>')
            archive.writestr("package.opf", '<package xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>Example Linear Algebra</dc:title><dc:creator>Test Writer</dc:creator><dc:language>en</dc:language></metadata></package>')
        shutil.copyfile(self.epub, self.source / "copy.epub")
        (self.source / "unknown.mobi").write_bytes(b"synthetic unknown book")
        (self.source / "ignore.txt").write_text("not a supported ebook")
        self.run_cli("scan", "--root", self.source, "--out", self.inventory)
        self.inv = json.loads(self.inventory.read_text())
        self.sha = next(x["sha256"] for x in self.inv["files"] if x["format"] == "epub")
        self.labels.write_text(json.dumps({"books": {self.sha: {"category": ["Mathematics", "Linear Algebra"], "confidence": "high", "status": "reading"}}}))

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(CLI), *map(str, args)], capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p

    def labels_args(self):
        return ["--inventory", self.inventory, "--labels", self.labels]

    def make_plan(self):
        self.run_cli("plan", *self.labels_args(), "--destination", self.dest, "--out", self.plan)
        return json.loads(self.plan.read_text())

    def test_inventory_and_incremental(self):
        self.assertEqual(len(self.inv["files"]), 3)
        self.assertEqual(len(self.inv["duplicate_groups"]), 1)
        self.assertEqual(len(self.inv["duplicate_groups"][0]["paths"]), 2)
        ep = next(x for x in self.inv["files"] if x["format"] == "epub")
        self.assertEqual(ep["metadata"]["title"], "Example Linear Algebra")
        self.run_cli("scan", "--root", self.source, "--out", self.inventory, "--previous", self.inventory)
        self.assertEqual(json.loads(self.inventory.read_text()), self.inv)

    def test_catalog_and_obsidian_exports(self):
        csvpath = self.work / "catalog.csv"
        self.run_cli("catalog", *self.labels_args(), "--out", csvpath)
        with csvpath.open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 2)
        self.assertEqual(next(row for row in rows if row["sha256"] == self.sha)["status"], "reading")
        self.run_cli("obsidian", *self.labels_args(), "--out-dir", self.work / "notes")
        self.assertEqual(len(list((self.work / "notes").glob("*.md"))), 2)
        self.run_cli("obsidian", *self.labels_args(), "--out-dir", self.work / "notes", ok=False)

    def test_copy_confirm_and_idempotent(self):
        plan = self.make_plan()
        self.assertEqual(len(plan["operations"]), 1)
        self.assertEqual(len(plan["review"]), 1)
        self.assertEqual(len(plan["operations"][0]["duplicates_skipped"]), 1)
        self.assertFalse(self.dest.exists())
        self.run_cli("apply", "--plan", self.plan, ok=False)
        self.run_cli("apply", "--plan", self.plan, "--confirm-copy")
        target = self.dest / plan["operations"][0]["target"]
        self.assertEqual(target.read_bytes(), self.epub.read_bytes())
        self.assertEqual(len(list(self.source.glob("*.epub"))), 2)
        p = self.run_cli("apply", "--plan", self.plan, "--confirm-copy")
        self.assertIn("already present 1", p.stdout)

    def test_reject_changed_source_and_conflict(self):
        plan = self.make_plan()
        original = self.source / plan["operations"][0]["source"]
        contents = original.read_bytes()
        original.write_bytes(b"changed")
        self.run_cli("apply", "--plan", self.plan, "--confirm-copy", ok=False)
        self.assertFalse(self.dest.exists())
        original.write_bytes(contents)
        target = self.dest / plan["operations"][0]["target"]
        target.parent.mkdir(parents=True)
        target.write_bytes(b"already here")
        self.run_cli("apply", "--plan", self.plan, "--confirm-copy", ok=False)
        self.assertEqual(target.read_bytes(), b"already here")

    def test_reject_path_escape_and_nested_output(self):
        self.run_cli("scan", "--root", self.source, "--out", self.source / "bad.json", ok=False)
        self.run_cli("plan", *self.labels_args(), "--destination", self.source / "organized", "--out", self.plan, ok=False)
        self.labels.write_text(json.dumps({"books": {self.sha: {"category": [".."], "confidence": "high"}}}))
        self.run_cli("plan", *self.labels_args(), "--destination", self.dest, "--out", self.plan, ok=False)
        self.assertFalse(self.dest.exists())

    def test_symlink_skipped(self):
        try:
            (self.source / "shortcut.epub").symlink_to(self.epub)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.run_cli("scan", "--root", self.source, "--out", self.inventory)
        self.assertEqual(len(json.loads(self.inventory.read_text())["files"]), 3)

    def test_pdf_metadata_if_available(self):
        try:
            from pypdf import PdfWriter
        except ImportError:
            self.skipTest("optional pypdf unavailable")
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.add_metadata({"/Title": "Synthetic Physics", "/Author": "Fixture Author"})
        writer.write(self.source / "physics.pdf")
        self.run_cli("scan", "--root", self.source, "--out", self.inventory, "--sample-pages", "1")
        pdf = next(x for x in json.loads(self.inventory.read_text())["files"] if x["format"] == "pdf")
        self.assertEqual(pdf["metadata"]["title"], "Synthetic Physics")


if __name__ == "__main__":
    unittest.main()
