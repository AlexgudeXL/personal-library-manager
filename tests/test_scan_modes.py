"""Fast-cache compatibility and integrity checks; real files are never used."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts" / "library.py"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ScanModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "books"
        self.root.mkdir()
        self.file = self.root / "original.mobi"
        self.file.write_bytes(b"original bytes")
        self.work = self.base / "work"
        self.inv = self.work / "inventory.json"
        self.cli("init-workspace", "--root", self.root, "--workspace", self.work)

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CLI), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONUTF8": "1"}, timeout=60)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def refresh(self, *args):
        self.cli("refresh-workspace", "--workspace", self.work, *args)
        return read(self.inv)

    def test_strict_default_and_fast_reuse(self):
        first = self.refresh()
        self.assertEqual(first["scan_mode"], "strict")
        self.assertEqual(first["scan_stats"]["hashed_files"], 1)
        f = self.refresh("--scan-mode", "fast")
        can_reuse = first["files"][0]["file_signature"]["inode"] > 0
        self.assertEqual(f["scan_stats"]["reused_hashes"], int(can_reuse))
        self.assertEqual(f["files"][0]["sha256"], first["files"][0]["sha256"])
        self.assertEqual(self.refresh()["scan_stats"]["hashed_files"], 1)

    def test_rename_change_and_replacement_rehash(self):
        self.refresh()
        self.file.rename(self.root / "renamed.mobi")
        self.file = self.root / "renamed.mobi"
        renamed = self.refresh("--scan-mode", "fast")
        self.assertEqual(renamed["scan_stats"]["hashed_files"], 1)
        self.assertEqual(renamed["files"][0]["metadata"]["title"], "renamed")
        self.file.write_bytes(b"changed with different length")
        changed = self.refresh("--scan-mode", "fast")
        self.assertEqual(changed["scan_stats"]["hashed_files"], 1)
        # Replacement with matching size and mtime still has a different file ID
        # on normal filesystems. Keep the old file allocated until replacement.
        old_info = self.file.stat()
        replacement = self.root / "replacement.tmp"
        replacement.write_bytes(b"x" * old_info.st_size)
        os.utime(replacement, ns=(old_info.st_atime_ns, old_info.st_mtime_ns))
        replacement.replace(self.file)
        replaced = self.refresh("--scan-mode", "fast")
        self.assertEqual(replaced["scan_stats"]["hashed_files"], 1)
        self.assertEqual(replaced["files"][0]["sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())

    def test_legacy_and_invalid_signatures_and_reextract(self):
        data = self.refresh()
        data["files"][0].pop("file_signature")
        self.inv.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.refresh("--scan-mode", "fast")["scan_stats"]["hashed_files"], 1)
        data = read(self.inv)
        data["files"][0]["file_signature"]["inode"] = True
        self.inv.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.refresh("--scan-mode", "fast")["scan_stats"]["hashed_files"], 1)
        self.assertEqual(self.refresh("--scan-mode", "fast", "--reextract")["scan_stats"]["hashed_files"], 1)

    def test_one_off_scan_and_sample_preference_change(self):
        path = self.base / "one-off.json"
        self.cli("scan", "--root", self.root, "--out", path)
        self.cli("scan", "--root", self.root, "--out", path, "--previous", path,
                 "--scan-mode", "fast", "--sample-pages", 1)
        self.assertEqual(read(path)["scan_stats"]["hashed_files"], 1)

    def test_apply_still_hashes_source_from_fast_inventory(self):
        data = self.refresh()
        sha = data["files"][0]["sha256"]
        update = self.base / "labels.json"
        update.write_text(json.dumps({"books": {sha: {"category": ["Mathematics"],
                         "confidence": "high"}}}), encoding="utf-8")
        self.cli("merge-labels", "--workspace", self.work, "--updates", update)
        self.refresh("--scan-mode", "fast")
        plan = self.base / "plan.json"
        dest = self.base / "organized"
        self.cli("plan", "--workspace", self.work, "--destination", dest, "--out", plan)
        self.file.write_bytes(b"changed content")
        self.cli("apply", "--plan", plan, "--confirm-copy", ok=False)
        self.assertFalse(dest.exists())
        self.assertEqual(self.file.read_bytes(), b"changed content")

    def test_strict_rehash_detects_content_even_with_matching_cached_signature(self):
        data = self.refresh()
        sha = data["files"][0]["sha256"]
        # Simulate stale stat evidence (e.g. a filesystem or untrusted inventory
        # returning a matching fingerprint despite changed bytes).
        self.file.write_bytes(b"different bytes")
        info = self.file.lstat()
        data["files"][0]["size_bytes"] = info.st_size
        data["files"][0]["file_signature"] = {"size": info.st_size, "mtime_ns": info.st_mtime_ns,
                                              "ctime_ns": info.st_ctime_ns, "device": info.st_dev,
                                              "inode": info.st_ino}
        self.inv.write_text(json.dumps(data), encoding="utf-8")
        fast = self.refresh("--scan-mode", "fast")
        if info.st_ino > 0 and info.st_dev >= 0:
            self.assertEqual(fast["files"][0]["sha256"], sha)
            self.assertEqual(fast["scan_stats"]["reused_hashes"], 1)
        strict = self.refresh("--scan-mode", "strict")
        self.assertNotEqual(strict["files"][0]["sha256"], sha)
        self.assertEqual(strict["files"][0]["sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        self.assertEqual(strict["scan_stats"]["hashed_files"], 1)

    def test_changed_skipped_duplicate_refuses_copy(self):
        duplicate = self.root / "z-duplicate.mobi"
        duplicate.write_bytes(self.file.read_bytes())
        sha = self.refresh()["files"][0]["sha256"]
        update = self.base / "labels.json"
        update.write_text(json.dumps({"books": {sha: {"category": ["Mathematics"],
                         "confidence": "high"}}}), encoding="utf-8")
        self.cli("merge-labels", "--workspace", self.work, "--updates", update)
        self.refresh("--scan-mode", "fast")
        plan = self.base / "plan.json"
        dest = self.base / "organized"
        self.cli("plan", "--workspace", self.work, "--destination", dest, "--out", plan)
        self.assertEqual(read(plan)["operations"][0]["duplicates_skipped"], ["z-duplicate.mobi"])
        duplicate.write_bytes(b"not actually a duplicate now")
        self.cli("apply", "--plan", plan, "--confirm-copy", ok=False)
        self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
