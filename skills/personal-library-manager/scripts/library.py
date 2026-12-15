#!/usr/bin/env python3
"""Read-only electronic-book inventory and non-destructive organization."""
from __future__ import annotations

import argparse
import csv
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tempfile
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from book_metadata import (EDITION_ID, ENRICH_FIELDS, MAX_LOOKUPS, PROVIDER, WORK_ID,
                           fetch_isbn, isbn13, isbn_candidates, list_of,
                           metadata_suggestions, now_utc, relation_groups, valid_cache_item)

EXTENSIONS = {".pdf", ".epub", ".mobi", ".azw", ".azw3", ".djvu"}
STATUSES = {"unknown", "unread", "reading", "finished", "reference"}
CONFIDENCES = {"low", "medium", "high"}
SHA = re.compile(r"^[0-9a-f]{64}$")
BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
MAX_XML = 2 * 1024 * 1024
FIELDS = ["sha256", "paths", "size_bytes", "format", "title", "authors", "language",
          "year", "isbn", "category", "tags", "confidence", "evidence", "status",
          "publisher", "publish_date", "work_id", "edition_id", "title_source",
          "isbn_candidates", "metadata_sources"]
NAMING_STYLES = ("original", "title", "author-title")
SCAN_MODES = ("strict", "fast")


