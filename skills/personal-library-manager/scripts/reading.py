#!/usr/bin/env python3
"""Record user-supplied reading progress and sessions in a local workspace."""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import math
import re
import sys
import uuid

from library import SHA, group_files, load_workspace, now_utc, read_json, write_json

SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def validate_progress(progress):
    if not isinstance(progress, dict) or set(progress) != {"unit", "current", "total", "updated_at"}:
        raise ValueError("Invalid reading progress record")
    unit, current, total = (progress[k] for k in ("unit", "current", "total"))
    if unit in ("page", "chapter"):
        if type(current) is not int or current < 0:
            raise ValueError("Page/chapter progress must be a nonnegative integer")
        if total is not None and (type(total) is not int or total <= 0 or current > total):
            raise ValueError("Total must be positive and at least the current position")
    elif unit == "percent":
        if (type(current) not in (int, float) or
                (type(current) is float and not math.isfinite(current)) or not 0 <= current <= 100):
            raise ValueError("Percent must be a finite number from 0 to 100")
        if total is not None:
            raise ValueError("--total is only valid for page or chapter progress")
    else:
        raise ValueError("Unknown progress unit")
    if not isinstance(progress["updated_at"], str):
        raise ValueError("Invalid progress timestamp")
    timestamp = datetime.fromisoformat(progress["updated_at"])
    if timestamp.tzinfo is None:
        raise ValueError("Progress timestamp must include a timezone")


def validate_session(session):
    if not isinstance(session, dict) or set(session) != {"id", "date", "minutes", "note"}:
        raise ValueError("Invalid reading session record")
    if not isinstance(session["id"], str) or not SESSION_ID.fullmatch(session["id"]):
        raise ValueError("Session ID must contain 1–80 ASCII letters, digits, underscores or hyphens")
    day = session["date"]
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("Session date must be YYYY-MM-DD")
    if type(session["minutes"]) is not int or not 1 <= session["minutes"] <= 1440:
        raise ValueError("Session minutes must be an integer from 1 to 1440")
    if not isinstance(session["note"], str):
        raise ValueError("Session note must be text")


def load_reading(path):
    if not path.exists():
        return {"schema": 1, "books": {}}
    state = read_json(path)
    if (not isinstance(state, dict) or set(state) != {"schema", "books"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or not isinstance(state["books"], dict)):
        raise ValueError("Invalid or unsupported reading state; preserve it for review")
    for sha, book in state["books"].items():
        if (not SHA.fullmatch(sha) or not isinstance(book, dict)
                or set(book) != {"progress", "sessions"} or not isinstance(book["sessions"], list)):
            raise ValueError("Invalid reading book record")
        if book["progress"] is not None:
            validate_progress(book["progress"])
        ids = set()
        for session in book["sessions"]:
            validate_session(session)
            if session["id"] in ids:
                raise ValueError("Duplicate session ID in a reading book record")
            ids.add(session["id"])
    return state


def abstract_book(sha, books, groups, labels, include_sessions=False):
    book = books.get(sha, {"progress": None, "sessions": []})
    label = labels.get(sha, {})
    entries = groups.get(sha, [])
    metadata = entries[0]["metadata"] if entries else {}
    progress = book["progress"]
    if progress is not None:
        if progress["unit"] == "percent":
            percent = progress["current"]
        elif progress["total"] is not None:
            percent = round(progress["current"] / progress["total"] * 100, 2)
        else:
            percent = None
        progress = {**progress, "percent": percent}
    result = {"sha256": sha, "present": bool(entries),
              "title": label.get("title") or metadata.get("title") or None,
              "status": label.get("status", "unknown"), "progress": progress,
              "session_count": len(book["sessions"]),
              "total_minutes": sum(s["minutes"] for s in book["sessions"])}
    if include_sessions:
        result["sessions"] = book["sessions"]
    return result


def run(args):
    _, paths, _, inventory, labels = load_workspace(args.workspace)
    groups = group_files(inventory)
    state = load_reading(paths["reading"])
    books = state["books"]
    if args.command == "summary":
        records = [abstract_book(sha, books, groups, labels) for sha in sorted(books)]
        return {"schema": 1, "tracked_books": len(records),
                "session_count": sum(b["session_count"] for b in records),
                "total_minutes": sum(b["total_minutes"] for b in records),
                "books": records}
    sha = args.sha256
    if not SHA.fullmatch(sha) or not (sha in groups or sha in labels or sha in books):
        raise ValueError("Use the full SHA-256 of a known workspace book")
    if args.command == "show":
        return abstract_book(sha, books, groups, labels, include_sessions=True)
    book = books.setdefault(sha, {"progress": None, "sessions": []})
    if args.command == "progress":
        unit, current = next((k, getattr(args, k)) for k in ("page", "chapter", "percent")
                             if getattr(args, k) is not None)
        total = args.total
        previous = book["progress"]
        # A new unit never inherits a previous unit's total.
        if total is None and previous and previous["unit"] == unit:
            total = previous["total"]
        progress = {"unit": unit, "current": current, "total": total, "updated_at": now_utc()}
        validate_progress(progress)
        book["progress"] = progress
    elif args.command == "session":
        session = {"id": args.session_id if args.session_id is not None else uuid.uuid4().hex,
                   "date": args.date if args.date is not None else date.today().isoformat(),
                   "minutes": args.minutes, "note": args.note}
        validate_session(session)
        previous = next((s for s in book["sessions"] if s["id"] == session["id"]), None)
        if previous is not None:
            if previous != session:
                raise ValueError("Session ID already exists with different details")
            return abstract_book(sha, books, groups, labels, include_sessions=True)
        book["sessions"].append(session)
    write_json(paths["reading"], state)
    return abstract_book(sha, books, groups, labels, include_sessions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("progress", "session", "show", "summary"):
        p = sub.add_parser(command)
        p.add_argument("--workspace", required=True)
        if command != "summary":
            p.add_argument("--sha256", required=True, help="Full hash from inventory or catalog")
        if command == "progress":
            unit = p.add_mutually_exclusive_group(required=True)
            unit.add_argument("--page", type=int)
            unit.add_argument("--chapter", type=int)
            unit.add_argument("--percent", type=float)
            p.add_argument("--total", type=int, help="Explicit total pages or chapters, if known")
        elif command == "session":
            p.add_argument("--minutes", type=int, required=True)
            p.add_argument("--date", help="YYYY-MM-DD; defaults to the local calendar date")
            p.add_argument("--note", default="")
            p.add_argument("--session-id", help="Optional stable ID for safe retries")
    args = parser.parse_args()
    try:
        result = run(args)
        print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
