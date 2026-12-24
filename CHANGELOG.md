# Changelog | 版本更新记录

Notable changes are recorded here. This project follows semantic versioning; pre-1.0 interfaces may evolve, with migration guidance when persisted formats change.

## [Unreleased](https://github.com/AlexgudeXL/personal-library-manager/compare/v0.3.0...dev/v0.3.1)

### Added (Phase 1 development)
- A synthetic-only, isolated Obsidian publisher benchmark for 10–50,000 generated Markdown notes, with separate elapsed publication and verification times for initial, unchanged and two-note update scenarios.
- Optional Python call-count/cumulative-time profiling, independently verified output bytes and manifest checksums, manual conflict preservation, unmanaged note protection, and workspace sentinel verification.
- Linux baseline at three fixture sizes and smoke tests. No production runtime, export safety rule, schema, or stable installation change. Contributor Windows baseline passed at 2,003 and 20,003 synthetic notes.

### Changed (Phase 2 development)
- Validate shared managed parent directories once per publication preflight instead of resolving every note path. Continue to reject unsafe leaf links/reparse points and validate exact content hashes, with no persisted cache or change to manifest schema.
- Prepare each directory once; recheck write destinations while retaining exclusive creation, atomic replacement, conflict preservation, and the existing single-writer requirement.
- Add deterministic path-operation regression coverage, same-size/same-mtime edit protection, blocked parent/dangling leaf tests, and a Windows junction case. Linux paired benchmarks passed; local suite: 93 passed, one Windows-only junction test skipped (94 total). Windows synthetic repeat measurements passed on Python 3.11.2. See benchmarks/README.md for historical comparisons and limitations. Windows CI junction and same-mtime regression tests passed; release approval remains pending.

## [0.3.0](https://github.com/AlexgudeXL/personal-library-manager/releases/tag/v0.3.0) — 2026-12-16

### Added — Reading progress
- Local SHA-256-keyed reading state with explicit page, chapter or percentage progress and reading sessions (date, minutes, optional note and retry ID).
- JSON viewing and basic recorded-time summaries; history is retained across renames, duplicate files and temporary absence.
- Validation and atomic reading-state writes, with workspace report protection and no automatic status changes or book-file modifications.
- Reading CLI reference, bilingual README updates, and synthetic regression tests.

### Added — Learning assessments
- Independent local learning assessments: an L1–L5 rubric or unknown, confidence, required/recommended prerequisites, core topics, expected background and evidence rationale.
- Bounded pending/review queues, validated full-record batch merges, history retention by SHA-256, and protection of learning state from report overwrites.
- Explicit uncertainty and confidence limits based on submitted source types; no standalone AI inference, book-to-book dependency claims or semantic accuracy guarantee.

### Added — Study plans
- A local study profile of explicitly confirmed knowledge and goal-based, prerequisite-ordered path previews using exact topic matches.
- Select potential prerequisite providers without inventing mastery; report unresolved goals, cycles without reachable alternatives, low-confidence exclusions and recommended knowledge.
- Save/review ordered reading lists with live reading readiness, assessment-change detection, explicit replacement and optional on-demand review dates in protected `study.json`. No background reminder or external calendar integration.

### Added — Statistics and Obsidian
- Local statistics with inclusive activity date filters, current distinct-book and category/status/difficulty counts, historical logged minutes, and separate reading-step versus confirmed-goal progress.
- A standalone Markdown/Obsidian dashboard, SHA-256-named book cards, reciprocal assessed-topic links and saved-plan pages.
- Manifest-guarded repeat export: only unchanged managed notes update, edited/unmanaged/stale files are preserved; linked destinations and malformed manifests are refused. Private session notes and source paths are omitted.

### Validation and fixes
- Added a reproducible 10–10,000-book learning workflow benchmark with optional static synthetic Obsidian demo vault.
- Protect report destinations that overlap workspace/input paths, including descendants of absent reserved state filenames.
- All 86 local automated tests passed; legacy 10,000-book mixed strict/fast runs and 25-book verified copying passed.
- Linux 10,000-book learning benchmark passed all invariants (20,003 generated Markdown notes, exact source and export hashes, manual-note protection, explicit knowledge confirmation).
- Verified synthetic compatibility with the actual GitHub v0.2.2 release source by Git blob hash. New learning data survives an old-version refresh; no migration required.
- Contributor Windows 10,000-book learning benchmark (Python 3.11.2) reported all invariants passed; 20,003 notes, manual-note protection, source/export verification, legacy-state preservation, and no inferred mastery. On this single run, the initial Obsidian export took 344.55 s and an unchanged repeat took 186.40 s. Large-file-count export speed remains an area for improvement, without weakening integrity checks.
- All six OS/Python matrix combinations succeeded in both push and pull request CI at `c067b36`. Contributor reported no issues with the manual pilot and approved publication. See [release validation](benchmarks/RELEASE_CHECKLIST.md). Synthetic results do not establish real-book throughput or semantic assessment accuracy.

## [0.2.2](https://github.com/AlexgudeXL/personal-library-manager/releases/tag/v0.2.2) — 2026-12-15

