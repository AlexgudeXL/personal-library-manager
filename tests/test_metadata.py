"""Offline tests: synthetic book fixtures and mocked provider responses."""
from contextlib import redirect_stdout, redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import book_metadata as bm
import library as lib

ISBN_A = "9780306406157"
ISBN_B = "9780140328721"
ISBN_C = "9780451526533"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fake_edition(isbn):
    # Deliberately fictional bibliographic metadata attached to a valid test identifier.
    return {"isbn_13": [isbn], "title": "Provider Test Title",
            "authors": [{"name": "Test Writer"}], "publishers": ["Test Publisher"],
            "publish_date": "2019", "key": "/books/OL100M",
            "works": [{"key": "/works/OL200W"}], "languages": [{"key": "/languages/eng"}]}


def fake_lookup(isbn):
    return {**bm.provider_record(fake_edition(isbn), isbn), "provider": bm.PROVIDER,
            "isbn": isbn, "requested_url": f"{bm.BASE}/isbn/{isbn}.json",
            "retrieved_at": "2026-12-15T00:00:00+00:00"}


class MetadataUnitTests(unittest.TestCase):
    def test_isbn_validation(self):
        self.assertEqual(bm.isbn13("0-306-40615-2"), ISBN_A)
        self.assertEqual(bm.isbn13("urn:ISBN:978-0-306-40615-7"), ISBN_A)
        self.assertEqual(bm.isbn13("ISBN-10: 080442957X"), "9780804429573")
        self.assertIsNone(bm.isbn13("9780306406158"))
        self.assertIsNone(bm.isbn13("invoice 9780306406157"))
        self.assertIsNone(bm.isbn13("9780306406157?send=secret"))
        self.assertEqual(bm.isbn_candidates([ISBN_A, "0306406152", ISBN_B]), [ISBN_B, ISBN_A])

    def test_provider_validation(self):
        result = bm.provider_record(fake_edition(ISBN_A), ISBN_A)
        self.assertEqual(result["record"]["work_id"], "/works/OL200W")
        self.assertEqual(result["record"]["language"], "en")
        self.assertEqual(result["record"]["year"], 2019)
        self.assertEqual(bm.provider_record(fake_edition(ISBN_B), ISBN_A)["status"], "identifier_mismatch")
        data = fake_edition(ISBN_A)
        data["languages"].append({"key": "/languages/fre"})
        data["works"].append({"key": "/works/OL201W"})
        result = bm.provider_record(data, ISBN_A)
        self.assertNotIn("language", result["record"])
        self.assertNotIn("work_id", result["record"])

    def test_network_request_is_exact_and_bounded(self):
        reply = MagicMock()
        reply.__enter__.return_value = reply
        reply.geturl.return_value = f"{bm.BASE}/books/OL100M.json"
        reply.read.return_value = json.dumps(fake_edition(ISBN_A)).encode("utf-8")
        with patch.object(bm, "build_opener") as make:
            make.return_value.open.return_value = reply
            result = bm.fetch_isbn(ISBN_A)
            req = make.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, f"{bm.BASE}/isbn/{ISBN_A}.json")
            self.assertEqual(make.return_value.open.call_args.kwargs["timeout"], 12)
            reply.read.assert_called_once_with(bm.MAX_REPLY + 1)
            self.assertEqual(result["status"], "found")
        self.assertFalse(bm.valid_provider_url("https://other.example/books/OL100M.json"))
        self.assertFalse(bm.valid_provider_url("http://openlibrary.org/books/OL100M.json"))
        self.assertFalse(bm.valid_provider_url("https://openlibrary.org/books/OL100M.json?data=x"))
        with self.assertRaises(ValueError):
            bm.OpenLibraryRedirect().redirect_request(None, None, 302, "", {}, "https://other.example/")
        with patch.object(bm, "build_opener") as make:
            reply.read.return_value = b"a" * (bm.MAX_REPLY + 1)
            make.return_value.open.return_value = reply
            with self.assertRaises(ValueError):
                bm.fetch_isbn(ISBN_A)
        self.assertFalse(bm.valid_cache_item({**fake_lookup(ISBN_A), "record": {"isbn": ISBN_A, "title": []}}, ISBN_A))

    def test_relation_groups_conservative(self):
        def book(i, title, authors, isbn="", lang="en", work="", source="label"):
            return {"sha256": str(i) * 64, "title": title, "authors": authors, "isbn": isbn,
                    "isbn_candidates": [isbn] if isbn else [], "language": lang, "work_id": work,
                    "title_source": source, "paths": [str(i) + ".pdf"]}
        records = [
            book(1, "Linear Algebra, 2nd Edition", ["Ada Writer"], ISBN_A, work="/works/OL100W"),
            book(2, "Linear Algebra, 3rd Edition", ["Writer, Ada"], ISBN_B, work="/works/OL100W"),
            book(3, "线性代数", ["Ada Writer"], ISBN_C, "zh", "/works/OL100W"),
            book(4, "Other title", ["Someone Else"], ISBN_A),
            book(5, "Generic Book", ["Ada Writer"], source="filename"),
            book(6, "Generic Book", ["Ada Writer"], source="filename"),
        ]
        groups = bm.relation_groups(records)
        self.assertEqual(len(groups), 3)
        kinds = {g["kind"] for g in groups}
        self.assertIn("same_isbn_candidate", kinds)
        self.assertIn("different_edition_candidate", kinds)
        self.assertIn("translation_or_language_variant_candidate", kinds)
        self.assertTrue(all(g["action"] == "review_only" for g in groups))
        self.assertEqual(bm.title_key("Volume 2"), "volume 2")


class EnrichmentWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.source = self.base / "books"
        self.work = self.base / "work"
        self.source.mkdir()
        self.file_a = self.source / "original.mobi"
        self.file_a.write_bytes(b"synthetic book A")
        self.file_b = self.source / "next.mobi"
        self.file_b.write_bytes(b"synthetic book B")
        self.sha_a = lib.digest(self.file_a)
        self.sha_b = lib.digest(self.file_b)
        self.report = self.base / "metadata.json"
        self.labels = self.work / "classifications.json"
        self.patch_path = self.base / "updates.json"
        self.cli("init-workspace", "--root", self.source, "--workspace", self.work,
                 "--naming", "author-title")
        self.cli("refresh-workspace", "--workspace", self.work)
        self.merge({
            self.sha_a: {"title": "Existing Title", "authors": ["Existing Author"], "isbn": ISBN_A,
                         "status": "reading", "category": ["Mathematics"], "confidence": "high"},
            self.sha_b: {"title": "Second Title", "isbn": ISBN_B, "category": ["Physics"], "confidence": "high"}
        })

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", [str(SCRIPTS / "library.py"), *map(str, args)]):
            with redirect_stdout(out), redirect_stderr(err):
                result = lib.main()
        self.assertEqual(result, expected, out.getvalue() + err.getvalue())
        return out.getvalue()

    def merge(self, labels, expected=0):
        self.patch_path.write_text(json.dumps({"books": labels}, ensure_ascii=False), encoding="utf-8")
        self.cli("merge-labels", "--workspace", self.work, "--updates", self.patch_path, expected=expected)

    def enrich(self, *args, expected=0):
        self.cli("enrich-isbn", "--workspace", self.work, "--out", self.report, *args, expected=expected)
        return read(self.report) if self.report.exists() else None

    def test_offline_preview_and_explicit_scope(self):
        with patch.object(lib, "fetch_isbn") as fetch:
            result = self.enrich()
            self.assertEqual(result["eligible_isbns"], [ISBN_B, ISBN_A])
            self.assertEqual(result["network_attempted"], [])
            self.enrich("--allow-network", expected=2)
            self.enrich("--allow-network", "--isbn", ISBN_C, expected=2)
            self.enrich("--isbn", ISBN_A, expected=2)
            self.cli("enrich-isbn", "--workspace", self.work, "--out", self.labels, expected=2)
            fetch.assert_not_called()
        self.assertFalse((self.work / "metadata-cache.json").exists())

    def test_cache_suggestions_conflicts_and_reviewed_merge(self):
        before = self.labels.read_bytes()
        with patch.object(lib, "fetch_isbn", side_effect=fake_lookup) as fetch:
            result = self.enrich("--allow-network", "--isbn", ISBN_A)
            fetch.assert_called_once_with(ISBN_A)
            self.assertEqual(result["network_attempted"], [ISBN_A])
        self.assertEqual(self.labels.read_bytes(), before)
        row = next(r for r in result["books"] if r["sha256"] == self.sha_a)
        self.assertEqual(row["conflicts"]["title"]["current"], "Existing Title")
        self.assertNotIn("title", row["proposed_patch"])
        self.assertEqual(row["proposed_patch"]["publisher"], "Test Publisher")
        self.assertIn("metadata_sources", row["proposed_patch"])
        with patch.object(lib, "fetch_isbn") as fetch:
            self.enrich("--allow-network", "--isbn", ISBN_A)
            self.enrich()
            fetch.assert_not_called()
        self.merge({self.sha_a: row["proposed_patch"]})
        label = read(self.labels)["books"][self.sha_a]
        self.assertEqual(label["status"], "reading")
        self.assertEqual(label["title"], "Existing Title")
        self.assertEqual(label["metadata_sources"]["publisher"]["provider"], bm.PROVIDER)
        self.merge({self.sha_a: {"publisher": "Corrected publisher"}})
        self.assertNotIn("publisher", read(self.labels)["books"][self.sha_a]["metadata_sources"])

    def test_provider_failure_stops_batch(self):
        with patch.object(lib, "fetch_isbn", side_effect=OSError("HTTP 429")) as fetch:
            result = self.enrich("--allow-network", "--isbn", ISBN_A, "--isbn", ISBN_B, expected=1)
            fetch.assert_called_once()
        self.assertEqual(len(result["network_attempted"]), 1)
        self.assertEqual(len(result["errors"]), 1)
        self.assertFalse((self.work / "metadata-cache.json").exists())

    def test_epub_multiple_isbns_are_ambiguous(self):
        file = self.source / "sample.epub"
        with zipfile.ZipFile(file, "w") as z:
            z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
            z.writestr("book.opf", f'<package xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>Test</dc:title><dc:identifier>urn:ISBN:{ISBN_A}</dc:identifier><dc:identifier>{ISBN_C}</dc:identifier></metadata></package>')
        self.cli("refresh-workspace", "--workspace", self.work)
        with patch.object(lib, "fetch_isbn") as fetch:
            report = self.enrich()
            match = next(row for row in report["books"] if row["sha256"] == lib.digest(file))
            self.assertEqual(match["status"], "ambiguous_isbn")
            self.assertEqual(match["observed_isbns"], [ISBN_A, ISBN_C])
            self.enrich("--allow-network", "--isbn", ISBN_C, expected=2)
            fetch.assert_not_called()

    def test_filename_preview_plan_and_copy_log(self):
        self.merge({self.sha_a: {"title": "Bad:/Title?" + "😀" * 100, "authors": ["CON"]}})
        preview = self.base / "names.json"
        self.cli("filename-preview", "--workspace", self.work, "--out", preview)
        result = read(preview)
        name = next(x["proposed_filename"] for x in result["books"] if x["sha256"] == self.sha_a)
        self.assertEqual(result["naming"], "author-title")
        self.assertTrue(lib.valid_component(name))
        self.assertLessEqual(len(name.encode("utf-8")), 255)
        self.assertTrue(name.endswith(".mobi"))
        self.assertEqual(self.file_a.read_bytes(), b"synthetic book A")
        dest = self.base / "organized"
        plan_path = self.base / "plan.json"
        log = self.base / "copy.jsonl"
        self.cli("plan", "--workspace", self.work, "--destination", dest, "--out", plan_path)
        self.assertIn(name, [Path(x["target"]).name for x in read(plan_path)["operations"]])
        self.cli("apply", "--plan", plan_path, "--log", log, expected=2)
        self.assertFalse(log.exists())
        self.cli("apply", "--plan", plan_path, "--confirm-copy", "--log", log)
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[0]["type"], "header")
        self.assertEqual(events[0]["plan_sha256"], hashlib.sha256(plan_path.read_bytes()).hexdigest())
        self.assertEqual(events[-1]["copied"], 2)
        self.assertTrue(all(e["status"] == "copied" for e in events[1:-1]))
        self.cli("apply", "--plan", plan_path, "--confirm-copy", "--log", log, expected=2)
        self.cli("apply", "--plan", plan_path, "--confirm-copy", "--log", self.base / "copy2.jsonl")
        self.assertTrue(self.file_a.exists())
        self.assertEqual(self.file_a.read_bytes(), b"synthetic book A")

    def test_relationship_report_does_not_modify_labels(self):
        self.merge({self.sha_a: {"work_id": "/works/OL100W", "language": "en"},
                    self.sha_b: {"work_id": "/works/OL100W", "language": "zh"}})
        old = self.labels.read_bytes()
        out = self.base / "related.json"
        self.cli("relations", "--workspace", self.work, "--out", out)
        groups = read(out)["groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["kind"], "translation_or_language_variant_candidate")
        self.assertEqual(self.labels.read_bytes(), old)


if __name__ == "__main__":
    unittest.main()
