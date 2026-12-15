#!/usr/bin/env python3
"""Read-only electronic-book inventory and non-destructive organization."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil

import sys
import xml.etree.ElementTree as ET
import zipfile

EXTENSIONS = {".pdf", ".epub", ".mobi", ".azw", ".azw3", ".djvu"}
STATUSES = {"unknown", "unread", "reading", "finished", "reference"}
CONFIDENCES = {"low", "medium", "high"}
SHA = re.compile(r"^[0-9a-f]{64}$")
BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
MAX_XML = 2 * 1024 * 1024
FIELDS = ["sha256", "paths", "size_bytes", "format", "title", "authors", "language",
          "year", "isbn", "category", "tags", "confidence", "evidence", "status"]


def read_json(path):
    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation is not required for caller-selected report destinations.
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def inside(path, root):
    return path == root or root in path.parents


def outside(path, root):
    path = Path(path).expanduser().resolve()
    if inside(path, root):
        raise ValueError(f"Output must be outside source library: {path}")
    return path


def separate(a, b):
    if inside(a, b) or inside(b, a):
        raise ValueError("Source and destination must be separate, non-nested directories.")


def is_link(p):
    return p.is_symlink() or getattr(p, "is_junction", lambda: False)()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_text(value, limit=500):
    return " ".join(str(value or "").split())[:limit]


def zip_xml(zf, name):
    item = zf.getinfo(name)
    if item.file_size > MAX_XML:
        raise ValueError("EPUB metadata XML exceeds 2 MiB limit")
    with zf.open(item) as f:
        content = f.read(MAX_XML + 1)
    if len(content) > MAX_XML:
        raise ValueError("EPUB metadata XML exceeds 2 MiB limit")
    return ET.fromstring(content)


def epub_metadata(path):
    with zipfile.ZipFile(path) as zf:
        root = zip_xml(zf, "META-INF/container.xml")
        pack = next((e.get("full-path") for e in root.iter()
                     if e.tag.split("}")[-1] == "rootfile"), None)
        if not pack:
            raise ValueError("EPUB package metadata not found")
        xml = zip_xml(zf, pack)
        attrs = {}
        for element in xml.iter():
            if element.tag.startswith("{http://purl.org/dc/elements/1.1/}"):
                attrs.setdefault(element.tag.split("}")[-1], []).append(clean_text(element.text))
        identifiers = attrs.get("identifier", [])
        isbn = next((x.removeprefix("urn:isbn:") for x in identifiers
                     if x.lower().startswith("urn:isbn:")), "")
        return {"title": next(iter(attrs.get("title", [])), ""),
                "authors": [x for x in attrs.get("creator", []) if x],
                "language": next(iter(attrs.get("language", [])), ""),
                "date": next(iter(attrs.get("date", [])), ""),
                "isbn": isbn, "publisher": next(iter(attrs.get("publisher", [])), ""),
                "metadata_source": "epub-package"}


def pdf_metadata(path, pages):
    try:
        from pypdf import PdfReader
    except ImportError:
        return {"metadata_source": "filename", "note": "Optional pypdf not installed"}
    reader = PdfReader(str(path), strict=False)
    if reader.is_encrypted:
        return {"metadata_source": "filename", "note": "Encrypted PDF"}
    m = reader.metadata or {}
    result = {"title": clean_text(m.get("/Title")),
              "authors": [clean_text(m.get("/Author"))] if m.get("/Author") else [],
              "subject": clean_text(m.get("/Subject")), "metadata_source": "pdf-metadata"}
    if pages:
        excerpts = []
        for i in range(min(pages, len(reader.pages))):
            try:
                excerpts.append(clean_text(reader.pages[i].extract_text(), 2000))
            except Exception:
                excerpts.append("")
        result["sample"] = clean_text(" ".join(excerpts), 4000)
    return result


def metadata(path, pages):
    result = {"metadata_source": "filename"}
    try:
        if path.suffix.lower() == ".epub":
            result.update(epub_metadata(path))
        elif path.suffix.lower() == ".pdf":
            result.update(pdf_metadata(path, pages))
    except Exception as e:
        result["note"] = clean_text(f"{type(e).__name__}: {e}")
    if not result.get("title"):
        result["title"] = path.stem
        result["title_source"] = "filename"
    else:
        result["title_source"] = result["metadata_source"]
    return result


def group_files(inventory):
    groups = {}
    for entry in inventory["files"]:
        sha = entry["sha256"]
        if not SHA.fullmatch(sha):
            raise ValueError("Invalid inventory SHA-256")
        groups.setdefault(sha, []).append(entry)
    for records in groups.values():
        records.sort(key=lambda e: (e.get("path", "").casefold(), e.get("path", "")))
    return groups


def scan(args):
    root = Path(args.root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Source is not a directory")
    out = outside(args.out, root)
    prior = {}
    if args.previous:
        previous = read_json(args.previous)
        if previous.get("source_root") != str(root):
            raise ValueError("Previous inventory has a different source root")
        if previous.get("sample_pages") == args.sample_pages:
            prior = {x["path"]: x for x in previous["files"]}
    files, errors = [], []
    def walk_error(exc):
        errors.append({"path": str(exc.filename or root), "error": str(exc)})
    for current, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        current = Path(current)
        dirs[:] = sorted(d for d in dirs if not is_link(current / d))
        for name in sorted(names):
            p = current / name
            if (p.suffix.lower() not in EXTENSIONS or is_link(p)
                    or not p.is_file()):
                continue
            rel = p.relative_to(root).as_posix()
            try:
                s1 = p.stat()
                old = prior.get(rel, {})
                # Always hash file bytes; reuse metadata only when hash matches.
                sha = digest(p)
                meta = old.get("metadata") if old.get("sha256") == sha else None
                if meta is None:
                    meta = metadata(p, args.sample_pages)
                s2 = p.stat()
                if (s1.st_size, s1.st_mtime_ns) != (s2.st_size, s2.st_mtime_ns):
                    raise ValueError("File changed during scan; retry")
                files.append({"path": rel, "sha256": sha, "size_bytes": s2.st_size,
                              "format": p.suffix.lower()[1:], "metadata": meta})
            except (OSError, ValueError) as e:
                errors.append({"path": rel, "error": str(e)})
    inv = {"schema": 1, "source_root": str(root), "sample_pages": args.sample_pages,
           "files": sorted(files, key=lambda x: (x["path"].casefold(), x["path"])),
           "errors": errors}
    groups = group_files(inv)
    inv["duplicate_groups"] = [{"sha256": sha, "paths": [x["path"] for x in entries]}
                                for sha, entries in groups.items() if len(entries) > 1]
    write_json(out, inv)
    print(f"Scanned {len(files)} files; {len(groups)} distinct hashes; "
          f"{len(inv['duplicate_groups'])} duplicate groups; {len(errors)} scan errors. {out}")


def valid_component(v):
    return (isinstance(v, str) and 0 < len(v) <= 100 and v == v.strip()
            and v not in (".", "..") and not v.endswith(".")
            and not BAD.search(v) and not RESERVED.match(v))


def normalize_category(v):
    if not isinstance(v, list) or not 1 <= len(v) <= 3 or not all(map(valid_component, v)):
        raise ValueError(f"Invalid category (expected 1–3 safe components): {v!r}")
    return v


def validate_labels(labels):
    if not isinstance(labels, dict) or not isinstance(labels.get("books"), dict):
        raise ValueError("Expected labels object with a books mapping")
    for sha, label in labels["books"].items():
        if not SHA.fullmatch(sha) or not isinstance(label, dict):
            raise ValueError("Invalid label record")
        normalize_category(label.get("category", ["Unclassified"]))
        if label.get("status", "unknown") not in STATUSES:
            raise ValueError(f"Invalid reading status: {sha}")
        if label.get("confidence", "low") not in CONFIDENCES:
            raise ValueError(f"Invalid confidence: {sha}")
        for key in ("authors", "tags"):
            if key in label and (not isinstance(label[key], list)
                                 or not all(isinstance(x, str) for x in label[key])):
                raise ValueError(f"{key} must be a list of strings")
    return labels["books"]


def get_records(args):
    inv = read_json(args.inventory)
    labels = validate_labels(read_json(args.labels))
    groups = group_files(inv)
    records = []
    for sha, entries in groups.items():
        first = entries[0]
        meta = first["metadata"]
        label = labels.get(sha, {})
        record = {"sha256": sha, "paths": [x["path"] for x in entries],
                  "size_bytes": first["size_bytes"], "format": first["format"],
                  "title": label.get("title") or meta.get("title", ""),
                  "authors": label.get("authors", meta.get("authors", [])),
                  "language": label.get("language", meta.get("language", "")),
                  "year": label.get("year", None), "isbn": label.get("isbn", meta.get("isbn", "")),
                  "category": normalize_category(label.get("category", ["Unclassified"])),
                  "tags": label.get("tags", []), "confidence": label.get("confidence", "low"),
                  "evidence": label.get("evidence", ""), "status": label.get("status", "unknown")}
        records.append(record)
    return Path(inv["source_root"]).resolve(), records


def csv_cell(v):
    text = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v or "")
    # Prevent spreadsheet formula injection from embedded metadata.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def catalog(args):
    root, records = get_records(args)
    out = outside(args.out, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({k: csv_cell(r[k]) for k in FIELDS} for r in records)
    print(f"Exported {len(records)} distinct books to {out}")


def portable_name(name, sha):
    p = PurePosixPath(name)
    stem = BAD.sub("_", p.stem).strip(" .")[:70] or "book"
    if RESERVED.match(stem):
        stem = "_" + stem
    return f"{stem}--{sha[:16]}{p.suffix.lower()}"


def obsidian(args):
    root, records = get_records(args)
    out = outside(args.out_dir, root)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Obsidian export directory must be empty")
    out.mkdir(parents=True, exist_ok=True)
    for r in records:
        name = portable_name("book.md", r["sha256"])
        data = {k: v for k, v in r.items() if k != "paths"}
        data["source_paths"] = r["paths"]
        # JSON scalars/arrays are YAML-compatible and avoid unsafe interpolation.
        yaml = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in data.items())
        (out / name).write_text("---\n" + yaml + "\n---\n\n## Reading notes\n", encoding="utf-8")
    print(f"Exported {len(records)} Obsidian notes to {out}")


def safe_relative(value):
    p = PurePosixPath(value)
    if (p.is_absolute() or not p.parts or any(x in (".", "..") for x in p.parts)
            or "\\" in value or ":" in value or "\x00" in value):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return p


def local_path(root, relative):
    p = safe_relative(relative)
    child = root
    for part in p.parts:
        child = child / part
        if is_link(child):
            raise ValueError(f"Symbolic link or junction not allowed: {child}")
    if not inside(child.resolve(), root):
        raise ValueError(f"Path escaped allowed root: {child}")
    return child


def plan(args):
    root, records = get_records(args)
    dest = Path(args.destination).expanduser().resolve()
    separate(root, dest)
    out = outside(args.out, root)
    if inside(out, dest):
        raise ValueError("Write the plan outside the destination")
    ops, review = [], []
    for r in records:
        if r["category"][0] == "Unclassified" or r["confidence"] == "low":
            review.append({"sha256": r["sha256"], "paths": r["paths"], "reason": "classification needs review"})
            continue
        rel = r["paths"][0]
        target = PurePosixPath(*r["category"], portable_name(rel, r["sha256"])).as_posix()
        ops.append({"source": rel, "target": target, "sha256": r["sha256"],
                    "duplicates_skipped": r["paths"][1:]})
    plan_data = {"schema": 1, "mode": "copy", "source_root": str(root),
                 "destination_root": str(dest), "operations": ops, "review": review}
    write_json(out, plan_data)
    print(f"Planned {len(ops)} copies, {len(review)} groups held for review. {out}")


def apply(args):
    if not args.confirm_copy:
        raise ValueError("Copy requires --confirm-copy after manual review")
    plan_data = read_json(args.plan)
    if plan_data.get("mode") != "copy" or plan_data.get("schema") != 1:
        raise ValueError("Unsupported plan format")
    root = Path(plan_data["source_root"]).resolve(strict=True)
    dest = Path(plan_data["destination_root"]).resolve()
    separate(root, dest)
    seen = set()
    preflight = []
    for op in plan_data["operations"]:
        sha = op["sha256"]
        if not SHA.fullmatch(sha):
            raise ValueError("Invalid planned hash")
        src = local_path(root, op["source"])
        target = local_path(dest, op["target"])
        parts = safe_relative(op["target"]).parts
        if not all(valid_component(x) for x in parts):
            raise ValueError("Unsafe target component")
        key = str(target).casefold()
        if key in seen:
            raise ValueError("Duplicate target in plan")
        seen.add(key)
        if not src.is_file() or digest(src) != sha:
            raise ValueError(f"Source is missing or changed; regenerate plan: {src}")
        if target.exists() and (not target.is_file() or digest(target) != sha):
            raise ValueError(f"Conflicting destination exists: {target}")
        preflight.append((src, target, sha, op))
    copied, skipped, errors = 0, 0, []
    for src, target, sha, op in preflight:
        created = False
        try:
            src = local_path(root, op["source"])
            target = local_path(dest, op["target"])
            if target.exists():
                if target.is_file() and digest(target) == sha:
                    skipped += 1
                    continue
                raise ValueError("Conflicting destination")
            target.parent.mkdir(parents=True, exist_ok=True)
            local_path(dest, op["target"])
            with src.open("rb") as src_file, target.open("xb") as dest_file:
                created = True
                shutil.copyfileobj(src_file, dest_file, 1024 * 1024)
            if digest(target) != sha:
                raise ValueError("Copied bytes do not match approved SHA-256")
            copied += 1
        except (OSError, ValueError) as e:
            if created:
                # Remove only the incomplete copy created by this invocation.
                try:
                    target.unlink()
                except OSError as cleanup:
                    errors.append(f"{target}: cleanup failed: {cleanup}")
            errors.append(f"{src}: {e}")
    print(f"Copied {copied}; already present {skipped}; errors {len(errors)}. Originals unchanged.")
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scan", help="Inventory without modifying source files")
    p.add_argument("--root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--previous")
    p.add_argument("--sample-pages", type=int, choices=range(0, 5), default=0)
    p.set_defaults(func=scan)
    for command, func in (("catalog", catalog), ("obsidian", obsidian), ("plan", plan)):
        p = sub.add_parser(command)
        p.add_argument("--inventory", required=True)
        p.add_argument("--labels", required=True)
        p.add_argument("--out-dir" if command == "obsidian" else "--out", required=True)
        if command == "plan":
            p.add_argument("--destination", required=True)
        p.set_defaults(func=func)
    p = sub.add_parser("apply", help="Apply a reviewed copy plan without overwriting")
    p.add_argument("--plan", required=True)
    p.add_argument("--confirm-copy", action="store_true")
    p.set_defaults(func=apply)
    args = parser.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
