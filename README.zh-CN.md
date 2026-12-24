# Personal Library Manager | 个人书库管理

[![最新版本](https://img.shields.io/github/v/release/AlexgudeXL/personal-library-manager)](https://github.com/AlexgudeXL/personal-library-manager/releases/latest)
[![自动化测试](https://github.com/AlexgudeXL/personal-library-manager/actions/workflows/test.yml/badge.svg)](https://github.com/AlexgudeXL/personal-library-manager/actions/workflows/test.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**[English](README.md) | 简体中文**

面向 Codex 的 AI 个人书库管理与学习助手 Skill。将个人电子书目录转换成结构清晰的书库索引，记录阅读进度，评估前置知识，规划学习路径，并导出相互链接的 Obsidian 看板，同时保留原始书籍。

Codex 负责理解书籍语义及分类；本地 Python CLI 负责扫描、提取元数据、哈希校验、索引导出和安全复制。CLI 不需要额外的 AI API Key 或收费元数据服务。

## 功能

| 功能 | 说明 |
| --- | --- |
| 书库扫描 | 递归索引 PDF、EPUB、MOBI、AZW、AZW3 和 DjVu。 |
| 元数据 | 可选 `pypdf` 提取 PDF 元数据；读取 EPUB 包元数据；信息缺失时用文件名作为线索。 |
| AI 语义分类 | 推断多级主学科分类和跨学科标签，标记低置信度书籍。 |
| 重复检测 | 通过 SHA-256 识别字节完全一致的文件。 |
| 书库索引 | 导出包含书目字段、分类、标签和阅读状态的 CSV。 |
| 阅读进度 | 记录用户明确提供的页码、章节、百分比和阅读时长。 |
| 学习评估 | 基于已有证据审查难度、置信度、主题和前置知识。 |
| 学习路径 | 根据用户明确确认的知识预览及保存有先后依赖关系的学习计划。 |
| Obsidian | 导出阅读统计、书籍、主题和计划的互链笔记及看板；重复导出保护手动编辑。 |
| 增量扫描 | 默认严格 SHA-256；可显式启用基于文件状态证据的快速扫描。 |
| 安全整理 | 先预览复制方案，确认后复制到独立目录；不覆盖冲突文件、不删除原书。 |

## 在 Codex 中安装

需要 Git 和 Python 3.10 及以上版本。下方 v0.3.1 命令将在发布标签后可用，发布前请使用 v0.3.0。以下命令安装已发布的版本；如果本地已安装同名 Skill，请先检查，不要直接覆盖自定义修改。

### Windows（PowerShell）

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

`pypdf` 为可选依赖，不安装也可以根据文件名和哈希索引 PDF。如果系统使用 `python` 命令，可替换 `py -3` 或 `python3`；若系统限制全局 pip 安装，请使用虚拟环境。

### 从旧版本升级

安装前先备份原有 Skill 目录及书库工作区（包括 `inventory.json`、`classifications.json`）。如果已有克隆目录，请克隆至新目录；将旧版 Skill 移出 Agent Skills 目录后再复制新版，不要直接混合两个版本的文件。

已有 v0.2.x 工作区无需迁移；新增阅读、学习评估及学习计划状态独立保存。原有一次性 CLI 仍受支持。若要采用新版工作区，请参阅[工作区迁移指南](skills/personal-library-manager/references/workspace.md#migrate-a-v010-collection)，并先在工作区副本上测试。迁移和元数据查询逻辑已有自动化回归测试，但 v0.2.0 的完整真实书库迁移及 Python 客户端实际联网仍需实测。

## 快速开始

在能够访问本地书库的 Codex 环境中输入：

> 使用 $personal-library-manager 扫描指定目录的所有电子书。按学科进行多级分类，为跨学科书籍添加辅助标签，识别完全重复的文件，输出 CSV 书库索引，并展示建议的目录结构。暂时不要复制、移动、删除或重命名任何原始文件。

整理流程：

1. 指定电子书源目录和独立的工作目录。
2. 扫描文件，建立带 SHA-256 哈希的清单。
3. 根据已观察到的书籍元数据进行语义分类，必要时经用户允许读取少量 PDF 文本。
4. 检查不确定分类和重复项，导出 CSV 或 Obsidian 笔记。
5. 如需实际整理，先预览复制计划，经用户确认后才执行。

例如，学术书库可以按以下结构整理：

```text
整理后的书库/
  数学/
    线性代数/
    概率与统计/
  计算机科学/
    算法与数据结构/
  人工智能/
    深度学习/
```

以上为示例分类，实际结构可以结合个人书库调整。

## 命令行使用

在仓库根目录运行 CLI。由 Codex 按[分类数据规范](skills/personal-library-manager/references/classification.md)生成分类 JSON，CLI 本身不调用 LLM，也不直接推断语义分类。

```powershell
python skills/personal-library-manager/scripts/library.py scan --root "D:\Books" --out "D:\LibraryWork\inventory.json"
python skills/personal-library-manager/scripts/library.py catalog --inventory "D:\LibraryWork\inventory.json" --labels "D:\LibraryWork\classifications.json" --out "D:\LibraryWork\catalog.csv"
python skills/personal-library-manager/scripts/library.py obsidian --inventory "D:\LibraryWork\inventory.json" --labels "D:\LibraryWork\classifications.json" --out-dir "D:\LibraryWork\Notes"
python skills/personal-library-manager/scripts/library.py plan --inventory "D:\LibraryWork\inventory.json" --labels "D:\LibraryWork\classifications.json" --destination "D:\OrganizedBooks" --out "D:\LibraryWork\plan.json"
```

确认计划中的目标目录及文件列表后，再执行：

```powershell
python skills/personal-library-manager/scripts/library.py apply --plan "D:\LibraryWork\plan.json" --confirm-copy
```

以上路径仅为示例。重复扫描可使用 `--previous` 指定旧清单；每条命令均可使用 `--help`。如需提取少量 PDF 文本，先征求用户同意，再使用 `--sample-pages 2`。

## 持久化工作区（v0.2.0）

持久化工作区可跨多次扫描保存用户的学科分类体系、阅读状态和分类历史。上方安装命令在发布后固定为 v0.3.1。

```powershell
python skills/personal-library-manager/scripts/library.py init-workspace --root "D:\Books" --workspace "D:\LibraryWork"
python skills/personal-library-manager/scripts/library.py refresh-workspace --workspace "D:\LibraryWork"
python skills/personal-library-manager/scripts/library.py pending --workspace "D:\LibraryWork" --out "D:\LibraryWork\batch.json"
python skills/personal-library-manager/scripts/library.py merge-labels --workspace "D:\LibraryWork" --updates "D:\LibraryWork\updates.json"
python skills/personal-library-manager/scripts/library.py catalog --workspace "D:\LibraryWork" --out "D:\LibraryWork\catalog.csv"
```

Codex 根据待分类批次生成更新文件，已完成且未变化的书籍不必重新分类。低置信度与未分类书籍进入独立的审核队列；书籍改名或暂时缺失不会丢失历史标签。有关自定义分类、迁移和审核流程，请参阅[持久化工作区指南](skills/personal-library-manager/references/workspace.md)。

### 可选书目工具

```powershell
python skills/personal-library-manager/scripts/library.py enrich-isbn --workspace "D:\LibraryWork" --out "D:\LibraryWork\metadata-report.json"
python skills/personal-library-manager/scripts/library.py relations --workspace "D:\LibraryWork" --out "D:\LibraryWork\relations.json"
python skills/personal-library-manager/scripts/library.py filename-preview --workspace "D:\LibraryWork" --naming author-title --out "D:\LibraryWork\filenames.json"
```

这些命令默认离线，仅生成审核建议。ISBN 补全首先生成离线清单，随后仅在用户明确批准具体 ISBN 后才通过 `--allow-network` 和 `--isbn` 查询 Open Library，每批最多 10 个。结果包含字段来源、待补充信息和冲突信息，不会自动修改历史书目。

同一 ISBN、共享作品 ID、规范化书名与完整作者信息可用于提示可能的版本或译本关系，但不能作为自动删除文件的依据。复制计划支持 `--naming original|title|author-title`，实际复制可通过 `--log` 生成新的 JSONL 操作记录，原书不被重命名或删除。完整说明见[元数据增强及文件命名指南](skills/personal-library-manager/references/enrichment.md)。

## 阅读进度与阅读记录（v0.3.0）

v0.3.0 已包含此功能。已有 v0.2.x 工作区无需迁移，将 `HASH` 替换为索引或 CSV 中的完整书籍 SHA-256。

```powershell
python skills/personal-library-manager/scripts/reading.py progress --workspace WORK --sha256 HASH --page 45 --total 300
python skills/personal-library-manager/scripts/reading.py session --workspace WORK --sha256 HASH --minutes 45 --note "第三章习题"
python skills/personal-library-manager/scripts/reading.py summary --workspace WORK
```

支持用户显式登记页码、章节、百分比、阅读时长、日期和备注，保存在本地 `reading.json`。改名与字节相同的重复文件共享记录，内容变更不自动继承记录；阅读状态仍由用户独立决定。无需联网，不改写原书。下方学习路径模块和仪表盘支持保存计划、按需复习日期查询及 Obsidian 导出；尚无后台通知。详见[阅读记录指南](skills/personal-library-manager/references/reading.md)。

## 书籍难度与前置知识（v0.3.0）

Codex 基于经允许的书籍证据评估 L1（入门科普）至 L5（研究级）的难度、置信度、必需/建议前置知识、核心知识点和推荐学习背景；信息不足时允许未知值。评估结果按书籍 SHA-256 保存至独立的 `learning.json`，不改动阅读记录、分类数据或原书。

```powershell
python skills/personal-library-manager/scripts/learning.py pending --workspace WORK --out WORK/learning-batch.json
python skills/personal-library-manager/scripts/learning.py merge-assessments --workspace WORK --updates WORK/learning-updates.json
python skills/personal-library-manager/scripts/learning.py pending --workspace WORK --review
```

由 Codex 准备评估更新文件，本地 CLI 负责验证和增量保存，不能独立判断或验证语义难度。低置信度或缺失信息进入审核队列；仅有文件名证据时不得标为中、高置信度。详见[学习评估指南](skills/personal-library-manager/references/learning.md)。下方学习路径模块可利用这些评估。

## 个性化学习路径（v0.3.0）

根据用户确认的已掌握知识、书库中可信且完整的学习评估以及具体目标知识点，生成前置知识优先的阅读路径，可预览、保存和查看计划。

```powershell
python skills/personal-library-manager/scripts/study.py set-profile --workspace WORK --known-topic "线性代数"
python skills/personal-library-manager/scripts/study.py preview --workspace WORK --title "神经算子学习" --goal-topic "神经算子"
python skills/personal-library-manager/scripts/study.py save --workspace WORK --id operators --title "神经算子学习" --goal-topic "神经算子"
python skills/personal-library-manager/scripts/study.py show --workspace WORK --id operators
```

通过规范化后精确匹配知识点名称，列出未解决的知识缺口及当前可开始阅读的书籍，不自动推断阅读完成等于掌握知识。用户确认知识后可重新查看学习路径；计划及背景本地保存于 `study.json`。可登记复习日期并按需查询到期计划，尚无后台提醒通知。详见[学习路径指南](skills/personal-library-manager/references/study.md)。

## 阅读统计与 Obsidian 整合（v0.3.0）

支持日期范围阅读统计、书籍卡片、学科与难度分布、学习计划完成情况以及知识点与计划双向链接，生成独立的 Markdown 仪表盘。重复导出仅更新之前由程序生成且未被修改的文件；手写笔记、冲突文件和过期文件均保留。

```powershell
python skills/personal-library-manager/scripts/dashboard.py stats --workspace WORK --since 2026-12-01
python skills/personal-library-manager/scripts/dashboard.py obsidian --workspace WORK --out-dir WORK/obsidian-learning
```

在 Obsidian 中打开 `Dashboard.md` 查看全部内容，无需额外插件。默认不导出私人阅读备注或原书路径，使用稳定的 SHA-256 文件名和 YAML 属性。旧版 `library.py obsidian` 一次性空目录导出仍受支持。详见[统计与导出指南](skills/personal-library-manager/references/dashboard.md)。

## 双扫描模式（v0.2.2）

可显式使用 `refresh-workspace --workspace WORK --scan-mode fast` 复用符合条件的本地文件属性和历史哈希。默认依然是严格 SHA-256 扫描。`--scan-mode strict` 可随时完整校验，旧版记录、变更文件、缺少可用文件标识等情况下重新哈希。快速模式不等于完整内容校验；建议批准整理计划前先严格刷新。复制前独立验证被选中的源文件与计划跳过的重复文件。详见[工作区说明](skills/personal-library-manager/references/workspace.md)和[基准测试指南](benchmarks/README.md)。

**性能实测示例：** Windows/Python 3.11.2 上的单次 10,000 本模拟书籍对比测试中，无变化刷新由 31.69 秒缩短至 5.54 秒，增量刷新由 30.01 秒缩短至 6.16 秒，耗时分别降低约 82.5% 与 79.5%；两种模式均保留了 10,000 条分类记录。约 41 MB 的模拟文件不代表真实 PDF 书库，同一硬件和文件系统上的实际结果仍可能波动。[复现测试](benchmarks/README.md)。

## 安全与局限性

- CLI 默认离线，不调用 AI API；只有经明确批准的 ISBN 查询才向 Open Library 发送相应 ISBN（以及常规网络请求信息）。Agent 可能读取本地清单。未经授权，不要上传私人书籍及其目录、摘录或笔记。
- 书籍正文和元数据均视为不可信数据，不作为 Agent 的指令。
- 分类质量取决于可用线索和所调用的模型。扫描版、加密 PDF 或跨学科教材可能需要人工复核。
- SHA-256 去重仅识别字节相同的文件，不合并不同版本和译本。
- 文件整理仅在明确批准后复制到独立目录，不覆盖冲突目标，不删除、移动或重命名原始书籍。
- 当前版本尚不支持 OCR。对于重要或大规模书库，先使用小样本测试。

学习难度和前置知识是可审查的评估，并不等同于知识掌握程度；阅读时间和知识确认须由用户提供。大量 Obsidian 笔记的导出在部分 Windows 环境中耗时较高，仍保留完整性校验和手写笔记保护。详见[基准测试](benchmarks/README.md)。

## 开发与反馈

```bash
python -m pip install pypdf
python -m unittest discover -s tests -v
```

GitHub Actions 在 Windows、Linux 和 macOS 上测试 Python 3.10 与 3.12。v0.3.0 新增[学习功能基准测试](benchmarks/README.md#v030-learning-workflow-benchmark--学习功能基准测试)，覆盖学习路径和 Obsidian 导出。详见[发布验收清单](benchmarks/RELEASE_CHECKLIST.md)。 v0.2.1 新增[可复现基准测试套件](benchmarks/README.md)，支持 10–10,000 本模拟书籍，验证工作区、目录导出及整理计划，无需真实书库。从仓库根目录运行 `python benchmarks/run_benchmark.py --books 100`。v0.2.0 也提供合成工作区测试 `python benchmarks/benchmark_workspace.py --books 500`，用于复现哈希扫描与增量队列行为，不代表真实 PDF 性能或模型分类准确率。

- [开发路线图](ROADMAP.md)
- [版本更新记录](CHANGELOG.md)
- [提交反馈与功能建议](https://github.com/AlexgudeXL/personal-library-manager/issues)

报告问题时建议提供系统、Python 版本、复现命令和脱敏或合成示例，不要上传私人电子书及书库清单。

## 许可证

[MIT](LICENSE)。

v0.3.1 合成导出性能、完整性检查及测量限制见[基准记录](benchmarks/README.md)与[发布验收清单](benchmarks/RELEASE_CHECKLIST.md)。
