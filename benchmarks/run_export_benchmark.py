"""Measure the real Obsidian publisher with isolated, synthetic Markdown files.

Unlike run_learning_benchmark.py, this measures publish_notes only. It does
not scan a library, render book cards, launch Obsidian, or access personal data.
"""
import argparse
import cProfile
import hashlib
import json
from pathlib import Path
import platform
import pstats
import sys
import tempfile
from time import perf_counter


SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "personal-library-manager" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dashboard


MIN_NOTES, MAX_NOTES = 10, 50000
NOTE_BYTES = 1024
MANUAL = b"\nSynthetic manual edit; keep these bytes.\n"
UNMANAGED = b"# Synthetic independent note\n"
WORKSPACE_SENTINEL = b"Synthetic workspace; must remain unchanged.\n"


def digest(data):
    # Independent verification of the publisher's manifest.
    return hashlib.sha256(data).hexdigest()


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def payload(index):
    header = f"# Fictional note {index:05d}\n\nTopic: synthetic export benchmark.\n".encode("utf-8")
    return header + b"x" * (NOTE_BYTES - len(header) - 1) + b"\n"


def fixture(notes):
    files = {"Dashboard.md": payload(0),
             "Plans/plm-plan-" + digest(b"synthetic-plan") + ".md": payload(1)}
    for i in range(2, notes):
        folder, prefix = ("Books", "book") if i % 2 == 0 else ("Topics", "topic")
        files[f"{folder}/plm-{prefix}-{digest(f'synthetic-{i}'.encode())}.md"] = payload(i)
    return files


def profile_calls(profiler):
    """Report Python call counts, not OS-level syscall counts.

    Cumulative times overlap when measured functions call one another. Keys
    are stable across benchmark runs, even if a helper is no longer called.
    """
    stats = pstats.Stats(profiler).stats
    targets = {"publish_notes": dashboard.publish_notes,
               "checked_path": getattr(dashboard, "checked_path", None),
               "reject_links": getattr(dashboard, "reject_links", None),
               "checksum": getattr(dashboard, "checksum", None),
               "replace_bytes": getattr(dashboard, "replace_bytes", None),
               "write_manifest": getattr(dashboard, "write_json", None),
               "path_stat": Path.stat, "path_lstat": Path.lstat,
               "path_resolve": Path.resolve, "path_read_bytes": Path.read_bytes,
               "path_mkdir": Path.mkdir}
    result = {}
    for name, function in targets.items():
        code = getattr(function, "__code__", None)
        key = (code.co_filename, code.co_firstlineno, code.co_name) if code else None
        _, calls, _, cumulative, _ = stats.get(key, (0, 0, 0, 0, {}))
        result[name] = {"calls": calls, "cumulative_seconds": round(cumulative, 6)}
    return result


def verify(out, workspace, actual, managed):
    """Verify all expected bytes and manifest entries outside timed publication."""
    manifest_path = out / ".plm-export.json"
    names = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    check(names == set(actual) | {".plm-export.json"}, "unexpected export file set")
    for name, data in actual.items():
        check((out / name).read_bytes() == data, f"export bytes differ: {name}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    check(manifest["schema"] == 1 and manifest["files"] == {n: digest(b) for n, b in managed.items()},
          "manifest checksum mismatch")
    check({p.name for p in workspace.iterdir()} == {"sentinel.txt"}
          and (workspace / "sentinel.txt").read_bytes() == WORKSPACE_SENTINEL,
          "synthetic workspace changed")


def benchmark(notes, profile=False):
    if not MIN_NOTES <= notes <= MAX_NOTES:
        raise ValueError(f"--notes must be between {MIN_NOTES} and {MAX_NOTES}")
    start = perf_counter()
    files = fixture(notes)
    fixture_seconds = round(perf_counter() - start, 6)
    stages = {}
    with tempfile.TemporaryDirectory(prefix="plm-export-bench-") as tmp:
        base = Path(tmp).resolve()
        workspace, out = base / "workspace", base / "export"
        workspace.mkdir()
        (workspace / "sentinel.txt").write_bytes(WORKSPACE_SENTINEL)

        def stage(name, requested, actual, managed, expected, conflict_names=()):
            profiler = cProfile.Profile() if profile else None
            start = perf_counter()
            if profiler:
                result = profiler.runcall(dashboard.publish_notes, out, requested, workspace)
            else:
                result = dashboard.publish_notes(out, requested, workspace)
            seconds = round(perf_counter() - start, 6)
            check(tuple(result[key] for key in ("created", "updated", "unchanged")) == expected,
                  f"{name}: unexpected publisher counts")
            check(result["conflicts"] == list(conflict_names) and not result["stale"],
                  f"{name}: unexpected conflicts or stale paths")
            start = perf_counter()
            verify(out, workspace, actual, managed)
            verify_seconds = round(perf_counter() - start, 6)
            report = {"seconds": seconds, "verify_seconds": verify_seconds,
                      **{key: result[key] for key in ("created", "updated", "unchanged")},
                      "conflicts": len(result["conflicts"]), "stale": len(result["stale"]),
                      "verified": True}
            if profiler:
                report["profile"] = profile_calls(profiler)
            stages[name] = report

        stage("initial", files, files, files, (notes, 0, 0))
        stage("unchanged", files, files, files, (0, 0, notes))

        # Change two generated notes, edit a third by hand, and add a
        # completely unrelated note. The edited note must be reported even
        # though its newly generated payload would otherwise be unchanged.
        update_book, manual_book = [name for name in files if name.startswith("Books/")][:2]
        manual_bytes = files[manual_book] + MANUAL
        (out / manual_book).write_bytes(manual_bytes)
        (out / "My own note.md").write_bytes(UNMANAGED)
        changed = dict(files)
        changed["Dashboard.md"] += b"\nSynthetic progress updated.\n"
        changed[update_book] += b"\nSynthetic progress updated.\n"
        actual = {**changed, manual_book: manual_bytes, "My own note.md": UNMANAGED}
        stage("small_update", changed, actual, changed, (0, 2, notes - 3), (manual_book,))

    return {"schema": 1, "result": "passed", "synthetic_only": True,
            "scope": "publish_notes", "platform": platform.platform(),
            "python": platform.python_version(), "profile_enabled": profile,
            "generated_notes": notes, "initial_payload_bytes": notes * NOTE_BYTES,
            "fixture_seconds": fixture_seconds, "stages": stages,
            "manual_note_preserved": True, "unmanaged_note_preserved": True,
            "workspace_preserved": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=int, default=2003, metavar="10..50000")
    parser.add_argument("--profile", action="store_true",
                        help="Collect Python call counts and overlapping cumulative times; adds overhead")
    args = parser.parse_args()
    if not MIN_NOTES <= args.notes <= MAX_NOTES:
        parser.error(f"--notes must be between {MIN_NOTES} and {MAX_NOTES}")
    try:
        print(json.dumps(benchmark(args.notes, args.profile), indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(1, f"Export benchmark failed: {exc}\n")


if __name__ == "__main__":
    main()
