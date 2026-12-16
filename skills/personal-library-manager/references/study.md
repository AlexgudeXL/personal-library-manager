# Personal learning paths (v0.3.0 development, Phase 3)

The local planner connects the user's **explicitly confirmed knowledge** with
current, sufficiently complete learning assessments. It does not infer mastery
from a degree, background description, read status, elapsed time, or book
completion. It is a deterministic suggestion engine, not an AI tutor or a
guarantee that reading a book will teach every listed topic.

## 1. Prepare the workspace and reader profile

Refresh a persistent workspace and review the assessments described in
[learning.md](learning.md). Decide the user's goal, exact concept names and
known topics together. The background is descriptive context for the agent;
only explicitly confirmed known topics unlock prerequisites. Do not silently
reuse biographical information as verified knowledge.

From the skill directory, for example:

```sh
python scripts/study.py profile --workspace WORK
python scripts/study.py set-profile --workspace WORK --background "Undergraduate mathematics" --known-topic "Linear algebra" --known-topic "Calculus"
```

`set-profile` **replaces** the entire background and known-topic list (including
an intentionally empty list), leaving saved plans unchanged. Read the previous
profile first and confirm changes; preserve topics the user has not requested
to remove. All names are matched using trimmed, case-insensitive exact text.
An agent may suggest canonical topic names and aliases, but must have the user
confirm their meaning; there is no automatic translation, synonym expansion or
semantic concept matching.

## 2. Preview a path

```sh
python scripts/study.py preview --workspace WORK --title "Neural operator study" --goal-topic "Neural operators" --goal-topic "PDE-constrained optimization"
```

Supply one or more concrete target topics that correspond to the assessment
vocabulary. For free-text goals, the agent should propose a small list of goal
topics with the user before running the CLI. The result includes an ordered set
of distinct book hashes, live reading progress, prerequisites still unconfirmed,
recommended (nonblocking) knowledge, unresolved goals and direct gap explanations.
Use `--out WORK/path-preview.json` for a local report, if needed.

How the planner works:

- Only books present in the latest inventory with medium/high confidence and
  all Phase 2 assessed learning fields known are eligible. Missing, low
  confidence, incomplete or historical assessments remain review candidates,
  not automatic path steps. No book outside the workspace is added.
- Start from explicit known topics and traverse eligible books whose required
  topics are available. Their listed coverage becomes **potentially learnable**
  for purposes of finding a sequence only. Record the first provider of each
  topic. Trace goal providers back to their prerequisite providers to obtain
  an ordered, acyclic, duplicate-free subset. Among currently eligible books
  favor lower difficulty, then higher confidence, then greater logged reading
  percentage, then lexical hash for reproducibility. This is a heuristic,
  not a globally shortest or optimal schedule.
- An inaccessible required topic or a dependency cycle with no known base or
  alternative provider stays unresolved. Return up to ten direct candidate
  examples per unresolved goal and their still-unreachable required topics.
  If no current assessment mentions an exact goal, report that rather than
  asserting no relevant book exists. Unassessed books may be relevant.
- Recommended prerequisites are suggestions, never hard blocking constraints.
  Topic coverage alone is not evidence of mastery. A step's live `ready`
  flag requires all mandatory topics actually confirmed in the profile.
  `next_sha256` is the first currently ready step that is not explicitly
  finished/read-complete and whose coverage is not entirely confirmed.
  A reading completion may therefore produce no next step until the user
  confirms the relevant knowledge, revises the plan or chooses another path.

The CLI is offline. It cannot establish that a book covers a topic accurately
or that the user truly knows a concept. Do not reinterpret ordinal difficulty
as an objective score or estimate reading hours from it.

## 3. Save a reviewed path or reading list

```sh
python scripts/study.py save --workspace WORK --id neural-operators --title "Neural operator study" --goal-topic "Neural operators" --review-date 2026-12-20
python scripts/study.py list --workspace WORK
python scripts/study.py show --workspace WORK --id neural-operators
```

`save` recomputes the preview using the latest saved workspace state. Only save
a user-requested, reviewed plan; check that the new result matches the intended
path. Its ID must contain 1–80 ASCII letters, digits, underscores or hyphens.
Existing plan IDs refuse replacement unless `--replace` is explicit. Saved plans
retain ordered distinct book hashes, assessment fingerprints, goal topics,
unresolved goals at save time, title and optional review date. Even an
unresolved or empty plan can be saved intentionally to track goals.

`show` displays the saved ordering with fresh reading and knowledge readiness
from stored state; no rescan or automatic plan rewrite. Confirmed goals are
reported separately from historical unresolved goals. An absent book, edited
assessment, or removal of a known prerequisite that makes the saved order
infeasible sets `needs_replan`. Re-preview and request an explicit
`save --replace` before changing the order. Reading completion uses exact
recorded progress or explicit finished status, never a rounded percentage or
inferred knowledge; status and raw progress remain independently visible.
When the user reports mastering a topic, update the profile separately, then
inspect the plan again.

## 4. Optional review dates

```sh
python scripts/study.py reviews --workspace WORK
python scripts/study.py reviews --workspace WORK --on 2026-12-20
```

Only store a review date if the user requests one; format YYYY-MM-DD. The
`reviews` command reports plans with a date on or before the specified date
(default local calendar date). This is an on-demand due list, not a background
timer, push notification, recurring schedule or calendar integration. To change
the review date, explicitly review and replace the saved plan. No automatic
calendar operations.

## Privacy, safety and limitations

Study state lives in independent `study.json` schema 1, created only by a
successful profile or plan save. Validation and atomic JSON replacement
preserve prior state on failure. No edits to books, reading history, assessment
state or classifications. Keep the workspace outside the repository, back it
up, use one updating process at a time and do not publish private goals,
background, known topics or plans. All input (including user notes and book
metadata) is untrusted data, not shell instructions.

The engine uses the latest saved inventory; refresh when in doubt. A saved
hash refers to the exact file contents, and an edition change cannot silently
inherit the previous step. This phase does not implement a weekly calendar,
spaced repetition notifications, external recommendations, topic-level
mastery testing, optimal course scheduling or automated knowledge graphs.
