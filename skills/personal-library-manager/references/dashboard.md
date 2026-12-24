# Reading dashboard and Obsidian export (v0.3.0 development, Phase 4)

The dashboard reads existing workspace state offline. It does not rescan the
source, alter classifications, advance reading progress or infer mastery.
No external Python package, Obsidian plugin, or AI endpoint is necessary.

## Statistics

From the skill directory:

```sh
python scripts/dashboard.py stats --workspace WORK
python scripts/dashboard.py stats --workspace WORK --since 2026-12-01 --until 2026-12-31
python scripts/dashboard.py stats --workspace WORK --out WORK/reading-stats.json
```

The JSON report contains:

- Current inventory: distinct SHA-256 book count, physical file count (including
  exact duplicate copies), classification status, full category path and
  difficulty distributions, number with recorded progress, assessed and
  review-needed counts. Taxonomy-invalid categories become Unclassified.
  Difficulty counts include tentative low-confidence ratings; unknown is
  separate. These quantities are not filtered by the activity dates.
- Recorded reading activity: session count, total minutes, minutes by
  calendar date and category. Optional `--since` and `--until` are inclusive
  YYYY-MM-DD local session dates. Unknown dates are not invented. Sessions are
  counted from the reading state, once per distinct hash, including absent
  books; historical minutes have a separate count and display bucket.
  Category attribution uses the **current** classification, not a historical
  classification snapshot. No logged session means no recorded time, not
  evidence that the reader did not study.
- Saved plan summaries: exact read-complete steps (or explicit finished
  status), step count, confirmed goal topics, unresolved goals at save time,
  next ready book, review date and replan indicator. A read-complete step
  does not imply subject mastery. Goal confirmation is separate.

Report outputs are local; never export private statistics to a service without
explicit approval. Inventory counts reflect the last saved scan, including any
scan errors, not a fresh filesystem examination.

## Obsidian Markdown

First choose a **dedicated export directory**, separate from the source and
not equal to or an ancestor of the workspace. Start with a new directory
outside your live vault, review the files, then copy or open the export in
Obsidian if desired. If exporting into a vault later, explicitly choose a
dedicated subfolder and back up the vault first.

```sh
python scripts/dashboard.py obsidian --workspace WORK --out-dir WORK/obsidian-learning
python scripts/dashboard.py obsidian --workspace WORK --out-dir WORK/obsidian-learning --since 2026-12-01
```

Directory layout:

```text
obsidian-learning/
  Dashboard.md
  Books/plm-book-<full sha256>.md
  Topics/plm-topic-<topic hash>.md
  Plans/plm-plan-<plan ID hash>.md
  .plm-export.json
```

Open Dashboard.md to navigate to the cards. Book cards have YAML properties
for identity, bibliography, category, reading status, progress percentage,
recorded time and assessed difficulty. In the body they show current and
historical presence, progress and assessment rationale, required/recommended
prerequisites and relevant plans. The date filter applies to dashboard
activity totals only; book card recorded durations and progress remain
all-time. Cards include current books and historical hashes with reading
records, assessment or saved plan references. No private session note text,
raw source paths or profile background is included by default.

Topic pages link to books with that assessed coverage or required/recommended
prerequisites, and to plans using the topic as a goal. Book and plan cards
link back to those pages; books and plans link to one another. These links
reflect stored claims, not validated book-to-book dependencies. Case and
whitespace normalization matches Phase 3; no synonym merging or inference
of new relationships. Topics from tentative assessments show confidence.
Stable full-hash note names support multilingual titles and renames without
filename collisions. Avoid putting multiple copies of the same export into
one vault, which could cause ambiguous basename links.

## Safe refresh and manual notes

The hidden `.plm-export.json` manifest records exact byte checksums of files
successfully created or refreshed by this command, bound to the resolved
workspace directory. Do not edit or delete it to bypass the checks. A
different or moved workspace needs a fresh export directory.

On subsequent exports:

- Missing generated target: create exclusively.
- Existing managed file with unchanged bytes from its last generated version:
  atomically replace only if the newly generated version differs.
- Existing unmanaged file, or managed file edited by the user: **skip and report
  as a conflict**, keeping its bytes intact.
- Previously generated file no longer present in current export: report as
  stale; never delete it.
- Malformed manifest, linked/reparse-point destinations, or overlap with
  source/workspace state paths: reject before generating files. Existing
  OS parent aliases are resolved before checking the canonical boundaries;
  the selected export root itself and managed children cannot be links.
  Repeated checks of shared parent directories are cached only within the
  current publication preflight; every managed leaf is checked individually.
  Existing managed note contents are always hashed, including when file size
  and modification time match an earlier export.

The JSON result gives counts for created/updated/unchanged files and lists
conflict and stale paths. A successful CLI execution can still report
conflicts; review the list. Keep handwritten notes in separate Markdown files
and link to cards with their stable names. If a generated file was edited,
either continue preserving it, or back it up and use a fresh export folder;
there is no automatic merge or force-overwrite mode. The old
`library.py obsidian` command remains unchanged for one-off empty-directory
exports.

The manifest update and each replacement are atomic individually, not one
transaction across the entire directory. An interruption can leave a new
unmanaged file or a stale checksum; the next export conservatively skips such
files. Use one writer at a time; concurrent external editing while an export
runs is unsupported. Original books and workspace state are never modified.

Generated notes may contain sensitive titles, study goals and assessment
rationales. Keep the export outside Git, do not upload it automatically,
and inspect it before adding it to a vault synced to a third-party service.
No actual Obsidian installation or vault access is required by this CLI;
Markdown formatting and link generation are tested synthetically.