### Added
- Opt-in fast scan mode for trusted local collections; strict SHA-256 remains default.
- Conservative same-path stat signatures, legacy and missing-identity fallback, explicit computed/cached provenance and scan counters.
- Benchmark scan-mode comparison and regression coverage for cache invalidation, old records and copy refusal.

### Changed
- Copy preflight verifies skipped duplicate sources as well as selected sources. No copy approval or original-file protection is removed.

### Validation
- 36 automated tests passed locally; both push and pull request CI succeeded on Windows, macOS and Linux with Python 3.10 and 3.12 (before the release documentation-only update).
- Both strict and fast passed 10,000-book workloads on Linux and Windows; both platforms also passed 25-book fast-mode verified copying.
- In a single Windows comparison, unchanged refresh decreased from 31.69 s to 5.54 s (82.5%) and incremental refresh from 30.01 s to 6.16 s (79.5%). Incremental hashing decreased from 10,200 to 300 files, preserving all 10,000 labels.
- Synthetic fixtures are small (~41 MB total). Performance is hardware and filesystem dependent; fast mode does not prove unchanged content. Real-library throughput and live ISBN enrichment remain separate validation tasks.

## [0.2.1](https://github.com/AlexgudeXL/personal-library-manager/releases/tag/v0.2.1) — 2026-12-15

### Added
- A deterministic synthetic dataset generator and end-to-end benchmark suite for 10–10,000 distinct books.
- Multilingual paths, exact duplicate copies, synthetic EPUB metadata and intentionally malformed EPUBs; a separate fast placeholder profile.
- Verified workspace, queue, catalog and copy-plan invariants, optional copy integrity checks, JSON timing reports, documentation and smoke regression tests. No new runtime dependencies or changes to the skill's CLI.

### Validation
- 29 local automated tests passed. All six CI matrix combinations succeeded across the push and PR runs; each run had one cancelled job and no failing test assertions.
- Mixed synthetic workloads up to 10,000 unique books passed on Linux and on a contributor's Windows/Python 3.11.2 machine; both also passed 25-book copy verification.
- The Windows 10,000-book scan and refresh times were 42.65 s and 39.86 s (one run, approximately 41 MB of fixtures). This is a baseline, not a promised performance result.
- Real PDF throughput, semantic classification and live ISBN enrichment require separate validation.

## [0.2.0](https://github.com/AlexgudeXL/personal-library-manager/releases/tag/v0.2.0) — 2026-12-15

### Added
- Local workspace profiles with persistent user-defined taxonomy, PDF sampling preference, and classification batch size.
- Workspace initialization, refresh, pending/review queues, and validated partial label merging.
- Workspace-aware CSV, Obsidian and copy-plan commands; v0.1.0 explicit input commands remain supported.
- Nine additional workspace regression tests, including migration and stale-category handling.
- Checksum-validated ISBN extraction and optional approved Open Library lookup, with local caching, conflict suggestions and per-field provenance.
- Review-only edition/translation candidate reports based on ISBN, shared work identifiers, and normalized title-author evidence.
- Portable filename previews and naming styles for copy plans; optional exclusive JSONL copy operation records.
- Ten metadata, relationship, network-safety and file-operation tests with mocked provider responses (26 tests total).
- A reproducible synthetic workspace benchmark for incremental scans, renames, changed content and classification queue size.

### Changed
- Reuse metadata by content hash and format across renames; update filename-derived titles to match each path.
- Preserve historical classification labels even when a file is not seen.
- Hold categories invalidated by taxonomy edits out of workspace copy plans.
- Reject conflicting taxonomy paths and attempts to overwrite workspace/input files with generated reports; use temporary files for atomic JSON updates.

### Documentation
- Documented persistent workspace workflow, migration, classification batches, optional online metadata consent, naming and operation logging.
- Expanded English README and added Simplified Chinese README.
- Added a milestone-based development roadmap and this changelog.
- Clarified installation, explicit copy approval, privacy, and current limitations.

### Validation and known limitations
- 26 automated tests passed locally; the development PR passed all six OS/Python CI combinations.
- On 500 synthetic files, renaming 10, changing 10 and adding 10 produced 20 pending hashes while preserving 500 prior labels. This is not a benchmark of model accuracy or PDF/OCR throughput.
- Live Open Library endpoint format was inspected on a public identifier; Python client tests mock provider responses. Real-library migration and a live client pilot remain to be checked.
- Relationship reports are suggestions, not proof of edition identity. The default remains non-destructive copy-only; copy logs do not implement automatic rollback.

## [0.1.0](https://github.com/AlexgudeXL/personal-library-manager/releases/tag/v0.1.0) — 2026-12-15

### Added
- Initial Codex Agent Skill with a local Python CLI.
- Recursive ebook scanning, PDF/EPUB metadata extraction, and filename fallback.
- SHA-256 exact duplicate detection and incremental metadata reuse.
- Agent-assisted multi-level subject classification, cross-disciplinary tags, and reading status.
- CSV catalog and Obsidian Markdown export.
- Preview-first copy plans with explicit confirmation, conflict detection, and hash verification.
- Seven automated integration tests and a Windows, Linux, and macOS CI matrix.
- MIT license and English installation guide.

### Known limitations
- Classification is model-assisted and requires review when evidence is weak.
- SHA-256 identifies byte-identical files, not editions or translations.
- OCR and destructive file operations are not supported.
