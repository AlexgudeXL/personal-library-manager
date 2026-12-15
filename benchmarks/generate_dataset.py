"""Create a deterministic, entirely fictional ebook fixture collection (no downloads)."""
import argparse
import hashlib
import json
from pathlib import Path
from xml.sax.saxutils import escape
import zipfile

MAX_BOOKS = 10_000
PROFILES = ("fast", "mixed")
TITLES = (
    ("Synthetic Linear Algebra", "en", ["Mathematics", "Linear Algebra"]),
    ("合成量子力学", "zh", ["Physics", "Quantum Mechanics"]),
    ("Algèbre numérique – exercice", "fr", ["Mathematics", "Numerical Analysis"]),
)
CONTAINER = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="content.opf" '
             'media-type="application/oebps-package+xml"/></rootfiles></container>')


def sha256(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def spec(index, profile):
    title, lang, category = TITLES[index % len(TITLES)]
    # Unique names and portable characters even on Windows.
    kind = ("epub" if index % 5 == 0 else
            "broken_epub" if index % 5 == 1 else "placeholder") if profile == "mixed" else "placeholder"
    suffix = ".mobi" if kind == "placeholder" else ".epub"
    return {
        "index": index, "path": f"shelf-{index % 4}/{index:05d} - {title}{suffix}",
        "title": f"{title} {index:05d}", "language": lang, "category": category,
        "kind": kind,
    }


def write_book(path, book, revision=0):
    """Only called for fixture files managed by this module."""
    path.parent.mkdir(parents=True, exist_ok=True)
    marker = f"PLM synthetic fixture {book['index']} revision {revision}".encode()
    if book["kind"] != "epub":
        # Not real MOBI or EPUB content; intentionally exercises filename fallback.
        path.write_bytes(marker + b"\n" + b"synthetic fixture " * 256)
        return
    title = escape(book["title"])
    identifier = f"urn:plm:synthetic:{book['index']}:{revision}"
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="id">{identifier}</dc:identifier><dc:title>{title}</dc:title>'
        f'<dc:language>{book["language"]}</dc:language><dc:creator>Fixture Author</dc:creator>'
        '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta>'
        '</metadata><manifest><item id="page" href="page.xhtml" media-type="application/xhtml+xml"/>'
        '<item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>'
        '</manifest><spine><itemref idref="page"/></spine></package>'
    )
    page = ('<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Fixture</title></head>'
            f'<body><p>{marker.decode()}</p></body></html>')
    nav = ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
           '<head><title>Contents</title></head><body><nav epub:type="toc"><ol>'
           '<li><a href="page.xhtml">Fixture</a></li></ol></nav></body></html>')
    # Fixed ZIP metadata and stored bytes make the file hash reproducible.
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in (("mimetype", "application/epub+zip"),
                           ("META-INF/container.xml", CONTAINER),
                           ("content.opf", opf), ("page.xhtml", page), ("nav.xhtml", nav)):
            info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            info.create_system = 0
            archive.writestr(info, data.encode("utf-8"), compress_type=zipfile.ZIP_STORED)


def generate(destination, books, profile="mixed"):
    """Create a NEW directory containing books/ and manifest.json; never overwrite."""
    if type(books) is not int or not 10 <= books <= MAX_BOOKS:
        raise ValueError(f"books must be between 10 and {MAX_BOOKS}")
    if profile not in PROFILES:
        raise ValueError("unknown profile")
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    source = destination / "books"
    source.mkdir()
    entries = []
    for i in range(books):
        book = spec(i, profile)
        path = source / book["path"]
        write_book(path, book)
        book["sha256"] = sha256(path)
        entries.append(book)
    duplicates = []
    for book in entries[:max(1, min(100, books // 20))]:
        old = source / book["path"]
        rel = f"duplicates/copy-{book['index']:05d}{old.suffix}"
        target = source / rel
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(old.read_bytes())
        duplicates.append({"path": rel, "sha256": book["sha256"]})
    manifest = {"schema": 1, "synthetic": True, "profile": profile,
                "unique_books": books, "physical_files": books + len(duplicates),
                "books": entries, "duplicates": duplicates}
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="NEW directory; refuses existing paths")
    parser.add_argument("--books", type=int, default=100, metavar="10..10000")
    parser.add_argument("--profile", choices=PROFILES, default="mixed")
    args = parser.parse_args()
    try:
        manifest = generate(args.output, args.books, args.profile)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Created {manifest['physical_files']} synthetic files in {args.output / 'books'}")
    print(f"Ground truth: {args.output / 'manifest.json'}")


if __name__ == "__main__":
    main()
