# Reproducible benchmarks | 可复现基准测试

These tools run locally on entirely fictional fixtures. They do **not** download,
scan or modify your personal books, contact metadata providers, or call an LLM.
Python 3.10+ is required; the new suite uses only the standard library.

这些工具只处理程序生成的虚构书籍，不需要下载真实书籍、不读取个人书库，
不访问网络，也不调用 AI 模型。使用 Python 3.10+，无需额外依赖。

## Quick start | 快速开始

Run from the repository root:

```sh
python benchmarks/run_benchmark.py --books 25 --copy
python benchmarks/run_benchmark.py --books 100
python benchmarks/run_benchmark.py --books 1000
python benchmarks/run_benchmark.py --books 10000 --report benchmark-10000.json
```

The report is JSON (schema 1). It includes OS, Python version, fixture profile,
initial distinct hashes, physical file count, bytes, counts and per-stage
wall-clock seconds. A report path must be new; its parent must exist.
The default workload is 100 distinct books. Valid sizes are 10–10,000.

All generated books and workspace data are confined to a fresh temporary directory
and removed automatically; only a requested report remains. By default the
suite previews organization without copying. With `--copy`, it explicitly
applies that generated plan to a separate temporary destination, verifies SHA-256
and checks the source tree was unchanged. This option never applies a plan to
your actual library.

默认使用临时目录，结束后自动清理；只有显式指定的 JSON 报告会保留。
`--copy` 仅对临时模拟书库执行复制及哈希验证，绝不操作真实书库。
文件数量按不同哈希计数，此外会额外生成少量字节完全相同的副本。

## Profiles | 数据类型

| Profile | Purpose | Contents |
|---|---|---|
| `mixed` (default) | metadata parsing + workflow | 20% small EPUB metadata fixtures, 20% intentionally malformed EPUBs, 60% MOBI-extension byte placeholders |
| `fast` | hashing and queue overhead | MOBI-extension byte placeholders only |

Both profiles contain deterministic English, simplified Chinese and French
names, distinct SHA-256 values, subfolders, and exact duplicates. The EPUB
fixtures contain fictional titles, languages and authors, rather than copyrighted
content. Placeholder MOBI files are **not readable ebooks**; the malformed EPUBs
are deliberate. Neither profile exercises PDF parsing, OCR, real ISBN lookup,
edition/translation detection or AI category prediction.

两种模式均使用确定性数据、三语名称、多层目录、精确重复文件。
`mixed` 使用小型 EPUB 元数据样本及损坏样本检查回退逻辑；
`fast` 只测试哈希与队列开销。占位 MOBI 并非可阅读的电子书。
不会伪造真实出版物或 ISBN，也不测试真实 ISBN 查询。

## What is checked | 验证内容

1. Generate fixtures and an independent manifest containing expected hashes.
2. Initialize workspace and check every scanned path/hash, exact duplicate groups,
   EPUB metadata and malformed-file fallback.
3. Confirm initial pending queue and bounded batch size; inject known fixture
   labels (including one deliberately uncertain book).
4. Refresh unchanged files and verify labels and queue state.
5. Rename, modify and add distinct books; check pending hashes and historical
   labels. Each mutation group is 10% of the initial unique count, capped at 100.
6. Verify the CSV catalog, eligible copy operations, items held for review,
   and absence of destination files after preview.
7. Optionally copy synthetic books and verify destination hashes, copy log,
   and every source path/hash.

A failed invariant or CLI invocation returns a nonzero exit code.
Timings include CLI process startup and disk I/O, and are not pass/fail thresholds.
Run comparable workloads on the same hardware, preferably several times without
other heavy tasks; the suite does not flush OS file caches. Small synthetic files
are not representative of real multi-megabyte PDFs. A passing workload is not an
accuracy score for semantic classification. The recorded classifications are
known fixtures injected by the benchmark.

测试失败时退出码非零；时间仅作为度量，不作为跨机器的通过阈值。
同一硬件、相同模式与规模下多次运行，才适合比较性能变化。
预置分类标签仅测试持久化与管理逻辑，不是 AI 语义分类准确率。

## Keep a synthetic library for manual experimentation | 保留模拟书库

