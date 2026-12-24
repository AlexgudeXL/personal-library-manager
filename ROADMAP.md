# Roadmap | 开发路线图

[English README](README.md) · [中文说明](README.zh-CN.md) · [Changelog](CHANGELOG.md)

The project develops from a reliable ebook organizer into a personal academic library and learning assistant. Milestones are priorities, not fixed delivery dates; each release must preserve the non-destructive defaults.

## v0.1.0 — Intelligent Library Organizer (released)

- [x] Read-only book inventory and SHA-256 exact duplicate detection.
- [x] PDF/EPUB metadata, agent-assisted classification, and cross-disciplinary tags.
- [x] CSV catalog and Obsidian note export.
- [x] Incremental metadata reuse.
- [x] Reviewable copy plan, collision detection, and source integrity checks.
- [x] Local integration tests and multi-platform CI.

## v0.2.0 — Advanced Library Management

**Goal:** make repeated library maintenance predictable, efficient, and configurable.

Implemented in v0.2.0:

- [x] Persistent profile, taxonomy, incremental classification state, bounded pending/review queues.
- [x] Workspace-aware CSV, Obsidian and copy plan, plus compatible v0.1.0 migration.
- [x] Consent-based ISBN lookup with validation, local cache and field-level provenance.
- [x] Review-only edition and translation candidates.
- [x] Standardized filename proposals and optional JSONL copy logs.
- [x] Synthetic workspace benchmark and 26 local automated tests.

**Follow-up validation and maintenance:** run a representative real-library migration and repeat-refresh pilot, verify optional live Python ISBN queries, and evaluate performance on large PDF collections. Automated migration/provider tests use synthetic data and mocked responses. Continue to treat uncertain book relationships as review candidates. Automatic rollback remains outside this release.

## v0.2.1 — Reproducible Benchmark Suite (released)

- [x] Deterministic synthetic fixture generation (10–10,000 distinct books).
- [x] Mixed EPUB/placeholder and fast hashing profiles, multilingual paths, exact duplicates, malformed metadata.
- [x] End-to-end CLI invariants: scan, refresh, labels, pending/review, catalog, copy preview and optional verified copies.
- [x] Machine-readable timing reports and benchmark regression tests.
- [x] Review cross-platform CI; validate 10,000-book workloads and small-copy tests on Linux and Windows.
- [ ] Continue a real-library pilot and optional live metadata validation separately.

## v0.2.2 — Dual Scan Modes (released)

- [x] Explicit opt-in fast scanning: reuse a previous hash only when file identity and stat evidence agree.
- [x] Strict scanning stays the default, including a full rehash of every file; copy preflight always verifies actual content.
- [x] Conservative cache compatibility and fallback for renamed, changed, replaced or legacy records.
- [x] Scan counters and strict-versus-fast benchmarks; record performance without promising a fixed speedup.
- [x] Validate dual-mode 10,000-book workloads and 25-book verified copies on Linux and Windows; all six CI matrix combinations passed.
- [ ] Evaluate larger real-library file sizes and repeat performance measurements.

## v0.3.0 — Personal Learning Assistant (released)

- [x] Phase 1: persistent user-reported reading progress and sessions; basic recorded-time summaries, history retention and workspace compatibility.
- [x] Phase 2: evidence-based difficulty rubric, prerequisite suggestions, topics and background; independent validated assessments with bounded pending/review queues.
- [x] Phase 3: explicit user knowledge profile, prerequisite-aware path previews and saved reading lists, unresolved goal reporting, live readiness, optional review-date due queries (no background notifications).
- [x] Phase 4: date-filtered reading statistics, Obsidian dashboard and reciprocal book/topic/plan links, manifest-guarded safe refresh.
- [x] Phase 5: final validation and release.
  - [x] 86 local automated tests; Linux 10,000-book legacy strict/fast and learning benchmarks, 25-book verified copying, actual v0.2.2 synthetic compatibility check.
  - [x] Contributor Windows 10,000-book learning benchmark (Python 3.11.2): all reported invariants passed.
  - [x] Cross-platform CI: all six Windows/Linux/macOS Python 3.10/3.12 matrix combinations passed on both push and PR at `c067b36`.
  - [x] Contributor reported no issues with the manual pilot and approved release.

## v0.3.1 — Export performance and maintenance (in development)

- [x] Phase 1: isolated reproducible publisher baseline.
  - [x] Synthetic-only benchmark and optional Python call-count profiling; independent byte/manifest verification for initial, unchanged, and small-update exports.
  - [x] Linux baseline for 100, 2,003 and 20,003 notes; contributor Windows baseline for 2,003 profiled and 20,003 unprofiled notes. All invariants passed; all six PR CI matrix jobs passed.
- [ ] Phase 2: reduce redundant safe path checks and filesystem operations without weakening destination, link/reparse-point, overwrite, or conflict protection.
  - [x] Cache validated shared parents only within each preflight; keep individual leaf checks, full managed-content hashing and exclusive/atomic writes. Batch directory creation and recheck write destinations.
  - [x] Add call-count regression, same-size/same-mtime manual edit, unsafe parent, dangling leaf and Windows junction tests; Linux paired synthetic benchmarks passed.
  - [x] Windows repeat synthetic benchmarks passed at 2,003 and 20,003 notes; Windows CI junction and same-mtime tests passed. See benchmarks/README.md for limitations.
- [ ] Follow-up exploration: evaluate rendering, incremental export and scoped updates with equivalent integrity guarantees; deferred from v0.3.1.
- [ ] Follow-up exploration: expand performance and adversarial filesystem regression coverage; deferred from v0.3.1.
- [ ] Release gate: comparative Windows/Linux measurements recorded; verify latest cross-platform CI and obtain release approval.

Do not promise fixed speedups across machines or replace strict content verification with a timestamp-only estimate.

## v0.4.0 — Knowledge Library & Integrations (exploratory)

- Cross-book concept indexing and optional knowledge relationships.
- Optional OCR for scanned PDFs, with user consent and resource controls.
- Evaluate Calibre, Zotero, and additional Agent Skills-compatible runtimes.
- Explore library statistics and search.

## v1.0.0 — Stable Personal Library Manager (long-term)

- Stable documented schemas and upgrade/migration paths.
- Reproducible safety, accuracy, and performance validation.
- Mature installation, configuration, and contribution workflows.

## Design principles

- **Safety:** scan and preview by default; never silently delete or overwrite source books.
- **Privacy:** local processing by default; explicit approval for external metadata or text transfer.
- **Evidence:** distinguish observed facts, inference, and uncertain classifications.
- **Interoperability:** portable formats and conservative cross-platform filesystem rules.
- **Incremental:** add functionality in tested milestones instead of accumulating unverified features.
