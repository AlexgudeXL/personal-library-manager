#!/usr/bin/env python3
"""Generate local reading statistics and conservatively refresh Obsidian notes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

from library import (SHA, STATUSES, category_allowed, group_files, inside,
                     load_workspace, read_json, safe_report, separate, write_json)
from learning import LEVELS, normalized, review_reasons, validate_state as validate_learning
from reading import abstract_book, load_reading
from study import load_state as load_study, plan_view, valid_date

MANIFEST = ".plm-export.json"
MANAGED = re.compile(r"(?:Dashboard\.md|Books/plm-book-[0-9a-f]{64}\.md|"
                     r"Topics/plm-topic-[0-9a-f]{64}\.md|Plans/plm-plan-[0-9a-f]{64}\.md)")


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def topic_name(topic):
    return "plm-topic-" + checksum(normalized(topic).encode("utf-8"))


def book_name(sha):
    return "plm-book-" + sha


def plan_name(key):
    return "plm-plan-" + checksum(key.encode("utf-8"))


def category(sha, labels, profile):
    value = labels.get(sha, {}).get("category", ["Unclassified"])
    return " / ".join(value) if category_allowed(value, profile) else "Unclassified"


def date_range(since, until):
    if since is not None:
        valid_date(since)
    if until is not None:
        valid_date(until)
    if since is not None and until is not None and since > until:
        raise ValueError("Start date must not be later than end date")


def statistics(groups, labels, profile, assessments, reading, plans, since=None, until=None):
    date_range(since, until)
    statuses = Counter({k: 0 for k in sorted(STATUSES)})
    levels = Counter({k: 0 for k in (*LEVELS, "unknown")})
    categories = Counter()
    assessed = review = 0
    for sha in groups:
        statuses[labels.get(sha, {}).get("status", "unknown")] += 1
        categories[category(sha, labels, profile)] += 1
        a = assessments.get(sha)
        levels[(a["difficulty"] or "unknown") if a else "unknown"] += 1
        if a is not None:
            assessed += 1
            review += bool(review_reasons(a))
    by_day, by_category = Counter(), Counter()
    minutes = count = historical = 0
    for sha, data in reading.items():
        for session in data["sessions"]:
            day = session["date"]
            if (since is not None and day < since) or (until is not None and day > until):
                continue
            duration = session["minutes"]
            minutes += duration
            count += 1
            by_day[day] += duration
            if sha not in groups:
                historical += duration
                by_category["Historical / absent"] += duration
            else:
                by_category[category(sha, labels, profile)] += duration
    plan_stats = [
        {"id": p["id"], "title": p["title"], "step_count": len(p["steps"]),
         "read_complete_steps": sum(s["read_complete"] for s in p["steps"]),
         "confirmed_goal_topics": p["confirmed_goal_topics"],
         "goal_count": len(p["goal_topics"]), "unresolved_goals_at_save": p["unresolved_goals"],
         "needs_replan": p["needs_replan"], "next_sha256": p["next_sha256"],
         "review_date": p["review_date"]}
        for p in plans
    ]
    return {"schema": 1, "library": {
                "distinct_books": len(groups), "physical_files": sum(len(v) for v in groups.values()),
                "status_counts": dict(statuses), "difficulty_counts": dict(levels),
                "category_counts": dict(sorted(categories.items())),
                "assessed_books": assessed, "review_assessments": review,
                "books_with_progress": sum(sha in reading and reading[sha]["progress"] is not None for sha in groups)},
            "activity": {"since": since, "until": until, "total_minutes": minutes,
                         "session_count": count, "historical_minutes": historical,
                         "minutes_by_day": dict(sorted(by_day.items())),
                         "minutes_by_category": dict(sorted(by_category.items()))},
            "plans": plan_stats}


def clean(value):
    return " ".join(str(value).split())


def md(value):
    # Imported text must remain inert even if it contains Obsidian directives,
    # raw HTML, comment/MathJax delimiters, wikilinks or Markdown punctuation.
    text = html.escape(clean(value), quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+.!|~%$=^:])", r"\\\1", text)


def link(stem, alias):
    # The target is always an internally generated, ASCII-only stem.
    alias = clean(alias).translate(str.maketrans({"[": "［", "]": "］", "|": "｜",
                                                 "\\": "＼", "#": "＃", "^": "＾"}))
    return "[[" + stem + "|" + md(alias) + "]]"


def yaml_header(fields):
    return "---\n" + "\n".join(f"{key}: {json.dumps(value, ensure_ascii=False)}"
                               for key, value in fields.items()) + "\n---\n"


def lines_for_counts(title, counts):
    return ["", "## " + title, "", *[f"- {md(k)}: {v}" for k, v in counts.items()]]


def note_text(fields, lines):
    return (yaml_header(fields) + "\n" + "\n".join(lines).rstrip() + "\n").encode("utf-8")


def rendered_notes(groups, labels, profile, assessments, reading, plans, stats):
    # Include historical records with reading activity, assessment or saved paths;
    # they retain their exact content identity and are visibly marked absent.
    hashes = sorted(set(groups) | set(assessments) | set(reading) |
                    {s["sha256"] for p in plans for s in p["steps"]})
    books = {sha: abstract_book(sha, reading, groups, labels) for sha in hashes}
    titles = {sha: clean(b["title"] or ("Book " + sha[:12])) for sha, b in books.items()}
    topic_rows = {}
    book_plans = defaultdict(list)

    def topic_row(t):
        return topic_rows.setdefault(normalized(t), {"name": clean(t), "coverage": set(),
                                                     "required": set(), "recommended": set(), "plans": set()})

    for sha in hashes:
        a = assessments.get(sha)
        if a is None:
            continue
        for t in a["topics"] or []:
            topic_row(t)["coverage"].add(sha)
        for p in a["prerequisites"] or []:
            topic_row(p["topic"])[p["importance"]].add(sha)
    for p in plans:
        for step in p["steps"]:
            book_plans[step["sha256"]].append(p)
        for t in p["goal_topics"]:
            topic_row(t)["plans"].add(p["id"])
    plan_index = {p["id"]: p for p in plans}
    files = {}
    for sha, b in books.items():
        a = assessments.get(sha)
        title = titles[sha]
        label = labels.get(sha, {})
        entry = groups[sha][0] if sha in groups else {}
        metadata = entry.get("metadata", {})
        raw_authors = label.get("authors", metadata.get("authors", []))
        authors = [clean(v) for v in raw_authors if isinstance(v, str)] if isinstance(raw_authors, list) else []
        language = label.get("language", metadata.get("language")) or None
        progress = b["progress"]
        progress_label = (f"{progress['current']} {progress['unit']}" +
                          (f" / {progress['total']}" if progress["total"] is not None else "")
                          if progress else "Not recorded")
        if progress and progress["percent"] is not None and progress["unit"] != "percent":
            progress_label += f" (~{progress['percent']}%)"
        lines = ["# " + md(title), "", f"- Present in latest inventory: {b['present']}",
                 f"- Classification: {md(category(sha, labels, profile))}",
                 f"- Authors: {md(', '.join(authors) or 'Unknown')}",
                 f"- Format: {md(entry.get('format') or 'Unknown')}",
                 f"- Reading status: {md(b['status'])}", f"- Progress: {md(progress_label)}",
                 f"- Recorded minutes (all time): {b['total_minutes']}",
                 f"- Recorded sessions (all time): {b['session_count']}"]
        if a:
            lines += ["", "## Learning assessment", "",
                      f"- Difficulty: {md(a['difficulty'] or 'Unknown')}",
                      f"- Confidence: {md(a['confidence'])}",
                      f"- Review required: {bool(review_reasons(a))}",
                      f"- Background: {md(a['background'] or 'Unknown')}",
                      f"- Rationale: {md(a['rationale'])}"]
            for heading, values in (("Core topics", a["topics"]),
                                    ("Required prerequisites", [x["topic"] for x in a["prerequisites"]
                                     if x["importance"] == "required"] if a["prerequisites"] is not None else None),
                                    ("Recommended prerequisites", [x["topic"] for x in a["prerequisites"]
                                     if x["importance"] == "recommended"] if a["prerequisites"] is not None else None)):
                lines += ["", "### " + heading, ""]
                lines += ["Unknown" if values is None else "None recorded"] if not values else [
                    "- " + link(topic_name(t), t) for t in values]
        if book_plans[sha]:
            lines += ["", "## Saved plans", ""]
            lines += ["- " + link(plan_name(p["id"]), p["title"]) for p in book_plans[sha]]
        lines += ["", "Keep personal notes in separate files. This file is generated."]
        fields = {"title": title, "tags": ["plm/book"], "sha256": sha, "present": b["present"],
                  "category": category(sha, labels, profile), "authors": authors,
                  "format": entry.get("format"), "language": clean(language) if language else None,
                  "reading_status": b["status"], "difficulty": a["difficulty"] if a else None,
                  "confidence": a["confidence"] if a else None,
                  "progress_percent": progress["percent"] if progress else None,
                  "recorded_minutes": b["total_minutes"]}
        files["Books/" + book_name(sha) + ".md"] = note_text(fields, lines)
    for key, row in sorted(topic_rows.items()):
        lines = ["# " + md(row["name"]), "", "Links reflect recorded assessments, not verified mastery."]
        for heading, field in (("Assessed coverage", "coverage"), ("Required by", "required"),
                               ("Recommended by", "recommended")):
            lines += ["", "## " + heading, ""]
            for sha in sorted(row[field]):
                lines.append("- " + link(book_name(sha), titles[sha]) +
                             " (" + md(assessments[sha]["confidence"]) + " confidence; " +
                             ("present" if sha in groups else "absent") + ")")
            if not row[field]:
                lines.append("None recorded")
        if row["plans"]:
            lines += ["", "## Goal in saved plans", ""]
            lines += ["- " + link(plan_name(i), plan_index[i]["title"]) for i in sorted(row["plans"])]
        files["Topics/" + topic_name(key) + ".md"] = note_text(
            {"title": row["name"], "tags": ["plm/topic"]}, lines)
    for p in plans:
        lines = ["# " + md(p["title"]), "", "## Goals", ""]
        for t in p["goal_topics"]:
            lines.append("- " + link(topic_name(t), t) +
                         (" (confirmed)" if t in p["confirmed_goal_topics"] else " (not confirmed)"))
        lines += ["", f"- Needs replan: {p['needs_replan']}",
                  f"- Review date: {md(p['review_date'] or 'Not set')}",
                  "", "## Ordered reading steps", ""]
        for i, s in enumerate(p["steps"], 1):
            lines.append(f"{i}. " + link(book_name(s["sha256"]), titles[s["sha256"]]) +
                         f" — ready: {s['ready']}; read complete: {s['read_complete']}")
            if s["missing_required_topics"]:
                lines.append("   - Unconfirmed required topics: " +
                             ", ".join(md(t) for t in s["missing_required_topics"]))
        if p["unresolved_goals"]:
            lines += ["", "## Unresolved goals at save time", ""]
            lines += ["- " + link(topic_name(t), t) for t in p["unresolved_goals"]]
        lines += ["", "Reading completion is not confirmed knowledge."]
        files["Plans/" + plan_name(p["id"]) + ".md"] = note_text(
            {"title": clean(p["title"]), "tags": ["plm/plan"], "plan_id": p["id"]}, lines)
    lib, activity = stats["library"], stats["activity"]
    lines = ["# Reading dashboard", "",
             f"- Distinct current books: {lib['distinct_books']}",
             f"- Physical files: {lib['physical_files']}",
             f"- Books with recorded progress: {lib['books_with_progress']}",
             f"- Assessed current books: {lib['assessed_books']} ({lib['review_assessments']} need review)",
             f"- Recorded reading minutes: {activity['total_minutes']}",
             f"- Recorded sessions: {activity['session_count']}",
             f"- Minutes for historical/absent books: {activity['historical_minutes']}",
             f"- Activity dates: {md(activity['since'] or 'All past dates')} to {md(activity['until'] or 'All dates')}",
             "", "Activity totals count logged sessions only. Other counts reflect the latest saved inventory."]
    lines += lines_for_counts("Reading status (current books)", lib["status_counts"])
    lines += lines_for_counts("Difficulty (current books; includes tentative ratings)", lib["difficulty_counts"])
    lines += lines_for_counts("Category (current books)", lib["category_counts"])
    lines += lines_for_counts("Reading minutes by day", activity["minutes_by_day"])
    lines += lines_for_counts("Reading minutes by category", activity["minutes_by_category"])
    lines += ["", "## Saved plans", ""]
    for p in stats["plans"]:
        lines.append("- " + link(plan_name(p["id"]), p["title"]) +
                     f": {p['read_complete_steps']}/{p['step_count']} reading steps complete; "
                     f"{len(p['confirmed_goal_topics'])}/{p['goal_count']} goal topics confirmed")
    lines += ["", "## Books", ""]
    for sha in hashes:
        b = books[sha]
        p = b["progress"]
        progress = (f"{p['percent']:g}%" if p and p["percent"] is not None else
                    f"{p['current']} {p['unit']}" if p else "not recorded")
        lines.append("- " + link(book_name(sha), titles[sha]) +
                     f" — {b['status']}; progress: {progress}" +
                     (" (absent)" if sha not in groups else ""))
    files["Dashboard.md"] = note_text({"title": "Reading dashboard", "tags": ["plm/dashboard"]}, lines)
    return files


def reject_links(path, parents=True):
    # Path.is_junction is unavailable on Python 3.10; conservatively reject
    # Windows reparse points as well as symlinks, including parent directories.
    for p in (path, *path.parents) if parents else (path,):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"Symbolic link or junction not allowed: {p}")
        if getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError(f"Reparse point not allowed: {p}")


def protect_state_path(path, protected):
    if any(inside(path, p) or inside(p, path) for p in protected):
        raise ValueError("Output overlaps a protected workspace state path")
    return path


def export_root(value, root, workspace, protected):
    out = Path(value).expanduser().absolute()
    # Resolve standard OS parent aliases (e.g. macOS /var -> /private/var),
    # but refuse a linked export root itself and all linked managed outputs.
    reject_links(out, parents=False)
    out = out.resolve()
    reject_links(out)
    separate(root, out)
    if inside(workspace, out):
        raise ValueError("Use a dedicated export directory, not the workspace or its ancestor")
    if out.exists() and not out.is_dir():
        raise ValueError("Export location must be a directory")
    return protect_state_path(out, protected)


def checked_path(out, name, checked_parents=None):
    if name != MANIFEST and not MANAGED.fullmatch(name):
        raise ValueError("Invalid managed export filename")
    path = out / name
    parent = path.parent
    # Managed names have only fixed directory components and safe leaf names.
    # Check the canonical parent chain once per directory per publication,
    # but still lstat every individual leaf (including dangling links).
    if checked_parents is None or parent not in checked_parents:
        reject_links(parent)
        if not inside(parent.resolve(), out):
            raise ValueError("Export path escapes destination")
        if parent.exists() and not parent.is_dir():
            raise ValueError(f"Export parent is not a directory: {parent}")
        if checked_parents is not None:
            checked_parents.add(parent)
    reject_links(path, parents=False)
    return path


def read_manifest(path, workspace_key):
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError("Export manifest must be a file")
    state = read_json(path)
    if (not isinstance(state, dict) or set(state) != {"schema", "workspace_key", "files"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or state["workspace_key"] != workspace_key or not isinstance(state["files"], dict)
            or not all(MANAGED.fullmatch(k) and isinstance(v, str) and SHA.fullmatch(v)
                       for k, v in state["files"].items())):
        raise ValueError("Invalid export manifest or different workspace; preserve it and use a new directory")
    return state["files"]


def replace_bytes(path, data):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".plm-", delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def publish_notes(out, files, workspace):
    workspace_key = checksum(os.path.normcase(str(workspace)).encode("utf-8"))
    # The cache lives only for this preflight; never reuse filesystem evidence
    # across exports. As before, publication requires a single writer.
    checked_parents = set()
    manifest = checked_path(out, MANIFEST, checked_parents)
    old = read_manifest(manifest, workspace_key)
    paths = {name: checked_path(out, name, checked_parents) for name in files}
    prepared_parents = set()
    known = dict(old)
    conflicts = []
    created = updated = unchanged = 0
    # All destination paths and manifest are checked before generating files.
    for name, payload in files.items():
        path = paths[name]
        new_hash = checksum(payload)
        if path.exists():
            if not path.is_file() or name not in old:
                conflicts.append(name)
                continue
            previous_hash = checksum(path.read_bytes())
            if previous_hash != old[name]:
                conflicts.append(name)
                continue
            if previous_hash == new_hash:
                unchanged += 1
                continue
            # Recheck the destination for actual replacements, not for
            # unchanged notes. Every existing managed file was still hashed.
            checked_path(out, name)
            replace_bytes(path, payload)
            updated += 1
        else:
            if path.parent not in prepared_parents:
                checked_path(out, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                checked_path(out, name)
                prepared_parents.add(path.parent)
            with path.open("xb") as f:
                f.write(payload)
            created += 1
        known[name] = new_hash
    if known != old or not manifest.exists():
        checked_path(out, MANIFEST)
        write_json(manifest, {"schema": 1, "workspace_key": workspace_key, "files": known})
    return {"schema": 1, "created": created, "updated": updated, "unchanged": unchanged,
            "conflicts": sorted(conflicts), "stale": sorted(set(old) - set(files))}


def run(args):
    root, paths, profile, inventory, labels = load_workspace(args.workspace)
    groups = group_files(inventory)
    reading = load_reading(paths["reading"])["books"]
    assessments = validate_learning(read_json(paths["learning"])) if paths["learning"].exists() else {}
    state = load_study(paths["study"])
    known = {normalized(t) for t in state["profile"]["known_topics"]}
    plans = [plan_view(key, plan, groups, labels, assessments, reading, known)
             for key, plan in sorted(state["plans"].items())]
    stats = statistics(groups, labels, profile, assessments, reading, plans, args.since, args.until)
    if args.command == "stats":
        if args.out:
            out = safe_report(args.out, root, paths.values())
            write_json(protect_state_path(out, paths.values()), stats)
        return stats
    workspace = paths["profile"].parent
    out = export_root(args.out_dir, root, workspace, paths.values())
    return publish_notes(out, rendered_notes(groups, labels, profile, assessments, reading, plans, stats), workspace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("stats", "obsidian"):
        p = sub.add_parser(command)
        p.add_argument("--workspace", required=True)
        p.add_argument("--since")
        p.add_argument("--until")
        if command == "stats":
            p.add_argument("--out")
        else:
            p.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