```sh
python benchmarks/generate_dataset.py --output synthetic-library --books 100 --profile mixed
```

The output directory must not already exist. It contains `books/` and
`manifest.json` outside that source tree. Use the new `books/` as the source and
a separate work/destination directory if manually testing the skill. The
manifest is ground truth for fixtures, not evidence of real book identities.
Do not commit generated data or reports containing personal information.

## Existing v0.2.0 benchmark

`python benchmarks/benchmark_workspace.py --books 500` remains available as a
small incremental-workspace microbenchmark for comparison with v0.2.0.

## Initial development results | 初次开发测试

One local Linux/Python 3.12 run of the mixed profile passed at 25, 100, 1,000
and 10,000 distinct fixtures; the 25-book run also verified actual synthetic
copies. At 10,000 distinct books (10,100 initial files, about 41 MB), the suite
preserved 10,000 historical labels and correctly identified 200 new or changed
hashes after renaming, modifying and adding 100 files each. These results
demonstrate workflow correctness at this scale, not real PDF throughput or
model classification accuracy. Cross-platform smoke checks run with the
project's existing test matrix.


## Windows baseline | Windows 性能基线

A contributor reported a successful 10,000-book mixed run on Windows with
Python 3.11.2: 10,100 files, 41,149,196 bytes, 100 duplicate groups, 200 pending
hashes, 10,000 retained labels. The 25-book copy verification also passed.

| Stage | Windows (seconds) | Linux (seconds) |
|---|---:|---:|
| Fixture generation | 200.35 | 1.36 |
| Initial scan | 42.65 | 2.68 |
| Unchanged refresh | 39.97 | 1.81 |
| Incremental refresh | 39.86 | 1.46 |
| CSV export | 1.59 | 0.57 |
| Copy plan | 2.08 | 0.71 |

Single runs on different hardware, filesystems and Python versions: not an
OS-controlled comparison. Both used the same 41 MB synthetic workload. Do not
extrapolate these measurements to large real PDFs or interpret them as
classification accuracy.


## Compare strict and fast scanning | 双模式对比（v0.2.2）

The v0.2.2 release accepts an independent `--scan-mode strict|fast` option.
The default is strict; the `--profile fast` option remains a fixture profile,
not a scan mode.

```sh
python benchmarks/run_benchmark.py --books 10000 --scan-mode strict --report strict.json
python benchmarks/run_benchmark.py --books 10000 --scan-mode fast --report fast.json
python benchmarks/run_benchmark.py --books 25 --scan-mode fast --copy
```

The initial scan hashes every file in both modes. For supported local file
identities, unchanged fast refresh reuses all 10,100 hashes; incremental fast
refresh hashes 300 new, modified or renamed paths and reuses 9,900. The report's
`scan_counts` records computed hashes, reused hashes and hashed bytes per stage.
The suite validates each path/hash against its fixture ground truth and retains
existing copy checks. Timings include inventory JSON and subprocess time.
The small fixtures may be too small for avoiding content reads to noticeably
improve elapsed time; compare both modes on the same system without competing
workloads. No speedup threshold is asserted.

初次扫描依然完整哈希；新报告记录每个阶段真实哈希次数、复用次数与读取的
哈希字节数。文件系统缺少可靠文件标识时，快速模式也会重新哈希。
两种模式用相同的虚构数据集，不应把减少的哈希工作量直接视作相同的耗时降幅。

A local Linux/Python 3.12 development comparison after reducing redundant file
stat calls passed both 10,000-book runs. Strict vs fast elapsed seconds:
initial 2.47 vs 2.36, unchanged 2.06 vs 1.62, incremental 2.20 vs 1.49.
The incremental scan reduced freshly hashed bytes from 41,556,742 to
1,222,166. A previous trial showed weaker wall-clock improvement, so these
single-run figures are illustrative.


### Windows v0.2.2 comparison | Windows 双模式实测

Contributor-reported single runs on Windows with Python 3.11.2:

| Stage | Strict | Fast | Reduction |
|---|---:|---:|---:|
| Initial scan | 33.18 s | 23.18 s | Not attributable to cache (both hash all files) |
| Unchanged refresh | 31.69 s | 5.54 s | 82.5% (5.72×) |
| Incremental refresh | 30.01 s | 6.16 s | 79.5% (4.87×) |
| Unchanged hashes computed | 10,100 | 0 | 100% |
| Incremental hashes computed | 10,200 | 300 | 97.1% |