def read_json(path):
    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as file:
            tmp = Path(file.name)
            json.dump(value, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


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
        candidates = isbn_candidates(identifiers)
        isbn = candidates[0] if len(candidates) == 1 else ""
        return {"title": next(iter(attrs.get("title", [])), ""),
                "authors": [x for x in attrs.get("creator", []) if x],
                "language": next(iter(attrs.get("language", [])), ""),
                "date": next(iter(attrs.get("date", [])), ""),
                "isbn": isbn, "isbn_candidates": candidates,
                "publisher": next(iter(attrs.get("publisher", [])), ""),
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
    candidates = isbn_candidates([clean_text(m.get(k)) for k in ("/ISBN", "/ISBN10", "/ISBN13")])
    result = {"title": clean_text(m.get("/Title")),
              "authors": [clean_text(m.get("/Author"))] if m.get("/Author") else [],
              "subject": clean_text(m.get("/Subject")), "metadata_source": "pdf-metadata",
              "isbn": candidates[0] if len(candidates) == 1 else "", "isbn_candidates": candidates}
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
    if not isinstance(inventory, dict) or not isinstance(inventory.get("files"), list):
        raise ValueError("Inventory must contain a files list")
    groups = {}
    paths = set()
    for entry in inventory["files"]:
        if not isinstance(entry, dict):
            raise ValueError("Invalid inventory record")
        sha = entry.get("sha256")
        path = entry.get("path")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("Invalid inventory SHA-256")
        if not isinstance(path, str) or not path or path in paths:
            raise ValueError("Invalid or duplicate inventory path")
        if not isinstance(entry.get("metadata"), dict):
            raise ValueError("Invalid inventory metadata")
        if type(entry.get("size_bytes")) is not int or entry["size_bytes"] < 0:
            raise ValueError("Invalid inventory size")
        if not isinstance(entry.get("format"), str) or "." + entry["format"] not in EXTENSIONS:
            raise ValueError("Invalid inventory format")
        paths.add(path)
        groups.setdefault(sha, []).append(entry)
    for records in groups.values():
        records.sort(key=lambda e: (e.get("path", "").casefold(), e.get("path", "")))
    return groups


def validate_inventory_source(inventory, root):
    if (not isinstance(inventory, dict) or inventory.get("schema") != 1
            or inventory.get("source_root") != str(root)):
        raise ValueError("Inventory has a different source or schema")
    group_files(inventory)


def file_signature(info):
    """Comparable local stat evidence, not a cryptographic proof of identity."""
    return {"size": info.st_size, "mtime_ns": info.st_mtime_ns,
            "ctime_ns": info.st_ctime_ns, "device": info.st_dev, "inode": info.st_ino}


def reusable_signature(value, current):
    # Legacy data, malformed evidence and filesystems without usable file IDs
    # must never qualify for the stat-only shortcut.
    return (isinstance(value, dict) and set(value) == set(current)
            and all(type(v) is int for v in value.values())
            and current["inode"] > 0 and current["device"] >= 0
            and value == current)


def scan(args):
    root = Path(args.root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Source is not a directory")
    out = outside(args.out, root)
    mode = getattr(args, "scan_mode", "strict")
    if mode not in SCAN_MODES:
        raise ValueError("scan mode must be strict or fast")
    cache, prior_paths = {}, {}
    if args.previous:
        previous = read_json(args.previous)
        validate_inventory_source(previous, root)
        if previous.get("sample_pages") == args.sample_pages and not getattr(args, "reextract", False):
            for entry in previous["files"]:
                cache[(entry["sha256"], entry["format"])] = entry["metadata"]
                prior_paths[entry["path"]] = entry
    files, errors = [], []
    stats = {"hashed_files": 0, "reused_hashes": 0, "hashed_bytes": 0}
    def walk_error(exc):
        errors.append({"path": str(exc.filename or root), "error": str(exc)})
    for current, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        current = Path(current)
        dirs[:] = sorted(d for d in dirs if not is_link(current / d))
        for name in sorted(names):
            p = current / name
            if p.suffix.lower() not in EXTENSIONS:
                continue
            rel = p.relative_to(root).as_posix()
            try:
                # lstat avoids following file symlinks and replaces multiple
                # repeated existence/type checks with one metadata lookup.
                s1 = p.lstat()
                if not stat.S_ISREG(s1.st_mode):
                    continue
                before = file_signature(s1)
                fmt = p.suffix.lower()[1:]
                prior = prior_paths.get(rel, {})
                reuse = (mode == "fast" and prior.get("format") == fmt
                         and prior.get("size_bytes") == before["size"]
                         and prior.get("hash_source") in ("computed", "cached")
                         and reusable_signature(prior.get("file_signature"), before))
                if reuse:
                    sha = prior["sha256"]
                    # Keep metadata associated with the same path in fast mode.
                    meta = dict(prior["metadata"])
                else:
                    sha = digest(p)
                    meta = cache.get((sha, fmt))
                    meta = metadata(p, args.sample_pages) if meta is None else dict(meta)
                if meta.get("title_source") == "filename":
                    meta["title"] = p.stem
                # A cached record is a snapshot of the single lstat observation:
                # no content read occurred between two stats. A freshly hashed
                # file must pass a second stat after the content/metadata read.
                after = before
                if not reuse:
                    s2 = p.lstat()
                    after = file_signature(s2)
                    if not stat.S_ISREG(s2.st_mode) or before != after:
                        raise ValueError("File changed during scan; retry")
                cache[(sha, fmt)] = meta
                files.append({"path": rel, "sha256": sha, "size_bytes": after["size"],
                              "format": fmt, "metadata": meta, "file_signature": after,
                              "hash_source": "cached" if reuse else "computed"})
                if reuse:
                    stats["reused_hashes"] += 1
                else:
                    stats["hashed_files"] += 1
                    stats["hashed_bytes"] += after["size"]
            except (OSError, ValueError) as e:
                errors.append({"path": rel, "error": str(e)})
    inv = {"schema": 1, "source_root": str(root), "sample_pages": args.sample_pages,
           "scan_mode": mode, "scan_stats": stats,
           "files": sorted(files, key=lambda x: (x["path"].casefold(), x["path"])),
           "errors": errors}
    groups = group_files(inv)
    inv["duplicate_groups"] = [{"sha256": sha, "paths": [x["path"] for x in entries]}
                                for sha, entries in groups.items() if len(entries) > 1]
    write_json(out, inv)
    print(f"Scanned {len(files)} files; {len(groups)} distinct hashes; "
          f"{len(inv['duplicate_groups'])} duplicate groups; {len(errors)} scan errors. {out}")
    print(f"Scan mode: {mode}; computed hashes: {stats['hashed_files']}; "
          f"reused hashes: {stats['reused_hashes']}; bytes hashed: {stats['hashed_bytes']}.")
    if stats["reused_hashes"]:
        print("Fast scan reuses stat-matched hashes; run a strict scan for full content verification.")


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
        for key in ("title", "language", "isbn", "evidence", "publisher", "publish_date", "work_id", "edition_id"):
            if key in label and label[key] is not None and not isinstance(label[key], str):
                raise ValueError(f"{key} must be a string or null")
        if "year" in label and label["year"] is not None and type(label["year"]) not in (int, str):
            raise ValueError("year must be an integer, string, or null")
        for key, pattern in (("work_id", WORK_ID), ("edition_id", EDITION_ID)):
            if label.get(key) and not pattern.fullmatch(label[key]):
                raise ValueError(f"Invalid Open Library {key}")
        if "metadata_sources" in label:
            sources = label["metadata_sources"]
            if not isinstance(sources, dict) or not all(
                field in ENRICH_FIELDS and isinstance(source, dict)
                and all(isinstance(k, str) and isinstance(v, str) for k, v in source.items())
                for field, source in sources.items()
            ):
                raise ValueError("metadata_sources must map bibliographic fields to source records")
    return labels["books"]


# A workspace is explicit local state, separate from the immutable book source.
WORKSPACE_FILES = {"profile": "profile.json", "inventory": "inventory.json",
                   "labels": "classifications.json", "cache": "metadata-cache.json",
                   "reading": "reading.json", "learning": "learning.json", "study": "study.json"}


def workspace_paths(value):
    directory = Path(value).expanduser().resolve()
    if directory.exists() and not directory.is_dir():
        raise ValueError("Workspace is not a directory")
    paths = {key: directory / name for key, name in WORKSPACE_FILES.items()}
    for path in paths.values():
        if is_link(path):
            raise ValueError(f"Workspace state must not be a symbolic link or junction: {path}")
        if path.exists() and not path.is_file():
            raise ValueError(f"Workspace state is not a file: {path}")
    return directory, paths


def validate_taxonomy(categories):
    if not isinstance(categories, list) or not categories:
        raise ValueError("Taxonomy must be a nonempty list of category paths")
    seen = set()
    prefixes = {}
    canonical = []
    for category in categories:
        normalized = normalize_category(category)
        if normalized[0].casefold() == "unclassified":
            if normalized != ["Unclassified"]:
                raise ValueError("Unclassified is a reserved review category")
            continue
        key = tuple(part.casefold() for part in normalized)
        if key in seen:
            raise ValueError(f"Duplicate or case-conflicting category: {normalized}")
        seen.add(key)
        for i in range(1, len(key) + 1):
            prefix, original = key[:i], tuple(normalized[:i])
            if prefixes.setdefault(prefix, original) != original:
                raise ValueError(f"Case-conflicting taxonomy prefix: {normalized}")
        canonical.append(normalized)
    if not canonical:
        raise ValueError("Taxonomy must contain at least one subject category")
    return canonical


def profile_root(profile, directory):
    if not isinstance(profile, dict) or profile.get("schema") != 1:
        raise ValueError("Unsupported workspace profile schema")
    root = Path(profile["source_root"]).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Source is not a directory")
    separate(root, directory)
    validate_taxonomy(profile["taxonomy"])
    if type(profile.get("sample_pages")) is not int or not 0 <= profile["sample_pages"] <= 4:
        raise ValueError("sample_pages must be an integer from 0 to 4")
    if type(profile.get("batch_size")) is not int or not 1 <= profile["batch_size"] <= 200:
        raise ValueError("batch_size must be an integer from 1 to 200")
    if profile.get("naming", "original") not in NAMING_STYLES:
        raise ValueError("naming must be original, title, or author-title")
    return root


def category_allowed(category, profile):
    return category == ["Unclassified"] or category in profile["taxonomy"]


def load_workspace(value, require_inventory=True):
    directory, paths = workspace_paths(value)
    profile = read_json(paths["profile"])
    root = profile_root(profile, directory)
    labels = validate_labels(read_json(paths["labels"]))
    inventory = None
    if paths["inventory"].exists():
        inventory = read_json(paths["inventory"])
        validate_inventory_source(inventory, root)
    elif require_inventory:
        raise ValueError("Workspace needs an inventory; run refresh-workspace first")
    return root, paths, profile, inventory, labels


def init_workspace(args):
    directory, paths = workspace_paths(args.workspace)
    if paths["profile"].exists():
        raise ValueError("Workspace already initialized; edit profile.json to change preferences")
    root = Path(args.root).expanduser().resolve(strict=True)
    taxonomy_path = (Path(args.taxonomy).expanduser() if args.taxonomy else
                     Path(__file__).resolve().parent.parent / "references" / "default-taxonomy.json")
    data = read_json(taxonomy_path)
    if not isinstance(data, dict) or "categories" not in data:
        raise ValueError("Taxonomy file must contain a categories list")
    taxonomy = validate_taxonomy(data["categories"])
    profile = {"schema": 1, "source_root": str(root), "taxonomy": taxonomy,
               "sample_pages": args.sample_pages, "batch_size": args.batch_size,
               "naming": args.naming}
    profile_root(profile, directory)
    # Support adoption of the v0.1.0 working directory without replacing its state.
    if paths["inventory"].exists():
        existing = read_json(paths["inventory"])
        validate_inventory_source(existing, root)
    if paths["labels"].exists():
        validate_labels(read_json(paths["labels"]))
    else:
        write_json(paths["labels"], {"books": {}})
    write_json(paths["profile"], profile)
    print(f"Initialized workspace: {directory}")


def queue_state(inventory, labels, profile):
    groups = group_files(inventory)
    pending, review = [], []
    for sha, entries in groups.items():
        label = labels.get(sha, {})
        category = label.get("category")
        if category is None:
            reason, queue = "missing_classification", pending
        elif not category_allowed(category, profile):
            reason, queue = "taxonomy_changed", pending
        elif category == ["Unclassified"] or label.get("confidence", "low") == "low":
            reason, queue = "low_confidence_or_unclassified", review
        else:
            continue
        queue.append({"sha256": sha, "paths": [e["path"] for e in entries],
                      "metadata": entries[0]["metadata"], "existing_label": label, "reason": reason})
    return pending, review


def refresh_workspace(args):
    root, paths, profile, old, labels = load_workspace(args.workspace, require_inventory=False)
    old_hashes = set(group_files(old)) if old else set()
    old_paths = {e["path"]: e["sha256"] for e in old["files"]} if old else {}
    scan(argparse.Namespace(root=root, out=paths["inventory"],
                            previous=paths["inventory"] if old else None,
                            sample_pages=profile["sample_pages"], reextract=args.reextract,
                            scan_mode=args.scan_mode))
    inventory = read_json(paths["inventory"])
    hashes = set(group_files(inventory))
    new_paths = {e["path"]: e["sha256"] for e in inventory["files"]}
    pending, review = queue_state(inventory, labels, profile)
    # Not-seen hashes are not confirmed deletions, especially if there are scan errors.
    print(f"New hashes: {len(hashes - old_hashes)}; retained: {len(hashes & old_hashes)}; "
          f"not seen: {len(old_hashes - hashes)}; pending: {len(pending)}; review: {len(review)}. "
          "Existing labels retained.")
    print(f"New paths: {len(new_paths.keys() - old_paths.keys())}; "
          f"not-seen paths: {len(old_paths.keys() - new_paths.keys())}; "
          f"changed content paths: {sum(old_paths[p] != new_paths[p] for p in old_paths.keys() & new_paths.keys())}.")


def safe_report(path, root, protected=()):
    out = outside(path, root)
    if any(inside(out, p) or inside(p, out) for p in (Path(v).resolve() for v in protected)):
        raise ValueError("Output must not overlap a workspace or input data path")
    return out


def pending_queue(args):
    root, paths, profile, inventory, labels = load_workspace(args.workspace)
    pending, review = queue_state(inventory, labels, profile)
    queue = review if args.review else pending
    if args.offset < 0:
        raise ValueError("Offset must not be negative")
    result = {"schema": 1, "pending_total": len(pending), "review_total": len(review),
              "queue": "review" if args.review else "pending", "offset": args.offset,
              "batch_size": profile["batch_size"], "scan_errors": len(inventory.get("errors", [])),
              "taxonomy": profile["taxonomy"],
              "selected": queue[args.offset:args.offset + profile["batch_size"]]}
    if args.out:
        write_json(safe_report(args.out, root, paths.values()), result)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


def merge_labels(args):
    _, paths, profile, inventory, labels = load_workspace(args.workspace)
    updates = validate_labels(read_json(args.updates))
    present = set(group_files(inventory))
    merged = dict(labels)
    for sha, patch in updates.items():
        if sha not in present:
            raise ValueError(f"Update references hash not present in inventory: {sha}")
        if "category" in patch and not category_allowed(patch["category"], profile):
            raise ValueError(f"Category is not in current taxonomy: {patch['category']!r}")
        # A partial patch must never reset the existing reading status or metadata.
        previous = labels.get(sha, {})
        updated = {**previous, **patch}
        if "metadata_sources" in previous or "metadata_sources" in patch:
            sources = dict(previous.get("metadata_sources", {}))
            incoming = patch.get("metadata_sources", {})
            for field in ENRICH_FIELDS:
                if field in patch and field not in incoming:
                    sources.pop(field, None)  # an independently edited value has new evidence
            for field, source in incoming.items():
                if field not in patch:
                    raise ValueError(f"Metadata provenance requires its field in the same patch: {field}")
                sources[field] = source
            updated["metadata_sources"] = sources
        merged[sha] = updated
    data = {"books": merged}
    validate_labels(data)
    write_json(paths["labels"], data)
    print(f"Merged {len(updates)} label updates; retained {len(merged)} total historical labels.")

def get_records(args):
    if args.workspace:
        if args.inventory or args.labels:
            raise ValueError("Use --workspace or --inventory with --labels, not both")
        _, _, profile, inv, labels = load_workspace(args.workspace)
    else:
        if not args.inventory or not args.labels:
            raise ValueError("Use --workspace or provide both --inventory and --labels")
        inv = read_json(args.inventory)
        labels = validate_labels(read_json(args.labels))
        profile = None
    groups = group_files(inv)
    records = []
    for sha, entries in groups.items():
        first = entries[0]
        meta = first["metadata"]
        label = labels.get(sha, {})
        if profile and not category_allowed(label.get("category", ["Unclassified"]), profile):
            # A configuration change invalidates the effective classification, not its history.
            label = {**label, "category": ["Unclassified"], "confidence": "low"}
        record = {"sha256": sha, "paths": [x["path"] for x in entries],
                  "size_bytes": first["size_bytes"], "format": first["format"],
                  "title": label.get("title") or meta.get("title", ""),
                  "authors": label.get("authors", meta.get("authors", [])),
                  "language": label.get("language", meta.get("language", "")),
                  "year": label.get("year", None), "isbn": label.get("isbn", meta.get("isbn", "")),
                  "category": normalize_category(label.get("category", ["Unclassified"])),
                  "tags": label.get("tags", []), "confidence": label.get("confidence", "low"),
                  "evidence": label.get("evidence", ""), "status": label.get("status", "unknown"),
                  "publisher": label.get("publisher", meta.get("publisher", "")),
                  "publish_date": label.get("publish_date", ""),
                  "work_id": label.get("work_id", ""), "edition_id": label.get("edition_id", ""),
                  "title_source": "label" if label.get("title") else meta.get("title_source", "filename"),
                  "isbn_candidates": isbn_candidates([label.get("isbn"), *[
                      v for e in entries for v in [e["metadata"].get("isbn"), *list_of(e["metadata"].get("isbn_candidates"))]
                  ]]),
                  "metadata_sources": label.get("metadata_sources", {})}
        records.append(record)
    return Path(inv["source_root"]).resolve(), records


def csv_cell(v):
    text = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v or "")
    # Prevent spreadsheet formula injection from embedded metadata.
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def report_output(args, path, root):
    if args.workspace:
        _, paths = workspace_paths(args.workspace)
        protected = paths.values()
    else:
        protected = (args.inventory, args.labels)
    return safe_report(path, root, protected)



def read_metadata_cache(path):
    if not path.exists():
        return {"schema": 1, "books": {}}
    cache = read_json(path)
    if (not isinstance(cache, dict) or cache.get("schema") != 1
            or not isinstance(cache.get("books"), dict)
            or not all(valid_cache_item(value, key) for key, value in cache["books"].items())):
        raise ValueError("Invalid metadata cache; preserve it for review and recreate explicitly")
    return cache


def enrich_isbn(args):
    root, paths, _, _, _ = load_workspace(args.workspace)
    _, records = get_records(argparse.Namespace(workspace=args.workspace, inventory=None, labels=None))
    out = report_output(args, args.out, root)
    cache = read_metadata_cache(paths["cache"])
    candidates = {r["sha256"]: r["isbn_candidates"] for r in records}
    allowed = {values[0] for values in candidates.values() if len(values) == 1}
    requested = args.isbn or []
    if args.allow_network:
        normalized = isbn_candidates(requested)
        if not requested or any(isbn13(x) is None for x in requested):
            raise ValueError("Network lookup requires explicitly selected valid --isbn values")
        if len(normalized) > MAX_LOOKUPS or len(requested) > MAX_LOOKUPS:
            raise ValueError(f"Select at most {MAX_LOOKUPS} ISBNs per lookup")
        if not set(normalized).issubset(allowed):
            raise ValueError("Requested ISBN must match an unambiguous observed library identifier")
    else:
        if requested or args.refresh_cache:
            raise ValueError("--isbn and --refresh-cache require explicit --allow-network approval")
        normalized = []
    attempted, errors = [], []
    for isbn in normalized:
        if isbn in cache["books"] and not args.refresh_cache:
            continue
        if attempted:
            time.sleep(1.05)
        attempted.append(isbn)
        try:
            item = fetch_isbn(isbn)
            if not valid_cache_item(item, isbn):
                raise ValueError("Provider returned invalid cache data")
            cache["books"][isbn] = item
            write_json(paths["cache"], cache)
        except (OSError, ValueError) as exc:
            errors.append({"isbn": isbn, "error": str(exc)})
            break  # no automatic retry or further queries after a provider failure
    rows = []
    for book in records:
        values = candidates[book["sha256"]]
        row = {"sha256": book["sha256"], "title": book["title"], "observed_isbns": values,
               "status": "no_valid_isbn" if not values else "ambiguous_isbn",
               "proposed_patch": {}, "conflicts": {}}
        if len(values) == 1:
            isbn = values[0]
            item = cache["books"].get(isbn)
            row["status"] = "not_queried" if item is None else item["status"]
            if item:
                proposed, conflicts = metadata_suggestions(book, item)
                provenance = {"provider": item["provider"], "isbn": isbn,
                              "retrieved_at": item["retrieved_at"], "url": item["requested_url"]}
                row["provenance"] = provenance
                row["provider_record"] = item["record"]
                row["conflicts"] = conflicts
                if proposed:
                    row["proposed_patch"] = {**proposed, "metadata_sources": {
                        field: dict(provenance) for field in proposed}}
        rows.append(row)
    result = {"schema": 1, "provider": PROVIDER, "network_attempted": attempted,
              "eligible_isbns": sorted(allowed), "uncached_isbns": sorted(allowed - cache["books"].keys()),
              "errors": errors, "books": rows, "action": "review_only"}
    write_json(out, result)
    print(f"Metadata report: {len(rows)} books, {len(attempted)} lookups, {len(errors)} provider errors. {out}")
    return 1 if errors else 0


def relations(args):
    root, records = get_records(args)
    out = report_output(args, args.out, root)
    groups = relation_groups(records)
    write_json(out, {"schema": 1, "groups": groups, "action": "review_only",
                     "note": "Candidate groups may overlap. None authorizes merging or deleting files."})
    print(f"Exported {len(groups)} review-only relationship groups to {out}")


def catalog(args):
    root, records = get_records(args)
    out = report_output(args, args.out, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                         dir=out.parent, prefix=out.name + ".", suffix=".tmp",
                                         delete=False) as f:
            tmp = Path(f.name)
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows({k: csv_cell(r[k]) for k in FIELDS} for r in records)
        os.replace(tmp, out)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print(f"Exported {len(records)} distinct books to {out}")


def portable_basename(stem, suffix, sha):
    normalized = unicodedata.normalize("NFC", str(stem))
    normalized = "".join("_" if unicodedata.category(c) in {"Cc", "Cf"} else c for c in normalized)
    stem = BAD.sub("_", normalized).strip(" .")[:70]
    # Bound UTF-8 component length as well as character count for portable filenames.
    while len(stem.encode("utf-8")) > 180:
        stem = stem[:-1]
    stem = stem.strip(" .") or "book"
    if RESERVED.match(stem):
        stem = "_" + stem
    return f"{stem}--{sha[:16]}{suffix.lower()}"


def portable_name(name, sha):
    p = PurePosixPath(name)
    return portable_basename(p.stem, p.suffix, sha)


def selected_naming(args):
    if args.naming:
        return args.naming
    if args.workspace:
        _, _, profile, _, _ = load_workspace(args.workspace)
        return profile.get("naming", "original")
    return "original"


def proposed_name(record, style):
    source = PurePosixPath(record["paths"][0])
    if style == "original":
        return portable_name(record["paths"][0], record["sha256"])
    title = clean_text(record.get("title")) or source.stem
    authors = record.get("authors", [])
    if style == "author-title" and authors:
        title = f"{clean_text(authors[0], 32)} - {title}"
    return portable_basename(title, source.suffix, record["sha256"])


def filename_preview(args):
    root, records = get_records(args)
    out = report_output(args, args.out, root)
    style = selected_naming(args)
    rows = [{"sha256": r["sha256"], "source_paths": r["paths"], "title_source": r["title_source"],
             "proposed_filename": proposed_name(r, style)} for r in records]
    write_json(out, {"schema": 1, "naming": style, "books": rows, "action": "review_only"})
    print(f"Previewed {len(rows)} names; no files renamed. {out}")


def obsidian(args):
    root, records = get_records(args)
    out = report_output(args, args.out_dir, root)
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
    if args.workspace:
        directory, _ = workspace_paths(args.workspace)
        separate(directory, dest)
    out = report_output(args, args.out, root)
    if inside(out, dest):
        raise ValueError("Write the plan outside the destination")
    ops, review = [], []
    style = selected_naming(args)
    for r in records:
        if r["category"][0] == "Unclassified" or r["confidence"] == "low":
            review.append({"sha256": r["sha256"], "paths": r["paths"], "reason": "classification needs review"})
            continue
        rel = r["paths"][0]
        target = PurePosixPath(*r["category"], proposed_name(r, style)).as_posix()
        ops.append({"source": rel, "target": target, "sha256": r["sha256"],
                    "duplicates_skipped": r["paths"][1:]})
    plan_data = {"schema": 1, "mode": "copy", "source_root": str(root),
                 "destination_root": str(dest), "naming": style, "operations": ops, "review": review}
    if args.workspace:
        plan_data["workspace_root"] = str(directory)
    write_json(out, plan_data)
    print(f"Planned {len(ops)} copies, {len(review)} groups held for review. {out}")


def apply(args):
    if not args.confirm_copy:
        raise ValueError("Copy requires --confirm-copy after manual review")
    plan_bytes = Path(args.plan).read_bytes()
    plan_data = json.loads(plan_bytes.decode("utf-8-sig"))
    if (not isinstance(plan_data, dict) or plan_data.get("mode") != "copy"
            or plan_data.get("schema") != 1 or not isinstance(plan_data.get("operations"), list)):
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
        # A stat-matched duplicate might actually contain changed bytes.
        # Verify skipped copies too, before creating any destination file.
        duplicates = op.get("duplicates_skipped", [])
        if not isinstance(duplicates, list):
            raise ValueError("Invalid skipped duplicate paths")
        for duplicate in duplicates:
            skipped_source = local_path(root, duplicate)
            if not skipped_source.is_file() or digest(skipped_source) != sha:
                raise ValueError(f"Skipped duplicate is missing or changed; regenerate plan: {skipped_source}")
        if target.exists() and (not target.is_file() or digest(target) != sha):
            raise ValueError(f"Conflicting destination exists: {target}")
        preflight.append((src, target, sha, op))
    log_path = None
    if args.log:
        protected = [Path(args.plan)]
        if plan_data.get("workspace_root"):
            _, state = workspace_paths(plan_data["workspace_root"])
            protected.extend(state.values())
        log_path = safe_report(args.log, root, protected)
        if inside(log_path, dest):
            raise ValueError("Copy log must be outside the destination")
        if log_path.exists():
            raise ValueError("Copy log already exists; choose a new path")
        log_path.parent.mkdir(parents=True, exist_ok=True)
    copied, skipped, errors = 0, 0, []
    def record(log_file, value):
        if log_file is not None:
            log_file.write(json.dumps(value, ensure_ascii=False) + "\n")
            log_file.flush()
    with (log_path.open("x", encoding="utf-8") if log_path else nullcontext(None)) as log_file:
        record(log_file, {"schema": 1, "type": "header", "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
                          "source_root": str(root), "destination_root": str(dest), "started_at": now_utc()})
        for src, target, sha, op in preflight:
            created = False
            outcome = {"type": "copy", "source": op["source"], "target": op["target"], "sha256": sha}
            try:
                src = local_path(root, op["source"])
                target = local_path(dest, op["target"])
                if target.exists():
                    if target.is_file() and digest(target) == sha:
                        skipped += 1
                        outcome["status"] = "already_present"
                    else:
                        raise ValueError("Conflicting destination")
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    local_path(dest, op["target"])
                    with src.open("rb") as src_file, target.open("xb") as dest_file:
                        created = True
                        shutil.copyfileobj(src_file, dest_file, 1024 * 1024)
                    if digest(target) != sha:
                        raise ValueError("Copied bytes do not match approved SHA-256")
                    copied += 1
                    outcome["status"] = "copied"
            except (OSError, ValueError) as e:
                if created:
                    # Remove only the incomplete copy created by this invocation.
                    try:
                        target.unlink()
                    except OSError as cleanup:
                        errors.append(f"{target}: cleanup failed: {cleanup}")
                        outcome["cleanup_error"] = str(cleanup)
                errors.append(f"{src}: {e}")
                outcome["status"] = "error"
                outcome["error"] = str(e)
            # A logging failure must never remove a verified copy.
            record(log_file, outcome)
        record(log_file, {"type": "summary", "copied": copied, "already_present": skipped,
                          "errors": len(errors), "finished_at": now_utc()})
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
    p.add_argument("--scan-mode", choices=SCAN_MODES, default="strict",
                   help="Strict hashes all files (default); fast reuses matching stat evidence")
    p.add_argument("--reextract", action="store_true", help="Ignore cached metadata")
    p.add_argument("--sample-pages", type=int, choices=range(0, 5), default=0)
    p.set_defaults(func=scan)
    p = sub.add_parser("init-workspace", help="Set up persistent, local library preferences")
    p.add_argument("--root", required=True)
    p.add_argument("--workspace", required=True)
    p.add_argument("--taxonomy", help="JSON file with a categories list")
    p.add_argument("--sample-pages", type=int, choices=range(0, 5), default=0)
    p.add_argument("--batch-size", type=int, default=25)
    p.add_argument("--naming", choices=NAMING_STYLES, default="original")
    p.set_defaults(func=init_workspace)
    p = sub.add_parser("refresh-workspace", help="Rescan while preserving classifications")
    p.add_argument("--workspace", required=True)
    p.add_argument("--scan-mode", choices=SCAN_MODES, default="strict",
                   help="Strict hashes all files (default); fast reuses matching stat evidence")
    p.add_argument("--reextract", action="store_true")
    p.set_defaults(func=refresh_workspace)
    p = sub.add_parser("pending", help="Export a bounded classification or review queue")
    p.add_argument("--workspace", required=True)
    p.add_argument("--review", action="store_true")
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--out", help="Write JSON instead of printing it")
    p.set_defaults(func=pending_queue)
    p = sub.add_parser("merge-labels", help="Validate and merge new or revised book labels")
    p.add_argument("--workspace", required=True)
    p.add_argument("--updates", required=True)
    p.set_defaults(func=merge_labels)
    p = sub.add_parser("enrich-isbn", help="Preview ISBN metadata; optional approved network lookup")
    p.add_argument("--workspace", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--allow-network", action="store_true")
    p.add_argument("--isbn", action="append", help="Explicitly approved observed ISBN (repeat up to 10)")
    p.add_argument("--refresh-cache", action="store_true")
    p.set_defaults(func=enrich_isbn)
    for command, func in (("catalog", catalog), ("obsidian", obsidian), ("plan", plan),
                          ("relations", relations), ("filename-preview", filename_preview)):
        p = sub.add_parser(command)
        p.add_argument("--workspace")
        p.add_argument("--inventory")
        p.add_argument("--labels")
        p.add_argument("--out-dir" if command == "obsidian" else "--out", required=True)
        if command == "plan":
            p.add_argument("--destination", required=True)
        if command in {"plan", "filename-preview"}:
            p.add_argument("--naming", choices=NAMING_STYLES)
        p.set_defaults(func=func)
    p = sub.add_parser("apply", help="Apply a reviewed copy plan without overwriting")
    p.add_argument("--plan", required=True)
    p.add_argument("--confirm-copy", action="store_true")
    p.add_argument("--log", help="New JSONL operation report outside source and destination")
    p.set_defaults(func=apply)
    args = parser.parse_args()
    try:
        return args.func(args) or 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
