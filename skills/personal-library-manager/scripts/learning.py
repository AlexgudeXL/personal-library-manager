#!/usr/bin/env python3
"""Validate and persist agent-assisted book learning assessments locally."""
from __future__ import annotations

import argparse
import json
import sys

from library import CONFIDENCES, SHA, group_files, load_workspace, read_json, safe_report, write_json

LEVELS = ("L1", "L2", "L3", "L4", "L5")
EVIDENCE_SOURCES = {"filename", "metadata", "classification", "toc", "excerpt", "user"}
STRONG_SOURCES = {"toc", "excerpt", "user"}
FIELDS = {"difficulty", "confidence", "prerequisites", "topics", "background", "rationale", "evidence"}


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def normalized(value):
    return value.strip().casefold()


def validate_assessment(a):
    if not isinstance(a, dict) or set(a) != FIELDS:
        raise ValueError("Assessment must contain the documented fields")
    if a["confidence"] not in CONFIDENCES or a["difficulty"] not in (None, *LEVELS):
        raise ValueError("Invalid difficulty or confidence")
    if not nonblank(a["rationale"]):
        raise ValueError("An assessment must explain its rationale")
    if a["background"] is not None and not nonblank(a["background"]):
        raise ValueError("Background must be nonblank text or null")

    topics = a["topics"]
    if topics is not None:
        if not isinstance(topics, list) or not all(nonblank(t) for t in topics):
            raise ValueError("Topics must be a list of nonblank names or null")
        if len({normalized(t) for t in topics}) != len(topics):
            raise ValueError("Duplicate topic")

    prerequisites = a["prerequisites"]
    if prerequisites is not None:
        if not isinstance(prerequisites, list):
            raise ValueError("Prerequisites must be a list or null")
        seen = set()
        for p in prerequisites:
            if (not isinstance(p, dict) or set(p) != {"topic", "importance"}
                    or not nonblank(p["topic"]) or p["importance"] not in ("required", "recommended")):
                raise ValueError("Prerequisite needs a topic and required/recommended importance")
            key = normalized(p["topic"])
            if key in seen:
                raise ValueError("Duplicate prerequisite")
            seen.add(key)

    evidence = a["evidence"]
    if not isinstance(evidence, list):
        raise ValueError("Evidence must be a list")
    sources = set()
    for e in evidence:
        if (not isinstance(e, dict) or set(e) != {"source", "detail"}
                or e["source"] not in EVIDENCE_SOURCES or not nonblank(e["detail"])):
            raise ValueError("Evidence needs a supported source and nonblank detail")
        sources.add(e["source"])
    if not sources and any(a[k] is not None for k in ("difficulty", "prerequisites", "topics", "background")):
        raise ValueError("Non-unknown learning claims require evidence")
    if a["difficulty"] is None and a["confidence"] != "low":
        raise ValueError("Unknown difficulty must have low confidence")
    if sources <= {"filename", "classification"} and a["confidence"] != "low":
        raise ValueError("Filename/classification-only evidence must have low confidence")
    if a["confidence"] == "high" and not sources.intersection(STRONG_SOURCES):
        raise ValueError("High confidence needs contents, excerpt or explicit user evidence")


def validate_state(state):
    if (not isinstance(state, dict) or set(state) != {"schema", "books"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or not isinstance(state["books"], dict)):
        raise ValueError("Invalid or unsupported learning state; preserve it for review")
    for sha, assessment in state["books"].items():
        if not SHA.fullmatch(sha):
            raise ValueError("Invalid learning assessment hash")
        validate_assessment(assessment)
    return state["books"]


def review_reasons(assessment):
    reasons = []
    if assessment["confidence"] == "low":
        reasons.append("low_confidence")
    for field in ("difficulty", "prerequisites", "topics", "background"):
        if assessment[field] is None:
            reasons.append("unknown_" + field)
    return reasons


def book_view(sha, groups, labels, books):
    entries = groups.get(sha, [])
    metadata = entries[0]["metadata"] if entries else {}
    label = labels.get(sha, {})
    return {"sha256": sha, "present": bool(entries),
            "title": label.get("title") or metadata.get("title") or None,
            "assessment": books.get(sha)}


def pending_result(groups, labels, books, profile, args, inventory):
    if args.offset < 0:
        raise ValueError("Offset must not be negative")
    pending, review = [], []
    for sha in sorted(groups):
        assessment = books.get(sha)
        if assessment is None:
            pending.append((sha, ["missing_assessment"]))
        else:
            reasons = review_reasons(assessment)
            if reasons:
                review.append((sha, reasons))
    queue = review if args.review else pending
    selected = []
    for sha, reasons in queue[args.offset:args.offset + profile["batch_size"]]:
        entries = groups[sha]
        selected.append({**book_view(sha, groups, labels, books),
                         "reasons": reasons, "paths": [e["path"] for e in entries],
                         "metadata": entries[0]["metadata"], "existing_label": labels.get(sha, {})})
    return {"schema": 1, "pending_total": len(pending), "review_total": len(review),
            "queue": "review" if args.review else "pending", "offset": args.offset,
            "batch_size": profile["batch_size"], "scan_errors": len(inventory.get("errors", [])),
            "selected": selected}


def run(args):
    root, paths, profile, inventory, labels = load_workspace(args.workspace)
    groups = group_files(inventory)
    path = paths["learning"]
    books = validate_state(read_json(path)) if path.exists() else {}
    if args.command == "pending":
        result = pending_result(groups, labels, books, profile, args, inventory)
        if args.out:
            write_json(safe_report(args.out, root, paths.values()), result)
        return result
    if args.command == "show":
        sha = args.sha256
        if not SHA.fullmatch(sha) or not (sha in groups or sha in books or sha in labels):
            raise ValueError("Use a full SHA-256 of a known workspace book")
        return book_view(sha, groups, labels, books)
    updates = validate_state(read_json(args.updates))
    for sha in updates:
        if sha not in groups:
            raise ValueError("Assessment references a hash not present in inventory: " + sha)
    merged = {**books, **updates}
    if merged != books:
        write_json(path, {"schema": 1, "books": merged})
    return {"schema": 1, "merged_count": len(updates), "historical_total": len(merged)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("pending", "show", "merge-assessments"):
        p = sub.add_parser(command)
        p.add_argument("--workspace", required=True)
        if command == "pending":
            p.add_argument("--review", action="store_true")
            p.add_argument("--offset", type=int, default=0)
            p.add_argument("--out", help="Write JSON report outside source and protected workspace files")
        elif command == "show":
            p.add_argument("--sha256", required=True)
        else:
            p.add_argument("--updates", required=True, help="JSON assessment batch")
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