Both runs passed the same deterministic workload (10,000 distinct
books, 10,100 initial files, about 41 MB), retaining 10,000 labels and
reporting 200 pending hashes. A separate 25-book fast-mode copy
verification was reported as passed. These are observed single-run
measurements, not a promised speedup or evidence of semantic accuracy;
fast mode does not cryptographically validate cached files.

## v0.3.0 learning workflow benchmark | 学习功能基准测试

```sh
python benchmarks/run_learning_benchmark.py --books 25 --profile mixed
python benchmarks/run_learning_benchmark.py --books 10000 --profile fast --report learning-10000.json
python benchmarks/run_learning_benchmark.py --books 25 --profile mixed --obsidian-preview plm-demo-vault
```

This independent benchmark uses new temporary synthetic files, the actual
library/reading/learning/study/dashboard CLIs, and a deterministic assessment
graph (chains of up to 25 topics with uncertain/unavailable goals). It
validates the legacy workspace without creating any study state on reads,
bulk assessment merge, exact prerequisite order, explicit knowledge
confirmation, reading-session retry, totals/date filter, history retention,
manifest checksums, reciprocal links and repeat-export protection. It checks
that a manually edited synthetic note and unrelated note are kept and that all
remaining original fixture bytes match their independently recorded SHA-256.

To avoid timing thousands of sequential full-workspace rewrites, the benchmark
bulk seeds **fictional** reading records, then exercises actual progress and
session CLI mutations and validates the totals. Likewise, assessments are
ground-truth fixtures, not predictions or accuracy measurements. The default
fast profile uses very small placeholder files, not full-size PDF books.

`--obsidian-preview` is optional and copies a static synthetic Markdown
snapshot to a new folder (no overwrite and no manifest, since the original
workspace is temporary). It includes a deliberate synthetic handwritten note
and is suitable for opening as a separate test vault, not for refresh. Use
only a small workload for manual inspection. Do not point it into a live or
synced vault. The optional JSON `--report` must be a new path with an existing
parent. Neither option accesses personal books.

该基准测试覆盖阅读、难度评估、知识确认、学习路径、统计、Obsidian
导出及手写笔记保护。批量模拟阅读记录直接作为测试数据注入，然后通过
真实 CLI 验证及更新；不代表 AI 准确率或用户实际读书记录。模拟知识点
相互依赖链长度最多 25。可选择生成独立的静态测试 vault，直接在 Obsidian
中打开 Dashboard.md 检查链接；它不包含可供增量更新的清单。测试失败
返回非零退出码，时间没有跨机器的硬性通过阈值。

### One Linux validation run | 一次 Linux 实测（v0.3.0 development）

Python 3.12.16, fast profile, 10,000 unique synthetic books, 10,100 physical
files, 10,000 assessments, 10,001 recorded sessions and 20,003 Markdown files.

| Stage | Seconds |
| --- | ---: |
| Merge learning assessments | 0.564 |
| Reading summary | 0.462 |
| Learning path preview (24 steps, 2 unresolved goals) | 0.506 |
| Reading statistics | 0.436 |
| Initial Obsidian export | 4.035 |
| Unchanged repeat export | 3.463 |
| Export after progress update and manual-note edit | 3.893 |

All invariants passed, including exact source checksums, exported note
checksums, manual note preservation and no inferred mastery. These are a
single synthetic run, including process startup and I/O; not guaranteed real
PDF performance or general-purpose AI quality.

### One Windows validation run | 一次 Windows 实测（v0.3.0 development）

Contributor-reported, Windows-10-10.0.26300-SP0, Python 3.11.2,
fast profile, 10,000 unique synthetic books and 10,100 physical files.

| Stage | Seconds |
| --- | ---: |
| Generate synthetic files | 245.561 |
| Scan | 39.958 |
| Merge learning assessments | 2.403 |
| Reading summary | 2.033 |
| Learning path preview (24 steps, 2 expected unresolved goals) | 2.117 |
| Reading statistics | 2.078 |
| Initial Obsidian export | 344.548 |
| Verify export hashes | 214.149 |
| Unchanged repeat export | 186.400 |
| Export after progress update and manual-note edit | 208.368 |
| Verify source hashes | 153.427 |

