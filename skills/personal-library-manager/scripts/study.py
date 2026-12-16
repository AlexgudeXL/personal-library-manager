#!/usr/bin/env python3
"""Preview and save local, evidence-aware learning paths."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
import hashlib
import heapq
import json
import re
import sys

from library import SHA, group_files, load_workspace, read_json, safe_report, write_json
from learning import nonblank, normalized, review_reasons, validate_state as validate_learning
from reading import abstract_book, load_reading

PLAN_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def valid_topics(values, allow_empty=True):
    if (not isinstance(values, list) or (not allow_empty and not values)
            or not all(nonblank(v) for v in values)
            or len({normalized(v) for v in values}) != len(values)):
        raise ValueError("Topics must be distinct nonblank names")


def valid_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Date must be YYYY-MM-DD")


def validate_profile(profile):
    if (not isinstance(profile, dict) or set(profile) != {"background", "known_topics"}
            or (profile["background"] is not None and not nonblank(profile["background"]))):
        raise ValueError("Invalid study profile")
    valid_topics(profile["known_topics"])


def validate_saved_plan(plan):
    if (not isinstance(plan, dict)
            or set(plan) != {"title", "goal_topics", "steps", "unresolved_goals", "review_date"}
            or not nonblank(plan["title"]) or not isinstance(plan["steps"], list)):
        raise ValueError("Invalid saved plan")
    valid_topics(plan["goal_topics"], allow_empty=False)
    valid_topics(plan["unresolved_goals"])
    if not set(plan["unresolved_goals"]) <= set(plan["goal_topics"]):
        raise ValueError("Unresolved goals must be recorded goals")
    if plan["review_date"] is not None:
        valid_date(plan["review_date"])
    seen = set()
    for step in plan["steps"]:
        if (not isinstance(step, dict) or set(step) != {"sha256", "assessment_digest"}
                or not SHA.fullmatch(step["sha256"]) or not SHA.fullmatch(step["assessment_digest"])
                or step["sha256"] in seen):
            raise ValueError("Invalid or duplicate saved plan step")
        seen.add(step["sha256"])


def load_state(path):
    if not path.exists():
        return {"schema": 1, "profile": {"background": None, "known_topics": []}, "plans": {}}
    state = read_json(path)
    if (not isinstance(state, dict) or set(state) != {"schema", "profile", "plans"}
            or type(state["schema"]) is not int or state["schema"] != 1
            or not isinstance(state["plans"], dict)):
        raise ValueError("Invalid or unsupported study state; preserve it for review")
    validate_profile(state["profile"])
    for key, plan in state["plans"].items():
        if not PLAN_ID.fullmatch(key):
            raise ValueError("Invalid saved plan ID")
        validate_saved_plan(plan)
    return state


def digest(assessment):
    return hashlib.sha256(json.dumps(assessment, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def prereqs(assessment, importance):
    return [p["topic"] for p in assessment["prerequisites"] if p["importance"] == importance]


def step_view(sha, groups, labels, assessments, reading, known, saved_digest=None):
    a = assessments.get(sha)
    book = abstract_book(sha, reading, groups, labels)
    raw = book["progress"]
    complete = book["status"] == "finished" or bool(
        raw and ((raw["unit"] == "percent" and raw["current"] == 100)
                 or (raw["unit"] != "percent" and raw["total"] is not None
                     and raw["current"] == raw["total"])))
    changed = saved_digest is not None and (a is None or digest(a) != saved_digest)
    reliable = a is not None and not review_reasons(a)
    required = ([t for t in prereqs(a, "required") if normalized(t) not in known]
                if a is not None and a["prerequisites"] is not None else None)
    recommended = ([t for t in prereqs(a, "recommended") if normalized(t) not in known]
                   if a is not None and a["prerequisites"] is not None else None)
    topics = a["topics"] if a is not None else None
    covered = topics is not None and bool(topics) and all(normalized(t) in known for t in topics)
    return {**book, "difficulty": a["difficulty"] if a else None,
            "confidence": a["confidence"] if a else None, "topics": topics,
            "missing_required_topics": required, "missing_recommended_topics": recommended,
            "assessment_changed": changed, "requires_review": not reliable,
            "ready": bool(book["present"] and reliable and not changed and required == []),
            "read_complete": complete, "topics_confirmed": covered}


def next_book(steps):
    return next((s["sha256"] for s in steps
                 if s["ready"] and not s["read_complete"] and not s["topics_confirmed"]), None)


def preview(title, goals, groups, labels, assessments, reading, known):
    valid_topics(goals, allow_empty=False)
    if not nonblank(title):
        raise ValueError("Plan title must be nonblank")
    eligible = {sha: a for sha, a in assessments.items() if sha in groups and not review_reasons(a)}
    # Forward reachability: an available book may provide a *potential* topic
    # only after all its required topics are either known or reachable.
    # The first provider is recorded at discovery; dependencies are acyclic.
    waiting = defaultdict(list)
    remaining = {}
    providers = {}
    predecessors = {}
    ordered = []
    ready_heap = []
    for sha, a in eligible.items():
        unmet = {normalized(t) for t in prereqs(a, "required")} - known
        remaining[sha] = len(unmet)
        for topic in unmet:
            waiting[topic].append(sha)

    def enqueue(sha):
        a = eligible[sha]
        p = abstract_book(sha, reading, groups, labels)["progress"]
        fraction = p["percent"] if p and p["percent"] is not None else 0
        heapq.heappush(ready_heap, (a["difficulty"], a["confidence"] != "high", -fraction, sha))

    for sha, count in remaining.items():
        if count == 0:
            enqueue(sha)
    while ready_heap:
        *_, sha = heapq.heappop(ready_heap)
        a = eligible[sha]
        predecessors[sha] = {providers[normalized(t)] for t in prereqs(a, "required")
                             if normalized(t) not in known}
        ordered.append(sha)
        for t in a["topics"]:
            key = normalized(t)
            if key in known or key in providers:
                continue
            providers[key] = sha
            for consumer in waiting.pop(key, []):
                remaining[consumer] -= 1
                if remaining[consumer] == 0:
                    enqueue(consumer)

    reachable = known | providers.keys()
    unresolved = [t for t in goals if normalized(t) not in reachable]
    selected = set()
    stack = [providers[normalized(t)] for t in goals if normalized(t) in providers]
    while stack:
        sha = stack.pop()
        if sha not in selected:
            selected.add(sha)
            stack.extend(predecessors[sha])
    steps = [step_view(sha, groups, labels, assessments, reading, known)
             for sha in ordered if sha in selected]

    # Explain directly matching candidates that could not be made reachable.
    gap_keys = {normalized(t) for t in unresolved}
    matches = defaultdict(list)
    for sha, a in assessments.items():
        if sha not in groups or a["topics"] is None:
            continue
        for t in a["topics"]:
            if normalized(t) in gap_keys:
                matches[normalized(t)].append(sha)
    gaps = []
    for t in unresolved:
        hashes = sorted(matches[normalized(t)])
        good = [sha for sha in hashes if sha in eligible]
        candidates = []
        for sha in (good or hashes)[:10]:
            a = assessments[sha]
            missing = ([p for p in prereqs(a, "required") if normalized(p) not in reachable]
                       if a["prerequisites"] is not None else None)
            candidates.append({"sha256": sha, "missing_required_topics": missing,
                               "review_reasons": review_reasons(a)})
        reason = ("unresolved_required_topics" if good else
                  "only_review_candidates" if hashes else "no_current_assessment_match")
        gaps.append({"topic": t, "reason": reason, "candidate_total": len(good or hashes),
                     "candidates": candidates})
    return {"schema": 1, "title": title, "goal_topics": goals, "steps": steps,
            "unresolved_goals": unresolved, "goal_gaps": gaps,
            "next_sha256": next_book(steps),
            "eligible_assessments": len(eligible),
            "unassessed_current_books": sum(sha not in assessments for sha in groups)}


def plan_view(key, plan, groups, labels, assessments, reading, known):
    steps = [step_view(s["sha256"], groups, labels, assessments, reading, known, s["assessment_digest"])
             for s in plan["steps"]]
    # Check whether the saved ordering is still potentially feasible. This
    # local simulation does not unlock any live step or change actual knowledge.
    potential = set(known)
    needs_replan = False
    for step in steps:
        if (not step["present"] or step["assessment_changed"] or step["requires_review"]
                or not {normalized(t) for t in step["missing_required_topics"]} <= potential):
            needs_replan = True
            continue
        potential.update(normalized(t) for t in step["topics"])
    if any(normalized(t) not in potential for t in plan["goal_topics"]
           if t not in plan["unresolved_goals"]):
        needs_replan = True
    return {"schema": 1, "id": key, "title": plan["title"], "goal_topics": plan["goal_topics"],
            "unresolved_goals": plan["unresolved_goals"], "review_date": plan["review_date"],
            "steps": steps, "next_sha256": next_book(steps),
            "needs_replan": needs_replan,
            "confirmed_goal_topics": [t for t in plan["goal_topics"] if normalized(t) in known]}


def run(args):
    root, paths, _, inventory, labels = load_workspace(args.workspace)
    state = load_state(paths["study"])
    plans = state["plans"]
    if args.command == "profile":
        return state["profile"]
    if args.command == "set-profile":
        profile = {"background": args.background, "known_topics": args.known_topic}
        validate_profile(profile)
        state["profile"] = profile
        write_json(paths["study"], state)
        return profile
    if args.command in ("list", "reviews"):
        day = None
        if args.command == "reviews":
            day = args.on if args.on is not None else date.today().isoformat()
            valid_date(day)
        rows = [{"id": key, "title": p["title"], "goal_topics": p["goal_topics"],
                 "review_date": p["review_date"], "step_count": len(p["steps"])}
                for key, p in sorted(plans.items())
                if day is None or (p["review_date"] is not None and p["review_date"] <= day)]
        return {"schema": 1, "on": day, "due": rows} if day is not None else {"schema": 1, "plans": rows}

    groups = group_files(inventory)
    assessments = validate_learning(read_json(paths["learning"])) if paths["learning"].exists() else {}
    reading = load_reading(paths["reading"])["books"]
    known = {normalized(t) for t in state["profile"]["known_topics"]}
    if args.command == "show":
        if args.id not in plans:
            raise ValueError("Unknown saved plan ID")
        return plan_view(args.id, plans[args.id], groups, labels, assessments, reading, known)
    result = preview(args.title, args.goal_topic, groups, labels, assessments, reading, known)
    if args.command == "preview":
        if args.out:
            write_json(safe_report(args.out, root, paths.values()), result)
        return result
    if not PLAN_ID.fullmatch(args.id):
        raise ValueError("Plan ID must contain 1–80 ASCII letters, digits, underscores or hyphens")
    if args.id in plans and not args.replace:
        raise ValueError("Plan ID already exists; review and use --replace explicitly")
    plan = {"title": args.title, "goal_topics": args.goal_topic,
            "steps": [{"sha256": s["sha256"], "assessment_digest": digest(assessments[s["sha256"]])}
                      for s in result["steps"]],
            "unresolved_goals": result["unresolved_goals"], "review_date": args.review_date}
    validate_saved_plan(plan)
    plans[args.id] = plan
    write_json(paths["study"], state)
    return plan_view(args.id, plan, groups, labels, assessments, reading, known)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("profile", "set-profile", "preview", "save", "show", "list", "reviews"):
        p = sub.add_parser(command)
        p.add_argument("--workspace", required=True)
        if command == "set-profile":
            p.add_argument("--background")
            p.add_argument("--known-topic", action="append", default=[])
        if command in ("preview", "save"):
            p.add_argument("--title", required=True)
            p.add_argument("--goal-topic", action="append", required=True)
        if command == "preview":
            p.add_argument("--out")
        if command in ("save", "show"):
            p.add_argument("--id", required=True)
        if command == "save":
            p.add_argument("--replace", action="store_true")
            p.add_argument("--review-date")
        if command == "reviews":
            p.add_argument("--on")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
