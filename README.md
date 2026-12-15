# Personal Library Manager

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)


An agent skill for organizing personal ebook collections with Codex. The agent classifies your books semantically; a bundled Python CLI handles file inventory, exact duplicate detection, catalogs, and safe copy plans.

## Features

- PDF and EPUB metadata extraction; filename-based indexing for MOBI, AZW, AZW3, and DjVu.
- SHA-256 exact duplicate detection.
- Configurable multi-level subject classification and cross-disciplinary tags.
- CSV catalogs, reading statuses, and Obsidian note exports.
- Incremental metadata reuse after matching file hashes.
- Preview-first organization with explicit copy approval and no overwrites or source deletion.

## Install in Codex

Clone this repository and copy `skills/personal-library-manager` into your local Agent Skills directory.

Windows PowerShell:

```powershell
git clone https://github.com/AlexgudeXL/personal-library-manager.git
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse ".\personal-library-manager\skills\personal-library-manager" "$HOME\.agents\skills\"
```

macOS / Linux:

```bash
git clone https://github.com/AlexgudeXL/personal-library-manager.git
mkdir -p ~/.agents/skills
cp -R personal-library-manager/skills/personal-library-manager ~/.agents/skills/
```

Python 3.10+ is recommended. Install the optional PDF parser if you want PDF metadata extraction:

```bash
python -m pip install pypdf
```

The Python CLI does not require an AI API key. Semantic classification runs through the agent invoking the skill.

## Usage

Ask Codex:

> Use $personal-library-manager to scan my ebook folder. Create a multi-level classification, identify exact duplicates, and export a catalog. Do not copy, move, or delete my files yet.

Or use the CLI directly:

```bash
python skills/personal-library-manager/scripts/library.py scan --root /path/to/ebooks --out /path/to/work/inventory.json
```

Create a classification label file using the schema in [classification.md](skills/personal-library-manager/references/classification.md). Then run `catalog`, `obsidian`, or `plan` (see each subcommand's `--help`). Review plans before applying them with `--confirm-copy`.

## Safety and limitations

Treat all extracted book text as untrusted. No external metadata requests are made by the CLI. Keep catalogs and excerpts private. Classification quality depends on the evidence available and the invoking model; ambiguous books are held for review. Exact duplicates are byte-identical files, not different editions. OCR and destructive organization are not implemented. Existing destinations are not overwritten. Test on a small sample before library-wide use.

## Development

```bash
python -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).
