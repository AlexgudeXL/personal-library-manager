# v0.3.0 release validation | 发布验收

Release acceptance record for v0.3.0 and instructions for repeating checks.
The contributor confirmed no issues with the manual checks and approved release on 2026-12-16.

## Automated checks | 自动化验收

From the v0.3.0 checkout:

```powershell
python -m unittest discover -s tests -v
python benchmarks/run_benchmark.py --books 10000 --profile mixed --scan-mode strict
python benchmarks/run_benchmark.py --books 10000 --profile mixed --scan-mode fast
python benchmarks/run_benchmark.py --books 25 --scan-mode fast --copy
python benchmarks/run_learning_benchmark.py --books 10000 --profile fast --report learning-10000.json
```

- [x] Local Linux full regression: 86 tests passed.
- [x] Legacy mixed-profile 10,000-book strict and fast benchmarks both passed; 25-book fast copy passed SHA-256 verification.
- [x] GitHub Actions Windows/Linux/macOS with Python 3.10 and 3.12.
  At `c067b36`, all six jobs passed in both the [push run](https://github.com/AlexgudeXL/personal-library-manager/actions/runs/49724988902)
  and [pull request run](https://github.com/AlexgudeXL/personal-library-manager/actions/runs/49724995741).
  Earlier macOS jobs had been cancelled; the later runs validated both versions.
- [x] Learning benchmark (Linux, Python 3.12.16): 10,000 synthetic distinct
  books, 10,100 physical files, 10,000 assessments, 10,001 synthetic sessions,
  20,003 generated notes; all invariants passed.
- [x] Synthetic migration using GitHub v0.2.2 release source verified by
  Git blob hashes: old workspace opens directly, legacy files remain intact
  after v0.3.0 writes, new state survives a subsequent v0.2.2 refresh.
- [x] Contributor-reported learning benchmark (Windows, Python 3.11.2,
  fast profile): 10,000 assessed synthetic books, 10,100 physical files,
  10,001 sessions, 150,005 minutes, 24 planned steps, two expected unresolved
  goals and 20,003 generated notes. All five safety/integrity flags were true.
  See [timings and limitations](README.md).
- [x] Contributor reported no issues after the requested manual Obsidian and small
  real-library pilot. This is contributor-reported acceptance, not an
  independently observed UI test.

## Windows and actual Obsidian rendering | Windows 与实际 Obsidian 界面检查

Run in PowerShell from a parent directory; choose a new checkout name:

```powershell
git clone --branch v0.3.0 --single-branch https://github.com/AlexgudeXL/personal-library-manager.git plm-v030-test
cd plm-v030-test
python -m unittest discover -s tests -v
python benchmarks/run_learning_benchmark.py --books 10000 --profile fast --report learning-10000.json
python benchmarks/run_learning_benchmark.py --books 25 --profile mixed --obsidian-preview plm-demo-vault --report learning-demo.json
```

The report/preview paths must be new. No actual books or vault are required
to run the automated tests. Paste the JSON report and any errors back to the
maintainer. Expected `result: passed`, `manual_note_preserved: true`,
`export_verified: true`, `sources_verified: true`, and
`no_inferred_mastery: true`.

In Obsidian choose **Open folder as vault** and select the new
`plm-demo-vault` folder, not the live personal vault. Open Dashboard.md,
navigate book → topic → book and plan → book, inspect properties and verify
Chinese/French titles and numbers. The demo contains deliberately fictional
content and a preserved synthetic handwritten note. The static demo does
not carry its temporary export manifest and cannot be refreshed as a managed
export; use a separately created workspace for repeated manual export.

Record whether links, properties and text display correctly, and any issue.
Do not create a sync configuration or upload this vault automatically.

## Real-library pilot | 真实书库试用

Use 3–5 known books, not a full-library bulk migration during the pilot.

1. Back up the existing v0.2.x skill and workspace. Copy the workspace into a
   new directory outside the source book tree, leaving its saved source_root
   unchanged. Keep the original skill installation and workspace untouched.
2. Run the new checkout's `library.py refresh-workspace --workspace COPY`
   (strict default). Inspect scan errors and label preservation. The originals
   are read-only; do not run `apply` or organize/move books.
3. Select a few books using known hashes and use the agent with the new
   Skill instructions to prepare assessments based on approved observed
   evidence. Review difficulty, confidence and prerequisite lists manually.
   Avoid automatic claims of accuracy or reading time.
4. Record actual reading progress and one real reading session in the copied
   workspace, or explicitly label test records as fictional. Set explicit
   known topics and preview a study plan. Review missing or uncertain
   prerequisite claims. Save only a reviewed plan.
5. Run `dashboard.py stats --workspace COPY` and export to a new dedicated
   directory using `dashboard.py obsidian --workspace COPY --out-dir NEW`.
   Inspect generated Markdown, edit one generated book card and create a
   separate personal test note. Update an unrelated book's reading progress
   and rerun the export; inspect the conflict report and verify both notes
   retain their exact manual content. Do not include private session notes,
   personal book paths or an actual private catalog in a public bug report.
6. Confirm that original books and original workspace files are untouched.
   Report only pass/fail and issues; the maintainer does not need private
   books or names.

## Release gate | 正式发布条件

- [x] Contributor release approval received (2026-12-16).

Review all latest CI jobs, local regression and benchmark results, actual
Obsidian rendering and the real-library pilot. Confirm no blocker and check
bilingual README, roadmap, changelog, tag/installation references and release
notes. Only after approval merge the draft PR, create the v0.3.0 tag and
publish. Record any remaining limitations transparently. Do not claim a
synthetic data test proves semantic difficulty accuracy, true user mastery,
real-book throughput, or actual Obsidian UI rendering.

## v0.3.1 release candidate | 发布候选验收

- [x] Synthetic Windows export benchmark, Python 3.11.2, commit
  `06cd58c`: 20,003 notes, 53.596 / 44.067 / 42.741 seconds for initial,
  unchanged and small update. Full verification and manual/unmanaged note
  preservation passed. Historical baseline comparison is uncontrolled.
- [x] Linux paired comparison and Windows CI safety tests recorded in
  [benchmark results](README.md). Windows Python 3.10 and 3.12 push jobs
  ran 94 tests each, including junction and same-size/same-mtime protection.
- [ ] Confirm all latest push and PR CI jobs for the final commit.
- [ ] Review bilingual installation references, changelog and release notes.
- [ ] Obtain explicit contributor approval before merging, tagging or publishing.

No new real-library pilot is required by this performance-only change unless
a new issue is found. Phase 3 scoped/incremental export and further Phase 4
coverage remain future work. Preserve full hashing and single-writer safety.
