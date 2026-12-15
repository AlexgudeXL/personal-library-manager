# Persistent workspaces (v0.2.0)

Use an explicit, local directory outside the source library, separate from any organized destination. The examples use the skill directory as the command working directory. Use absolute paths for the source, workspace and destination.

## Initialize once

```bash
python scripts/library.py init-workspace --root "SOURCE" --workspace "WORK"
```

The CLI creates `profile.json` and, if absent, `classifications.json`. It does not scan or copy books. On the v0.3.0 development branch, the separate [reading CLI](reading.md) creates `reading.json` only when a reading record is successfully saved; include it in workspace backups. The [learning assessment CLI](learning.md) similarly creates independent `learning.json` on its first successful nonempty merge. The [study planner](study.md) writes its own protected `study.json` for explicit reader profiles and saved paths. The [dashboard export](dashboard.md) is read-only for workspace state and keeps its own manifest in a dedicated export directory. The default taxonomy is [default-taxonomy.json](default-taxonomy.json). To initialize with a custom subject taxonomy, create a JSON file such as:

```json
{
  "categories": [
    ["Mathematics", "Linear Algebra"],
    ["Mathematics", "Probability & Statistics"],
    ["Scientific Machine Learning", "Neural Operators"]
  ]
}
```

Pass `--taxonomy TAXONOMY.json`. Each category is an exact 1–3-component subject path. The category `["Unclassified"]` is always reserved for review. Category components must be safe portable directory names. Use consistent casing in shared prefixes.

A profile looks like:

```json
{
  "schema": 1,
  "source_root": "/absolute/path/to/books",
  "taxonomy": [["Mathematics", "Linear Algebra"], ["Physics"]],
  "sample_pages": 0,
  "batch_size": 25,
  "naming": "original"
}
```

The agent may suggest editing the profile's taxonomy and preferences with the user's agreement. Optional `naming` may be `original`, `title` or `author-title`; older profiles default to `original`. Never auto-enable text samples; `sample_pages` must be 0–4 and `batch_size` 1–200. If the source folder changes, treat it as a different workspace rather than pointing an existing inventory at a new root.

## Repeatable maintenance

```bash
python scripts/library.py refresh-workspace --workspace "WORK"
python scripts/library.py pending --workspace "WORK" --out "WORK/batch.json"
```

Strict refresh (the default) verifies every file's bytes with SHA-256; it reuses metadata when the hash, format and sample setting match, including after a rename. Filename-derived titles follow the currently scanned filenames. No historical label is removed if a file is absent.

### Dual scan modes (v0.2.2)

```bash
python scripts/library.py refresh-workspace --workspace "WORK" --scan-mode strict
python scripts/library.py refresh-workspace --workspace "WORK" --scan-mode fast
```

Both one-off `scan` and `refresh-workspace` accept `--scan-mode strict|fast`. Fast is explicit per invocation; it does not silently change the workspace default. For one-off scans provide `--previous` to reuse evidence. Fast hashes a file unless the previous inventory has the same root, exact relative path, format, sample setting, file size, nanosecond modification and change/creation times, device and usable file ID. A new or renamed file, missing/invalid signature, unavailable file ID or changed sampling setting falls back to hashing. `--reextract` forces fresh hashing and metadata extraction (workspace refresh).

The inventory preserves schema 1 for older consumers, adding optional per-file `file_signature`, `hash_source` (computed/cached), `scan_mode` and `scan_stats` (hashed files, reused hashes, hashed bytes). Legacy inventories lacking evidence are refreshed normally, without deleting existing labels.

Fast mode is an optimization for a trusted local, stable collection, **not** full content verification. File timestamps and identities may be stale, reused or manipulated; Windows change-time semantics differ, and some filesystems do not give usable file IDs. Files can also change after any scan. Strict mode rehashes all visible files. Use strict mode for integrity checks, suspect changes, migrated libraries and before approving a real organization plan. Copy preflight independently rehashes selected source files and skipped duplicates even when a plan was made after fast refresh; conflicts or mismatches require a fresh plan.

The scan reports new, retained and not-seen hashes, path changes, scan errors, and the two queues. A missing file during a failed scan is not a confirmed deletion.

- **Pending:** hashes with no primary category or whose former category is no longer allowed by the taxonomy.
- **Review:** hashes explicitly marked low confidence or Unclassified.
- Other active labels need no automatic reclassification. Use a user-requested review for corrections.

`pending` returns JSON (or writes it via `--out`) containing counts, full allowed taxonomy, and `selected` records up to the configured batch size. For a review batch use `pending --review`. Use `--offset N` when intentionally examining later entries in a stable queue. For normal processing, merge each batch then fetch the next batch at offset zero; the queue changes after each merge.

Write an update file using the labels contract in [classification.md](classification.md). Include the full SHA-256, observed factual metadata, allowed category and confidence. Partial patches update only provided fields:

```bash
python scripts/library.py merge-labels --workspace "WORK" --updates "WORK/updates.json"
```

The entire update batch is validated before replacing the classification JSON. Unseen hashes and new categories outside the profile are rejected. Reading status and existing metadata are preserved unless explicitly changed. An old category invalidated by a taxonomy change stays in label history until revised; workspace exports treat it as unclassified and exclude it from copy plans. Keep one updating process per workspace; concurrent writers are not supported.

## Outputs and safe organization

Use workspace-aware exports rather than editing state files manually:

```bash
python scripts/library.py catalog --workspace "WORK" --out "WORK/catalog.csv"
python scripts/library.py obsidian --workspace "WORK" --out-dir "WORK/obsidian"
python scripts/library.py plan --workspace "WORK" --destination "DEST" --out "WORK/plan.json"
```

Use an empty directory for Obsidian export. Review the plan, including entries held for review and skipped exact duplicates. Only after explicit approval:

```bash
python scripts/library.py apply --plan "WORK/plan.json" --confirm-copy
```

## Migrate a v0.1.0 collection

1. Back up the existing working directory (the inventory and labels are local data).
2. Ensure the earlier inventory is named `inventory.json` and labels are named `classifications.json`. If named differently, copy them into a fresh workspace under those names.
3. Initialize with the same source path; provide a custom taxonomy that includes previously accepted categories. Initialization refuses to replace an existing profile and preserves valid prior inventory and classification files.
4. Refresh, inspect pending/review counts, and export using `--workspace`. If categories are changed, resolve stale labels before approving a copy plan.

The existing v0.1.0 CLI remains available for one-off operations. The workspace schema is local JSON, not SQLite; no destructive operations are introduced. Optional, user-approved ISBN enrichment is documented in [enrichment.md](enrichment.md); its separate metadata cache is local and not required for offline maintenance.
