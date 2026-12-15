"""Synthetic incremental-workspace benchmark; never reads a real book library."""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import tempfile
from time import perf_counter

CLI = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts" / "library.py"


def run(*args):
    start = perf_counter()
    result = subprocess.run([sys.executable, str(CLI), *map(str, args)],
                            capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return perf_counter() - start, result.stdout


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books", type=int, default=500, choices=range(50, 2001), metavar="50..2000")
    args = parser.parse_args()
    n = args.books
    # Files deliberately use filename fallback: this measures hashing and queue work,
    # not PDF parsing, OCR, network lookup, or LLM classification latency.
    payload = b"synthetic data " * 4096
    with tempfile.TemporaryDirectory(prefix="plm-benchmark-") as tmp:
        base = Path(tmp)
        source, work = base / "books", base / "work"
        source.mkdir()
        for i in range(n):
            (source / f"book-{i:05}.mobi").write_bytes(str(i).encode() + payload)
        run("init-workspace", "--root", source, "--workspace", work, "--batch-size", 25)
        first, _ = run("refresh-workspace", "--workspace", work)
        inventory = read(work / "inventory.json")
        # Simulate human/agent-approved classification labels, not model accuracy.
        updates = base / "updates.json"
        updates.write_text(json.dumps({"books": {
            entry["sha256"]: {"category": ["Mathematics"], "confidence": "high", "status": "reference"}
            for entry in inventory["files"]
        }}), encoding="utf-8")
        merge, _ = run("merge-labels", "--workspace", work, "--updates", updates)
        changes = min(10, n // 5)
        for i in range(changes):
            old = source / f"book-{i:05}.mobi"
            old.rename(source / f"renamed-{i:05}.mobi")
        for i in range(changes, changes * 2):
            (source / f"book-{i:05}.mobi").write_bytes(b"new version " + str(i).encode() + payload)
        for i in range(changes):
            (source / f"added-{i:05}.mobi").write_bytes(b"new book " + str(i).encode() + payload)
        incremental, _ = run("refresh-workspace", "--workspace", work)
        queue_time, queue_json = run("pending", "--workspace", work)
        queue = json.loads(queue_json)
        assert queue["pending_total"] == changes * 2, queue["pending_total"]
        assert len(queue["selected"]) == min(25, changes * 2)
        assert queue["review_total"] == 0
        labels = read(work / "classifications.json")["books"]
        assert len(labels) == n and all(v["status"] == "reference" for v in labels.values())
        print(json.dumps({"synthetic_books": n, "bytes_per_file_approx": len(payload),
                          "initial_scan_seconds": round(first, 3), "merge_seconds": round(merge, 3),
                          "incremental_scan_seconds": round(incremental, 3), "queue_seconds": round(queue_time, 3),
                          "renamed_files": changes, "changed_files": changes, "added_files": changes,
                          "pending": queue["pending_total"], "preserved_label_count": len(labels)}, indent=2))


if __name__ == "__main__":
    main()
