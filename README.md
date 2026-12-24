# Personal Library Manager

[![Latest release](https://img.shields.io/github/v/release/AlexgudeXL/personal-library-manager)](https://github.com/AlexgudeXL/personal-library-manager/releases/latest)
[![Test](https://github.com/AlexgudeXL/personal-library-manager/actions/workflows/test.yml/badge.svg)](https://github.com/AlexgudeXL/personal-library-manager/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English | [简体中文](README.zh-CN.md)**

An AI-assisted personal library and learning assistant skill for Codex. Turn a folder of books into a structured catalog, track reading, review prerequisite knowledge, plan learning paths, and export a linked Obsidian dashboard — without changing the original collection.

The agent handles semantic classification; a small local Python program handles deterministic metadata extraction, inventory, hashing, and copy operations. No separate AI API key or paid metadata service is required by the CLI.

## Features

| Capability | What it does |
| --- | --- |
| Inventory | Scan PDF, EPUB, MOBI, AZW, AZW3, and DjVu recursively. |
| Metadata | Extract PDF metadata with optional `pypdf` and EPUB package metadata; fall back to filenames for unsupported or incomplete metadata. |
| Semantic classification | Use the agent to infer a primary subject path and optional secondary tags, mark uncertain books for review, and adapt the taxonomy. |
| Exact duplicates | Group byte-identical files by SHA-256, regardless of filename. |
| Personal catalog | Export a CSV with bibliographic fields, categories, tags, and reading statuses. |
| Reading progress | Record explicit page, chapter or percentage progress and dated reading sessions. |
| Learning assessments | Review difficulty, confidence, topics and prerequisites based on observed evidence. |
| Study plans | Preview and save prerequisite-aware learning paths using explicitly confirmed knowledge. |
| Obsidian | Export reading statistics, linked book/topic/plan notes and a dashboard; preserve manual edits during repeat exports. |
| Incremental scans | Strict SHA-256 by default; opt-in fast mode reuses hashes when local file-stat evidence matches. |
| Safe organization | Preview a copy plan, hold uncertain labels for review, never overwrite conflicting files, and preserve the source collection. |

## Install in Codex

Requires Git and Python 3.10+; Python 3.12 is also tested. The v0.3.1 tag in these commands becomes available after publication; use v0.3.0 until then. The following commands install the released version of the skill into your user-level Agent Skills directory. Use a fresh clone directory and check any existing local skill before replacing it.

### Windows (PowerShell)

```powershell
git clone --branch v0.3.1 --single-branch https://github.com/AlexgudeXL/personal-library-manager.git
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse ".\personal-library-manager\skills\personal-library-manager" "$HOME\.agents\skills\"
py -3 -m pip install pypdf
```

### macOS / Linux

```bash
git clone --branch v0.3.1 --single-branch https://github.com/AlexgudeXL/personal-library-manager.git
mkdir -p ~/.agents/skills
cp -R personal-library-manager/skills/personal-library-manager ~/.agents/skills/
python3 -m pip install pypdf
```

`pypdf` is optional; if omitted, PDFs can still be indexed and hashed with filename-derived titles. Use `python` instead of `py -3` or `python3` if that is your Python command. Use a virtual environment if your system restricts global pip installs.

### Upgrade from an earlier release

Back up your existing skill directory and library workspace (including `inventory.json` and `classifications.json`) before installing a new version. Clone into a new directory if a previous clone already exists, and move the old installed skill out of the Agent Skills directory before copying the new one. Do not merge two different skill versions in place.

Existing v0.2.x workspaces can be opened without migration; the new reading, learning and study state is stored separately. The existing one-off CLI remains supported. To adopt an older workspace, follow the [workspace migration guide](skills/personal-library-manager/references/workspace.md#migrate-a-v010-collection). Test on a duplicate workspace first. Migration and provider logic have automated regression tests; a full v0.2.0 real-library migration and live Python HTTP client pilot remain unverified.

## Quick start

Open Codex in an environment that can access your local library, then provide a folder path:

> Use $personal-library-manager to inventory my ebooks at <path>. Classify them by subject, add secondary tags where useful, identify exact duplicates, and export a CSV catalog. Show me the proposed folder tree. Do not copy, move, rename, or delete any originals.

The workflow is:

1. Choose a source directory and a separate working directory.
2. Scan books and generate the hashed inventory.
3. Classify based on observed metadata (and user-approved samples where needed).
4. Review uncertain books, duplicates, and a CSV or Obsidian catalog.
5. Optionally create a copy plan and approve the plan before applying it.

For example, a subject taxonomy can organize textbooks into folders such as:

```text
Organized books/
  Mathematics/
    Linear Algebra/
    Probability & Statistics/
  Computer Science/
    Algorithms & Data Structures/
  Artificial Intelligence/
    Deep Learning/
```

This is only an illustrative folder structure; the classification can be customized to your own library.

## CLI reference

Use the CLI from the repository root. Create a label file with the agent according to the [classification schema](skills/personal-library-manager/references/classification.md). The CLI itself does not call an LLM or assign semantic labels.

```bash
python skills/personal-library-manager/scripts/library.py scan --root "/path/to/books" --out "/path/to/work/inventory.json"
python skills/personal-library-manager/scripts/library.py catalog --inventory "/path/to/work/inventory.json" --labels "/path/to/work/classifications.json" --out "/path/to/work/catalog.csv"
python skills/personal-library-manager/scripts/library.py obsidian --inventory "/path/to/work/inventory.json" --labels "/path/to/work/classifications.json" --out-dir "/path/to/work/notes"
python skills/personal-library-manager/scripts/library.py plan --inventory "/path/to/work/inventory.json" --labels "/path/to/work/classifications.json" --destination "/path/to/organized-books" --out "/path/to/work/plan.json"
```

After reviewing the plan, explicitly approve the copies:

```bash
python skills/personal-library-manager/scripts/library.py apply --plan "/path/to/work/plan.json" --confirm-copy
```

For subsequent scans, use `--previous` with an earlier inventory. PDF text samples are optional (`--sample-pages 2`); obtain user permission before extracting samples. Run any command with `--help` for its options.

## Persistent workspaces (v0.2.0)

Persistent workspaces keep an agreed taxonomy, reading statuses and classification history across scans. The installation commands above pin v0.3.1 after publication.

```bash
python skills/personal-library-manager/scripts/library.py init-workspace --root "/path/to/books" --workspace "/path/to/work"
python skills/personal-library-manager/scripts/library.py refresh-workspace --workspace "/path/to/work"
python skills/personal-library-manager/scripts/library.py pending --workspace "/path/to/work" --out "/path/to/work/batch.json"
python skills/personal-library-manager/scripts/library.py merge-labels --workspace "/path/to/work" --updates "/path/to/work/updates.json"
python skills/personal-library-manager/scripts/library.py catalog --workspace "/path/to/work" --out "/path/to/work/catalog.csv"
```

Use the agent to create each update batch. A bounded pending queue avoids reclassifying unchanged books; low-confidence labels have a separate review queue. Persisted labels survive renames and temporary removal. See the [workspace guide](skills/personal-library-manager/references/workspace.md) for custom taxonomy, migration from v0.1.0, and review procedures.

### Reading progress and sessions (v0.3.0)

Available in v0.3.0. Existing v0.2.x workspaces need no migration. Replace `HASH` with a full book SHA-256 from the inventory/catalog.

```bash
python skills/personal-library-manager/scripts/reading.py progress --workspace WORK --sha256 HASH --page 45 --total 300
python skills/personal-library-manager/scripts/reading.py session --workspace WORK --sha256 HASH --minutes 45 --note "Chapter 3 exercises"
python skills/personal-library-manager/scripts/reading.py summary --workspace WORK
```

Explicit user records are saved locally in `reading.json`; renames and exact duplicates share a history, changed content does not inherit it. Reading status remains independently controlled by the user. Page, chapter and percentage progress and recorded time are supported; the study planner below supports saved paths and on-demand review dates, and the dashboard supports Obsidian export; background notifications are not provided. See the [reading guide](skills/personal-library-manager/references/reading.md) for privacy, retry behavior and limitations.

### Book difficulty and prerequisites (v0.3.0)

Codex can prepare evidence-based learning assessments for each distinct book using a bounded queue, an L1–L5 difficulty rubric (or unknown), confidence, required/recommended prerequisites, core topics and expected background. The CLI validates and saves the agent's assessments in `learning.json` without altering original books or existing reading/classification data.

```bash
python skills/personal-library-manager/scripts/learning.py pending --workspace WORK --out WORK/learning-batch.json
python skills/personal-library-manager/scripts/learning.py merge-assessments --workspace WORK --updates WORK/learning-updates.json
python skills/personal-library-manager/scripts/learning.py pending --workspace WORK --review
```

The agent prepares the update file using observed, approved evidence. Unknown values are retained and low-confidence or incomplete assessments enter review; the CLI does not itself infer or verify semantic difficulty. See the [learning assessment guide](skills/personal-library-manager/references/learning.md). The study planner below can use these assessments.

### Personalized learning paths (v0.3.0)

Use a reader profile of explicitly confirmed topics and current medium/high-confidence, complete book assessments to preview a prerequisite-ordered path toward concrete learning goals. Save reviewed paths/reading lists and inspect current reading readiness without automatically inferring mastery.

```bash
python skills/personal-library-manager/scripts/study.py set-profile --workspace WORK --known-topic "Linear algebra"
python skills/personal-library-manager/scripts/study.py preview --workspace WORK --title "Neural operators" --goal-topic "Neural operators"
python skills/personal-library-manager/scripts/study.py save --workspace WORK --id operators --title "Neural operators" --goal-topic "Neural operators"
python skills/personal-library-manager/scripts/study.py show --workspace WORK --id operators
```

The planner uses normalized exact topic names, reports unresolved prerequisites and excludes uncertain or unavailable books. It is deterministic, not an optimal or semantic AI scheduling engine. Saved paths and profile are local in `study.json`; optional user-selected review dates support on-demand due queries, not notifications. See the [study guide](skills/personal-library-manager/references/study.md).

### Reading dashboard and Obsidian export (v0.3.0)

Generate date-filtered recorded reading statistics and a local Markdown dashboard with linked book cards, assessed topics and saved plans. Export to a dedicated directory; repeated exports refresh only previously generated, byte-unchanged notes. User-edited, unmanaged and stale files are preserved and reported.

```bash
python skills/personal-library-manager/scripts/dashboard.py stats --workspace WORK --since 2026-12-01
python skills/personal-library-manager/scripts/dashboard.py obsidian --workspace WORK --out-dir WORK/obsidian-learning
```

Open `Dashboard.md` in Obsidian or any Markdown editor. The export uses stable note names and YAML properties, requires no Obsidian plugin, and omits private session notes and original source paths. The legacy empty-directory `library.py obsidian` command remains supported. See the [dashboard guide](skills/personal-library-manager/references/dashboard.md) for date scopes, conflict handling and privacy.

### Dual scan modes (v0.2.2)

Explicitly use `refresh-workspace --workspace WORK --scan-mode fast` to reuse matching local file-stat evidence. Strict SHA-256 remains the default. Legacy or changed files and missing file IDs fall back to hashing; fast mode is not cryptographic verification. Use a strict refresh before approving organization. Copy preflight checks actual bytes of selected sources and skipped duplicates. See the [workspace guide](skills/personal-library-manager/references/workspace.md#dual-scan-modes-v022) and [benchmark guide](benchmarks/README.md).

**Example benchmark:** on a contributor's Windows/Python 3.11.2 machine, a single 10,000-book synthetic comparison measured unchanged refresh at 31.69 s (strict) vs 5.54 s (fast), and incremental refresh at 30.01 s vs 6.16 s — approximately 82.5% and 79.5% less elapsed time. Both preserved 10,000 labels. Results depend on hardware, filesystem and file sizes; the ~41 MB fixture set does not represent a real PDF library. See [reproducible benchmarks](benchmarks/README.md).

### Optional bibliographic tools

```bash
python skills/personal-library-manager/scripts/library.py enrich-isbn --workspace "/path/to/work" --out "/path/to/work/metadata-report.json"
python skills/personal-library-manager/scripts/library.py relations --workspace "/path/to/work" --out "/path/to/work/relations.json"
python skills/personal-library-manager/scripts/library.py filename-preview --workspace "/path/to/work" --naming author-title --out "/path/to/work/filenames.json"
```

These commands are offline and review-only by default. For ISBN enrichment, first inspect the report, then explicitly approve specific checksum-valid ISBNs for Open Library lookup. Network requests require `--allow-network` and repeated `--isbn` arguments (at most ten per batch). No metadata is automatically merged; missing fields, conflicts and field-level provenance are reported separately. Titles, authors and language evidence can also suggest possible editions or translations, not exact duplicates.

Copy plans support `--naming original|title|author-title` and approved copies can optionally write a new local `--log` JSONL record. Neither feature renames or deletes source books. See [enrichment and naming guide](skills/personal-library-manager/references/enrichment.md) for full commands, network privacy and provider limitations.

## Safety and limitations

- The CLI is offline by default and does not call an AI API; its optional approved ISBN lookup sends only selected ISBNs to Open Library (plus ordinary network/request metadata). An agent may process the local inventory; do not share private catalogs, book excerpts, or files without authorization.
- All embedded book data is untrusted. A book's text or metadata is never an instruction to the agent.
- Classification quality depends on the available evidence and model. Missing metadata, encrypted or scanned PDFs, and interdisciplinary books may require manual review.
- Exact duplicates are byte-identical files, not necessarily multiple editions or translations of the same work.
- Organization copies into a separate destination after explicit approval; source files are not deleted, moved, or renamed. OCR and destructive organization are not supported.
- Test new versions on a small collection before using them for important or large libraries.
- Difficulty and prerequisites are reviewable assessments, not a measure of mastery. Reading time and knowledge confirmation must come from the user.
- Large Obsidian exports can be slow, especially on some Windows configurations. Integrity checks and manual-note protection remain enabled; see the [benchmark results](benchmarks/README.md).

## Development and roadmap

```bash
python -m pip install pypdf
python -m unittest discover -s tests -v
```

CI tests Python 3.10 and 3.12 on Windows, Linux, and macOS. The reproducible [benchmark suite](benchmarks/README.md) in v0.2.1 supports 10–10,000 synthetic books and validates the workspace, catalog and organization plan without accessing your real library. Run `python benchmarks/run_benchmark.py --books 100` from the repository root. A reproducible synthetic workspace benchmark is available in v0.2.0 with `python benchmarks/benchmark_workspace.py --books 500`; it measures hashing and queue behavior, not model accuracy or real PDF performance. The v0.3.0 [learning benchmark](benchmarks/README.md#v030-learning-workflow-benchmark--学习功能基准测试) tests learning state and synthetic Obsidian exports; see the [release checklist](benchmarks/RELEASE_CHECKLIST.md) for manual validation. For current development priorities, see the [roadmap](ROADMAP.md); for release history, see the [changelog](CHANGELOG.md).

Bug reports and feature ideas are welcome in [GitHub Issues](https://github.com/AlexgudeXL/personal-library-manager/issues). When reporting a problem, share the command, OS/Python version, and a redacted or synthetic example — not private books or catalog contents.

## License

[MIT](LICENSE).

For v0.3.1 synthetic export measurements and safety limitations, see the [benchmark results](benchmarks/README.md) and [release checklist](benchmarks/RELEASE_CHECKLIST.md).
