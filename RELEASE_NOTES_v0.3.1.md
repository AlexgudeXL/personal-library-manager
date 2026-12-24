# v0.3.1 — Obsidian export performance

## Changes

- Batch validation of shared parent directories during one publication.
- Retain per-leaf link/reparse-point checks, full content hashing, manual
  conflict preservation, exclusive creation and atomic replacement.
- Add an isolated synthetic export benchmark and filesystem regression tests.

## Validation

Linux paired and Windows historical synthetic comparisons are documented in
[benchmarks/README.md](benchmarks/README.md). Windows 20,003-note publication
measured 53.596 s initial, 44.067 s unchanged and 42.741 s small update.
Times depend on hardware and filesystem. Single-writer publication remains
required. No manifest schema or CLI changes.

## 中文说明

本版减少单次导出中重复的共享父目录检查，保留逐文件内容校验、手写笔记保护
与链接防护。Windows 合成基准通过，实测及限制见基准文档。增量范围导出留待
后续评估。升级前请保留现有工作区备份。