The contributor report recorded 10,001 sessions, 150,005 minutes (including
15 historical minutes), and 20,003 generated notes. The result was `passed`;
`manual_note_preserved`, `export_verified`, `sources_verified`,
`legacy_state_preserved` and `no_inferred_mastery` were all true.

The sum of recorded stages was about 23 minutes 56 seconds (not an independent
wall-clock measurement). Large-file-count stages dominated. In this run,
Obsidian export was substantially slower than in the Linux run above.
Different hardware, filesystem, Python version and caching/security software
may affect results; this comparison does not isolate OS effects.
These small synthetic fixtures do not measure real-PDF throughput or semantic
assessment accuracy. Actual Obsidian rendering is a separate check.
Future export performance work should preserve manual-note protections and
integrity validation.

Windows 实测同样通过了全部报告的安全性和完整性检查。大量笔记的导出及
逐文件校验耗时较高，后续应在不削弱完整性或手写笔记保护的前提下优化。
以上为单次合成数据测试，不代表实际书库性能、语义评估准确率或真实
Obsidian 界面验收结果。

See the [release validation checklist](RELEASE_CHECKLIST.md) for recorded
validation and instructions to repeat the manual Obsidian and real-library pilot.


## v0.3.1 isolated export baseline | 独立导出性能基准

```powershell
python benchmarks/run_export_benchmark.py --notes 100
python benchmarks/run_export_benchmark.py --notes 2003 --profile
python benchmarks/run_export_benchmark.py --notes 20003
```

This is separate from `run_learning_benchmark.py`. It calls the **actual
`dashboard.publish_notes`** on 10–50,000 fictional Markdown payloads (1,024
bytes each at initial creation; the default is 2,003 notes). It creates a
new temporary export and workspace sentinel for each run, without scanning
any books, loading real workspace state, rendering book cards, or launching
Obsidian. No user-provided input/output path is accepted. All fixture files
are automatically cleaned up, and the JSON result is printed to stdout.

The three scenarios check initial creation, idempotent repeat, and a small
update that changes exactly two generated files, protects one manually edited
managed note, and leaves an unrelated note intact. The benchmark independently
compares every expected byte string, the manifest hashes, the exported file
set, and the workspace sentinel at each stage. Verification is measured in
`verify_seconds` separately from the timed publisher call (`seconds`).

Use `--profile` to collect Python call counts and cumulative per-function
times for path checks, stat/lstat, path resolution, reads, checksums,
replacements and manifest writes. These are **not OS-level syscall counts**;
calls such as lstat may be nested inside stat, and cumulative times overlap.
Profiling adds substantial overhead. Compare only unprofiled runs with other
unprofiled runs; prefer several repetitions under the same machine,
filesystem, Python version and workload conditions. For Windows, start
with the smaller profiled fixture before the 20,003-note unprofiled baseline.
No absolute paths, private books or user state are included in successful
reports. There is no hard timing threshold.

### Linux baseline (v0.3.0 publisher, Python 3.12.16)

| Synthetic notes | Initial (s) | Unchanged (s) | Small update (s) |
| ---: | ---: | ---: | ---: |
| 100 | 0.014 | 0.008 | 0.009 |
| 2,003 | 0.409 | 0.258 | 0.237 |
| 20,003 | 2.757 | 2.086 | 2.591 |

All stages passed. For 20,003 notes, the unprofiled independent verification
times were 1.209 s, 1.065 s and 1.362 s respectively.

One separate **profiled** 20,003-note unchanged repeat recorded 6.309 s
cumulative in `publish_notes`, including 5.685 s in `checked_path`
(about 90%; nested functions are not additive), 20,004 path resolutions,
340,065 Python `Path.stat` calls (including nested calls), 240,044
`Path.lstat` calls and 20,003 `Path.read_bytes` calls. No generated file or
manifest was rewritten in that stage. The small-update scenario updated
exactly two files, reported one manual conflict and preserved the other
20,000 managed files. This suggests reducing redundant shared-path checks
as the first optimization candidate, **not** weakening note hash
verification. The next phase should validate the candidate with filesystem
safety and compatibility tests. This single synthetic Linux measurement is
not a Windows measurement or a real-book performance promise.

