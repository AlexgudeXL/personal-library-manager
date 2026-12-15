"""Measure and verify a synthetic end-to-end CLI workload; never open real books."""
import argparse
import csv
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from time import perf_counter

from generate_dataset import MAX_BOOKS, PROFILES, generate, sha256, spec, write_book

CLI = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts" / "library.py"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(condition, message):
    # Unlike assert, remains enabled under python -O.
    if not condition:
        raise RuntimeError(message)


def benchmark(books, profile, copy=False):
    timings = {}

    def run(stage, *args):
        started = perf_counter()
        result = subprocess.run(
            [sys.executable, str(CLI), *map(str, args)], capture_output=True,
            text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"},
            timeout=600,
        )
        timings[stage] = round(perf_counter() - started, 6)
        if result.returncode:
            raise RuntimeError(f"{stage} failed: {result.stdout}\n{result.stderr}")
        return result.stdout

    with tempfile.TemporaryDirectory(prefix="plm-bench-") as tmp:
        base = Path(tmp)
        fixture = base / "fixture"
        start = perf_counter()
        manifest = generate(fixture, books, profile)
        timings["generate"] = round(perf_counter() - start, 6)
        source = fixture / "books"
        work = base / "workspace"
        inventory_path = work / "inventory.json"
        labels_path = work / "classifications.json"
        expected = {entry["path"]: entry["sha256"]
                    for entry in manifest["books"] + manifest["duplicates"]}
        original_hashes = set(expected.values())
        duplicate_count = len(manifest["duplicates"])

        def inventory():
            data = read(inventory_path)
            check(not data["errors"], f"scan errors: {data['errors'][:3]}")
            check({x["path"]: x["sha256"] for x in data["files"]} == expected,
                  "inventory path/hash mismatch")
            check(len(data["duplicate_groups"]) == duplicate_count, "incorrect duplicate count")
            return data

        run("init", "init-workspace", "--root", source, "--workspace", work, "--batch-size", 25)
        run("initial_scan", "refresh-workspace", "--workspace", work)
        initial = inventory()
        byte_count = sum(x["size_bytes"] for x in initial["files"])
        by_path = {x["path"]: x for x in initial["files"]}
        for book in manifest["books"]:
            metadata = by_path[book["path"]]["metadata"]
            if book["kind"] == "epub":
                check(metadata["title"] == book["title"] and metadata["language"] == book["language"]
                      and metadata["metadata_source"] == "epub-package", "EPUB metadata mismatch")
            else:
                check(metadata["title_source"] == "filename", "expected filename fallback")
                if book["kind"] == "broken_epub":
                    check(bool(metadata.get("note")), "missing malformed EPUB fallback diagnostic")

        def queue(stage):
            return json.loads(run(stage, "pending", "--workspace", work))

        initial_queue = queue("initial_queue")
        check(initial_queue["pending_total"] == books and
              len(initial_queue["selected"]) == min(25, books), "incorrect initial queue")
        labels = {entry["sha256"]: {"category": entry["category"], "confidence": "high",
                                   "status": "reference"} for entry in manifest["books"]}
        # One deliberately uncertain label exercises review/hold behavior, not LLM accuracy.
        review_hash = manifest["books"][0]["sha256"]
        labels[review_hash] = {"category": ["Unclassified"], "confidence": "low", "status": "reading"}
        updates = base / "updates.json"
        updates.write_text(json.dumps({"books": labels}), encoding="utf-8")
        run("merge_labels", "merge-labels", "--workspace", work, "--updates", updates)
        run("unchanged_scan", "refresh-workspace", "--workspace", work)
        inventory()
        unchanged = queue("unchanged_queue")
        check(unchanged["pending_total"] == 0 and unchanged["review_total"] == 1,
              "unchanged refresh unexpectedly changes queues")
        check(read(labels_path)["books"] == labels, "unchanged refresh altered labels")

        # Only mutate files created inside our temporary directory. Avoid duplicate originals.
        changes = min(100, max(1, books // 10))
        candidates = manifest["books"][duplicate_count:duplicate_count + 2 * changes]
        for book in candidates[:changes]:
            old = source / book["path"]
            new = old.with_name("renamed - " + old.name)
            old.rename(new)
            expected[new.relative_to(source).as_posix()] = expected.pop(book["path"])
        for book in candidates[changes:]:
            path = source / book["path"]
            write_book(path, book, revision=1)
            expected[book["path"]] = sha256(path)
        for index in range(books, books + changes):
            book = spec(index, profile)
            path = source / book["path"]
            write_book(path, book)
            expected[book["path"]] = sha256(path)

        run("incremental_scan", "refresh-workspace", "--workspace", work)
        inventory()
        pending = queue("incremental_queue")
        added_hashes = set(expected.values()) - original_hashes
        check(len(added_hashes) == 2 * changes and pending["pending_total"] == len(added_hashes)
              and pending["review_total"] == 1 and len(pending["selected"]) == min(25, 2 * changes)
              and all(x["sha256"] in added_hashes for x in pending["selected"]),
              "incremental queue mismatch")
        check(read(labels_path)["books"] == labels, "historical labels not preserved")

        catalog = base / "catalog.csv"
        run("catalog", "catalog", "--workspace", work, "--out", catalog)
        with catalog.open(encoding="utf-8-sig", newline="") as stream:
            check({row["sha256"] for row in csv.DictReader(stream)} == set(expected.values()),
                  "catalog distinct hashes mismatch")
        plan_path = base / "plan.json"
        destination = base / "organized"
        run("plan", "plan", "--workspace", work, "--destination", destination, "--out", plan_path)
        plan = read(plan_path)
        eligible = (set(expected.values()) & original_hashes) - {review_hash}
        check(len(plan["operations"]) == len(eligible) and
              {op["sha256"] for op in plan["operations"]} == eligible
              and {op["sha256"] for op in plan["review"]} == added_hashes | {review_hash},
              "copy plan does not match eligible/review hashes")
        check(not destination.exists(), "preview created destination")
        if copy:
            log = base / "copies.jsonl"
            run("apply_copy", "apply", "--plan", plan_path, "--confirm-copy", "--log", log)
            for op in plan["operations"]:
                check(sha256(destination / op["target"]) == op["sha256"], "copied hash mismatch")
            records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            check(records[-1]["copied"] == len(eligible) and records[-1]["errors"] == 0,
                  "copy log mismatch")
            check({p.relative_to(source).as_posix(): sha256(p) for p in source.rglob("*") if p.is_file()}
                  == expected, "copy altered source files")
        return {
            "schema": 1, "result": "passed", "synthetic_only": True, "profile": profile,
            "platform": platform.platform(), "python": platform.python_version(),
            "unique_books_initial": books, "physical_files_initial": manifest["physical_files"],
            "input_bytes_initial": byte_count, "duplicate_groups": duplicate_count,
            "renamed": changes, "modified": changes, "added": changes,
            "pending_after_refresh": pending["pending_total"], "review_after_refresh": 1,
            "historical_labels_preserved": len(labels), "plan_copies": len(eligible),
            "plan_review": len(plan["review"]), "copy_verified": copy, "seconds": timings,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books", type=int, default=100, metavar="10..10000")
    parser.add_argument("--profile", choices=PROFILES, default="mixed")
    parser.add_argument("--copy", action="store_true", help="Also copy and verify synthetic books inside temp storage")
    parser.add_argument("--report", type=Path, help="Optional new JSON report; no overwrite")
    args = parser.parse_args()
    if not 10 <= args.books <= MAX_BOOKS:
        parser.error(f"--books must be between 10 and {MAX_BOOKS}")
    try:
        if args.report is not None and args.report.exists():
            raise FileExistsError(f"report already exists: {args.report}")
        result = benchmark(args.books, args.profile, args.copy)
        if args.report is not None:
            with args.report.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
