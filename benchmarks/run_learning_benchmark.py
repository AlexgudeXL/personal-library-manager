"""Verify the v0.3.0 reading, learning, study and Obsidian workflow on fictional books."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter

from generate_dataset import MAX_BOOKS, PROFILES, generate, sha256
from run_benchmark import check, read

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"


def topic(i):
    return f"Synthetic topic {i:05d}"


def assessment(i, books):
    return {"difficulty": "L" + str(1 + (i % 25) // 5),
            "confidence": "low" if i == books - 1 else "high",
            "prerequisites": [] if i % 25 == 0 else [{"topic": topic(i - 1), "importance": "required"}],
            "topics": [topic(i)], "background": "Synthetic benchmark only",
            "rationale": "Deterministic fictional prerequisites; not an AI evaluation.",
            "evidence": [{"source": "user", "detail": "Synthetic ground truth"}]}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def benchmark(books, profile, preview_dir=None):
    timings = {}

    def run(stage, script, *args, parse=True):
        started = perf_counter()
        result = subprocess.run([sys.executable, str(SCRIPTS / (script + ".py")), *map(str, args)],
                                capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONUTF8": "1"}, timeout=600)
        timings[stage] = round(perf_counter() - started, 6)
        if result.returncode:
            raise RuntimeError(f"{stage} failed: {result.stdout}\n{result.stderr}")
        return json.loads(result.stdout) if parse else result.stdout

    with tempfile.TemporaryDirectory(prefix="plm-learning-bench-") as tmp:
        base = Path(tmp).resolve()
        fixture, work, export = base / "fixture", base / "work", base / "export"

        def cli(stage, script, *args, parse=True):
            return run(stage, script, *args, "--workspace", work, parse=parse)

        started = perf_counter()
        manifest = generate(fixture, books, profile)
        timings["generate"] = round(perf_counter() - started, 6)
        entries = manifest["books"]
        source = fixture / "books"
        hashes = [x["sha256"] for x in entries]
        expected = {x["path"]: x["sha256"] for x in entries + manifest["duplicates"]}
        cli("init", "library", "init-workspace", "--root", source, parse=False)
        cli("scan", "library", "refresh-workspace", parse=False)
        inventory = read(work / "inventory.json")
        check(not inventory["errors"] and {x["path"]: x["sha256"] for x in inventory["files"]} == expected,
              "scan does not match synthetic ground truth")
        labels = {x["sha256"]: {"title": x["title"], "category": x["category"],
                                 "status": "reading", "confidence": "high"} for x in entries}
        patch = base / "labels.json"
        save_json(patch, {"books": labels})
        cli("merge_labels", "library", "merge-labels", "--updates", patch, parse=False)
        protected = {name: (work / name).read_bytes() for name in
                     ("profile.json", "inventory.json", "classifications.json")}

        no_state = cli("legacy_stats", "dashboard", "stats")
        check(no_state["library"]["distinct_books"] == books and no_state["activity"]["total_minutes"] == 0,
              "legacy workspace stats mismatch")
        check(not any((work / f).exists() for f in ("reading.json", "learning.json", "study.json")),
              "read-only upgrade created state")
        pending = cli("learning_pending", "learning", "pending")
        check(pending["pending_total"] == books and
              len(pending["selected"]) == min(25, books), "learning queue mismatch")

        assessments = {sha: assessment(i, books) for i, sha in enumerate(hashes)}
        update = base / "assessments.json"
        save_json(update, {"schema": 1, "books": assessments})
        cli("merge_assessments", "learning", "merge-assessments", "--updates", update)
        queue = cli("learning_review", "learning", "pending", "--review")
        check(queue["pending_total"] == 0 and queue["review_total"] == 1, "assessment review mismatch")

        # Bulk seed deterministic reading fixture records to avoid timing N
        # separate whole-workspace CLI writes. Validate with the real reader,
        # then exercise public progress and session mutation commands.
        started = perf_counter()
        reading = {"schema": 1, "books": {
            sha: {"progress": {"unit": "percent", "current": 25, "total": None,
                                "updated_at": "2025-01-01T00:00:00+00:00"},
                  "sessions": [{"id": "fixture", "date": "2025-01-01" if i % 2 == 0 else "2025-01-02",
                                "minutes": 15, "note": "Private synthetic note"}]}
            for i, sha in enumerate(hashes)}}
        save_json(work / "reading.json", reading)
        timings["seed_reading_fixture"] = round(perf_counter() - started, 6)
        cli("progress", "reading", "progress", "--sha256", hashes[1], "--percent", 100)
        session_args = ("session", "--sha256", hashes[1], "--minutes", 5,
                        "--date", "2025-01-02", "--session-id", "retry-test", "--note", "Private synthetic note")
        cli("session", "reading", *session_args)
        saved_reading = (work / "reading.json").read_bytes()
        cli("session_retry", "reading", *session_args)
        check((work / "reading.json").read_bytes() == saved_reading, "session retry mutated state")
        summary = cli("reading_summary", "reading", "summary")
        check(summary["session_count"] == books + 1 and summary["total_minutes"] == 15 * books + 5,
              "reading summary mismatch")
        cli("profile", "study", "set-profile", "--background", "Synthetic reader", "--known-topic", topic(0))
        goal_idx = min(24, books - 2)
        goal_args = ("--title", "Synthetic learning path", "--goal-topic", topic(goal_idx),
                     "--goal-topic", topic(books - 1), "--goal-topic", "Unowned synthetic topic")
        plan = cli("preview", "study", "preview", *goal_args)
        check([s["sha256"] for s in plan["steps"]] == hashes[1:goal_idx + 1], "plan ordering mismatch")
        check(plan["unresolved_goals"] == [topic(books - 1), "Unowned synthetic topic"],
              "uncertain/unavailable goals were not retained")
        check(plan["next_sha256"] is None and plan["steps"][0]["read_complete"] and not plan["steps"][1]["ready"],
              "reading completion incorrectly unlocked knowledge")
        cli("save_plan", "study", "save", "--id", "benchmark", *goal_args, "--review-date", "2025-02-03")
        cli("confirm_topic", "study", "set-profile", "--background", "Synthetic reader",
            "--known-topic", topic(0), "--known-topic", topic(1))
        plan = cli("show_plan", "study", "show", "--id", "benchmark")
        check(plan["next_sha256"] == hashes[2], "confirmed knowledge did not unlock next step")
        due = cli("reviews", "study", "reviews", "--on", "2025-02-03")
        check([p["id"] for p in due["due"]] == ["benchmark"], "review date mismatch")

        stats = cli("stats", "dashboard", "stats")
        check(stats["library"]["distinct_books"] == books and
              stats["library"]["physical_files"] == manifest["physical_files"] and
              stats["activity"]["total_minutes"] == 15 * books + 5 and
              stats["activity"]["session_count"] == books + 1 and
              stats["plans"][0]["read_complete_steps"] == 1 and
              stats["plans"][0]["confirmed_goal_topics"] == [], "dashboard totals mismatch")
        filtered = cli("filtered_stats", "dashboard", "stats", "--since", "2025-01-02", "--until", "2025-01-02")
        check(filtered["activity"]["total_minutes"] == 15 * (books // 2) + 5,
              "inclusive date filter mismatch")

        def export_cli(stage):
            return cli(stage, "dashboard", "obsidian", "--out-dir", export)

        first = export_cli("obsidian_initial")
        notes = read(export / ".plm-export.json")["files"]
        check(first["created"] == 2 * books + 3 and first["created"] == len(notes)
              and not first["conflicts"], "initial generated note count mismatch")
        started = perf_counter()
        check(all(sha256(export / name) == digest for name, digest in notes.items()),
              "manifest checksum mismatch")
        timings["verify_export_hashes"] = round(perf_counter() - started, 6)
        manual_rel = "Books/plm-book-" + hashes[1] + ".md"
        manual = export / manual_rel
        clean_card = manual.read_text(encoding="utf-8")
        target = "plm-topic-" + hashlib.sha256(topic(1).casefold().encode()).hexdigest()
        check("[[" + target + "|" in clean_card and
              "[[plm-book-" + hashes[1] + "|" in (export / "Topics" / (target + ".md")).read_text(encoding="utf-8"),
              "reciprocal topic links missing")
        check("Private synthetic note" not in clean_card and str(source) not in clean_card,
              "private content leaked into generated card")
        repeat = export_cli("obsidian_unchanged")
        check(repeat["unchanged"] == first["created"] and repeat["updated"] == repeat["created"] == 0
              and not repeat["conflicts"], "unchanged export not idempotent")

        manual.write_bytes(manual.read_bytes() + b"\nSynthetic handwritten note.\n")
        manual_bytes = manual.read_bytes()
        unmanaged = export / "My own note.md"
        unmanaged.write_bytes(b"keep me")
        cli("progress_update", "reading", "progress", "--sha256", hashes[2], "--percent", 50)
        change = export_cli("obsidian_after_progress")
        check(manual_rel in change["conflicts"] and manual.read_bytes() == manual_bytes and
              unmanaged.read_bytes() == b"keep me" and change["updated"] > 0, "manual note protection failed")
        check(all((work / name).read_bytes() == original for name, original in protected.items()),
              "learning workflow altered legacy workspace files")

        # Remove only the synthetic goal book and all of its exact duplicates.
        # Historical progress, assessment and saved-plan reference must survive.
        removed = [name for name, sha in expected.items() if sha == hashes[goal_idx]]
        for name in removed:
            (source / name).unlink()
            del expected[name]
        cli("refresh_absent", "library", "refresh-workspace", "--scan-mode", "fast", parse=False)
        after = cli("stats_absent", "dashboard", "stats")
        check(after["library"]["distinct_books"] == books - 1 and
              after["activity"]["historical_minutes"] == 15 and
              after["activity"]["total_minutes"] == stats["activity"]["total_minutes"] and
              after["plans"][0]["needs_replan"], "historical reading or replan state lost")
        check(read(work / "classifications.json")["books"] == labels, "historical label changed")
        check(read(work / "learning.json")["books"] == assessments, "historical assessment changed")
        started = perf_counter()
        check({p.relative_to(source).as_posix(): sha256(p) for p in source.rglob("*") if p.is_file()} == expected,
              "learning/export workflow modified source files")
        timings["verify_sources"] = round(perf_counter() - started, 6)

        if preview_dir is not None:
            # Static disposable demo for manual Obsidian rendering, not a
            # refreshable export: the manifest belongs to the temporary work.
            shutil.copytree(export, preview_dir, ignore=shutil.ignore_patterns(".plm-export.json"))
        return {"schema": 1, "result": "passed", "synthetic_only": True, "profile": profile,
                "platform": platform.platform(), "python": platform.python_version(),
                "unique_books_initial": books, "physical_files_initial": manifest["physical_files"],
                "assessed_books": books, "planned_steps": goal_idx, "unresolved_goals": 2,
                "recorded_minutes": stats["activity"]["total_minutes"],
                "recorded_sessions": stats["activity"]["session_count"],
                "historical_minutes": after["activity"]["historical_minutes"],
                "generated_notes": first["created"], "manual_note_preserved": True,
                "export_verified": True, "sources_verified": True,
                "legacy_state_preserved": True, "no_inferred_mastery": True, "seconds": timings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--books", type=int, default=100, metavar="10..10000")
    parser.add_argument("--profile", choices=PROFILES, default="fast")
    parser.add_argument("--report", type=Path, help="New report JSON file; refuses overwrite")
    parser.add_argument("--obsidian-preview", type=Path, help="New folder for static synthetic Markdown preview")
    args = parser.parse_args()
    if not 10 <= args.books <= MAX_BOOKS:
        parser.error(f"--books must be between 10 and {MAX_BOOKS}")
    try:
        for path in (args.report, args.obsidian_preview):
            if path is not None and (path.exists() or path.is_symlink()):
                raise FileExistsError(f"Output already exists: {path}")
        if args.report and args.obsidian_preview and args.report.resolve() == args.obsidian_preview.resolve():
            raise ValueError("Report and preview paths must be different")
        result = benchmark(args.books, args.profile, args.obsidian_preview)
        if args.report is not None:
            with args.report.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Learning benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
