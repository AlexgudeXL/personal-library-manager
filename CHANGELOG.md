# Changelog | 版本更新记录

Notable changes are recorded here. This project follows semantic versioning; pre-1.0 interfaces may evolve, with migration guidance when persisted formats change.

## [Unreleased](https://github.com/AlexgudeXL/personal-library-manager/compare/v0.1.0...main)

### Documentation
- Expanded English README and added Simplified Chinese README.
- Added a milestone-based development roadmap and this changelog.
- Clarified installation, explicit copy approval, privacy, and current limitations.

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
