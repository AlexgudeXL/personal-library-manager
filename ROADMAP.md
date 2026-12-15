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

## v0.2.0 — Advanced Library Management (in development)

**Goal:** make repeated library maintenance predictable, efficient, and configurable.

First development milestone: persistent profiles, bounded pending/review queues, partial-label merges, and backward-compatible workspace exports. Implemented and passed the first cross-platform CI run. The second milestone adds explicitly approved ISBN enrichment, review-only relationship candidates, naming previews, and copy logs. Live provider validation, real-library migration, and representative performance evaluation remain release gates.

| Priority | Work item | Acceptance criteria |
| --- | --- | --- |
| P0 | Persistent library profile and taxonomy | Store a reusable hierarchy and scan preferences locally; enforce safe category paths. |
| P0 | Incremental classification state | Preserve labels and reading statuses across scans and renames; queue only new or stale classifications and surface review items separately. |
| P0 | Workspace validation and reporting | Keep inventory/labels outside the source, report scan changes and errors, reject invalid data without silently modifying it. |
| P1 | Metadata enrichment | Optional, consent-based ISBN lookup; retain provenance and handle unavailable or conflicting metadata. |
| P1 | Edition and translation candidates | Suggest relationships for manual review without automatically deleting or merging different editions. |
| P1 | File naming suggestions and operation log | Preview portable names and record copy outcomes; evaluate safe rollback without touching source files. |
| P1 | Larger-library performance | Benchmark metadata reuse and bounded classification batches on synthetic and authorized collections. |

**Release gates:** pass existing and new unit/integration tests, cross-platform CI, privacy/safety regression checks, and a real-library pilot. Verify migration from v0.1.0. Document known limitations.

## v0.3.0 — Personal Learning Assistant (planned)

- Reading lists, progress tracking, and review reminders.
- Evidence-based book difficulty and prerequisite suggestions.
- Personalized learning paths with explicit uncertainty.
- Better Obsidian reading-note workflows.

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