独立基准将笔记发布与生成、扫描、界面渲染分开，并逐文件核对实际字节、
清单哈希及手写笔记保护。常规计时不含独立校验耗时；`--profile` 记录的是
Python 函数调用和包含嵌套调用的累计耗时，不能当作操作系统调用次数或将
各累计耗时相加。后续在同一机器、环境和数据规模下比较优化前后结果；
不要把单次合成测试当作真实书库或跨平台性能承诺。

### Windows Phase 1 baseline | Windows 优化前基准

Contributor report: Windows-10-10.0.26300-SP0, Python 3.11.2.

| Notes | Profiling | Initial publication (s) | Unchanged (s) | Small update (s) |
| ---: | --- | ---: | ---: | ---: |
| 2,003 | enabled | 22.399 | 19.425 | 19.566 |
| 20,003 | disabled | 270.861 | 308.213 | 303.643 |

Independent verification for 20,003 notes took 253.309, 29.942 and 29.133 s,
respectively. All three stages at both sizes verified output, manifest,
manual/unmanaged notes and workspace preservation. In the profiled 2,003-note
unchanged repeat, `checked_path` took 16.959 s of 19.424 s in
`publish_notes` (~87.3%); `path_stat` and `path_lstat` were called 50,097
and 40,076 times, respectively, and `path_resolve` 2,004 times.
The checksum function took about 0.021 s (nested profiler measurements).
Do not directly compare profiled and unprofiled times.

### Phase 2 paired Linux comparison | Linux 优化前后对照

Same local environment (Linux x86_64, Python 3.12.16), same benchmark and
fixture, original publisher at Phase 1 commit f89c937 vs the Phase 2
implementation. One run per version/size, not a performance guarantee.

| 20,003 notes, unprofiled | Before (s) | After (s) |
| --- | ---: | ---: |
| Initial publication | 3.051 | 0.890 |
| Unchanged | 1.917 | 0.701 |
| Small update | 1.928 | 0.705 |

| 2,003 notes, profiled unchanged repeat | Before | After |
| --- | ---: | ---: |
| Publication seconds | 0.670001 | 0.134123 |
| Path.stat calls | 34,065 | 6,044 |
| Path.lstat calls | 24,044 | 2,023 |
| Path.resolve calls | 2,004 | 4 |
| Path.read_bytes calls | 2,003 | 2,003 |

Initial 2,003-note profiled Path.mkdir calls fell from 2,004 to 5.
Both sizes passed all verification and preservation checks, including two
updated files and one preserved manual conflict. Shared directory checks
are cached only during preflight; individual leaves are still checked and
all existing managed note contents are hashed on every export. Concurrent
external modification during a publication remains unsupported. The
benchmark's independent verification is intentionally unchanged.

### Windows Phase 2 comparison | Windows 优化后实测

Contributor report, 2026-12-24, Python 3.11.2, optimized commit
`06cd58c`. The historical Phase 1 baseline and Phase 2 run are single
measurements; hardware, filesystem and load may differ. These are synthetic
publisher timings, excluding independent verification.

| 20,003 notes, unprofiled | Before (s) | After (s) | Reduction |
|---|---:|---:|---:|
| Initial publication | 270.861 | 53.596 | 80.21% |
| Unchanged | 308.213 | 44.067 | 85.70% |
| Small update | 303.643 | 42.741 | 85.92% |

Independent verification after optimization took 270.328, 25.521 and
25.888 seconds respectively. The 2,003-note profiled unchanged run used
4 Path.resolve calls versus 2,004 in Phase 1; Path.read_bytes remained
2,003. All benchmark stage, byte, manifest, manual/unmanaged-note and
workspace checks passed. Profiling adds overhead and Python calls are not
OS syscall counts. No full raw report is included in the repository.

以上为单次历史对照，不能排除机器、文件系统和负载差异。独立校验耗时单独
统计。全部合成数据完整性检查通过；每篇已有受管笔记仍读取并校验内容。
实际书库、并发写入和 Obsidian 界面表现不在本次验证范围内。
