"""Conservative book identifiers, optional ISBN lookup, and review-only relationships."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import re
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PROVIDER = "Open Library"
BASE = "https://openlibrary.org"
MAX_REPLY = 1024 * 1024
MAX_LOOKUPS = 10
WORK_ID = re.compile(r"^/works/OL[0-9]+W$")
EDITION_ID = re.compile(r"^/books/OL[0-9]+M$")
LANGUAGE_KEY = re.compile(r"^/languages/([a-z]{2,3})$")
IDENTIFIER_PATH = re.compile(r"^/(?:isbn/[0-9]{13}|books/OL[0-9]+M)\.json$")
ENRICH_FIELDS = ("isbn", "title", "authors", "publisher", "publish_date", "year",
                 "language", "edition_id", "work_id")
LANG_CODES = {
    "eng": "en", "fra": "fr", "fre": "fr", "zho": "zh", "chi": "zh",
    "deu": "de", "ger": "de", "jpn": "ja", "kor": "ko", "spa": "es",
    "rus": "ru", "ita": "it", "por": "pt", "ara": "ar",
}
EDITION_SUFFIX = re.compile(
    r"\s*[,;:(\[]?\s*(?:(?:\d+(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+"
    r"(?:edition|ed\.?)|(?:\d+(?:e|ème|eme)\s+édition)|第\s*[0-9一二三四五六七八九十]+\s*版)\s*[)\].]?\s*$",
    re.I,
)


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def isbn13(value):
    """Return a checksum-validated canonical ISBN-13, or None. No search/guessing."""
    if not isinstance(value, str):
        return None
    v = unicodedata.normalize("NFKC", value).strip()
    v = re.sub(r"^(?:urn:isbn:|isbn(?:-?(?:10|13))?\s*:?\s*)", "", v, flags=re.I)
    v = re.sub(r"[\s\-\u2010-\u2015]", "", v).upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", v):
        numbers = [int(x) if x != "X" else 10 for x in v]
        if sum((10 - i) * n for i, n in enumerate(numbers)) % 11 != 0:
            return None
        v = "978" + v[:9]
        return v + str((-sum((1 if i % 2 == 0 else 3) * int(n)
                             for i, n in enumerate(v))) % 10)
    if not re.fullmatch(r"(?:978|979)[0-9]{10}", v):
        return None
    if sum((1 if i % 2 == 0 else 3) * int(n) for i, n in enumerate(v)) % 10:
        return None
    return v


def isbn_candidates(values):
    return sorted({canonical for value in values if (canonical := isbn13(value))})


def list_of(value):
    return value if isinstance(value, list) else []


def clean(value, limit=500):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def year_from(value):
    if isinstance(value, int) and not isinstance(value, bool) and 1000 <= value <= 2199:
        return value
    if isinstance(value, str):
        years = set(re.findall(r"(?<![0-9])(?:1[0-9]{3}|20[0-9]{2}|21[0-9]{2})(?![0-9])", value))
        if len(years) == 1:
            return int(years.pop())
    return None


def language_code(value):
    v = clean(value, 40).lower()
    if v.startswith("/languages/"):
        v = v.removeprefix("/languages/")
    v = v.replace("_", "-")
    if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})*", v):
        return ""
    parts = v.split("-")
    base = LANG_CODES.get(parts[0], parts[0])
    if base in {"und", "mul", "zxx", "mis"}:
        return ""
    return "-".join([base, *parts[1:]])


def valid_provider_url(url):
    u = urlsplit(url)
    return (u.scheme == "https" and u.netloc == "openlibrary.org" and not u.query
            and not u.fragment and bool(IDENTIFIER_PATH.fullmatch(u.path)))


class OpenLibraryRedirect(HTTPRedirectHandler):
    """Permit documented ISBN-to-edition redirects only, never another origin."""
    max_redirections = 2
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid_provider_url(newurl):
            raise ValueError("Unexpected Open Library redirect")
        time.sleep(1.05)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def provider_record(data, requested):
    """Extract only supported fields from a provider response; require matching ISBN."""
    if not isinstance(data, dict):
        raise ValueError("Unexpected metadata response")
    identifiers = isbn_candidates(list_of(data.get("isbn_13")) + list_of(data.get("isbn_10")))
    if requested not in identifiers:
        return {"status": "identifier_mismatch", "record": {}, "observed_isbns": identifiers}
    record = {"isbn": requested}
    title = clean(data.get("title"))
    if title:
        record["title"] = title
    authors = [clean(a.get("name")) for a in list_of(data.get("authors")) if isinstance(a, dict)]
    authors = [a for a in authors if a]
    if authors:
        record["authors"] = list(dict.fromkeys(authors))
    publishers = [clean(p) for p in list_of(data.get("publishers"))]
    publishers = [p for p in publishers if p]
    if publishers:
        record["publisher"] = "; ".join(dict.fromkeys(publishers))[:500]
    date = clean(data.get("publish_date"))
    if date:
        record["publish_date"] = date
        year = year_from(date)
        if year is not None:
            record["year"] = year
    languages = {language_code(x.get("key")) for x in list_of(data.get("languages"))
                 if isinstance(x, dict) and LANGUAGE_KEY.fullmatch(str(x.get("key", "")))}
    languages.discard("")
    if len(languages) == 1:
        record["language"] = languages.pop()
    key = data.get("key")
    if isinstance(key, str) and EDITION_ID.fullmatch(key):
        record["edition_id"] = key
    works = {x["key"] for x in list_of(data.get("works"))
             if isinstance(x, dict) and isinstance(x.get("key"), str) and WORK_ID.fullmatch(x["key"])}
    if len(works) == 1:
        record["work_id"] = works.pop()
    return {"status": "found", "record": record, "observed_isbns": identifiers}


def fetch_isbn(requested):
    """One explicit ISBN request. The caller controls consent, cache and rate."""
    if not isinstance(requested, str) or isbn13(requested) != requested:
        raise ValueError("Request must use a canonical, checksum-valid ISBN-13")
    url = f"{BASE}/isbn/{requested}.json"
    req = Request(url, headers={"Accept": "application/json",
                               "User-Agent": "PersonalLibraryManager/0.2 (https://github.com/AlexgudeXL/personal-library-manager)"})
    opener = build_opener(OpenLibraryRedirect())
    try:
        with opener.open(req, timeout=12) as reply:
            if not valid_provider_url(reply.geturl()):
                raise ValueError("Unexpected Open Library response origin")
            body = reply.read(MAX_REPLY + 1)
            if len(body) > MAX_REPLY:
                raise ValueError("Open Library response exceeds size limit")
            result = provider_record(json.loads(body), requested)
    except HTTPError as exc:
        exc.close()
        if exc.code != 404:
            raise OSError(f"Open Library HTTP {exc.code}; stop and try later") from None
        result = {"status": "not_found", "record": {}, "observed_isbns": []}
    return {**result, "provider": PROVIDER, "isbn": requested,
            "requested_url": url, "retrieved_at": now_utc()}


def valid_cache_item(item, key):
    if (not isinstance(item, dict) or item.get("provider") != PROVIDER
            or not isinstance(key, str) or isbn13(key) != key or item.get("isbn") != key
            or item.get("requested_url") != f"{BASE}/isbn/{key}.json"
            or not isinstance(item.get("retrieved_at"), str)
            or item.get("status") not in {"found", "not_found", "identifier_mismatch"}
            or not isinstance(item.get("record"), dict)):
        return False
    record = item["record"]
    if item["status"] != "found":
        return not record
    if record.get("isbn") != key or not set(record).issubset(ENRICH_FIELDS):
        return False
    for field, value in record.items():
        if field == "authors":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                return False
        elif field == "year":
            if type(value) is not int or year_from(value) != value:
                return False
        elif not isinstance(value, str):
            return False
    if record.get("work_id") and not WORK_ID.fullmatch(record["work_id"]):
        return False
    if record.get("edition_id") and not EDITION_ID.fullmatch(record["edition_id"]):
        return False
    return True


def comparison_value(key, value):
    if key == "isbn":
        return isbn13(value)
    if key == "language":
        return language_code(value)
    if key == "year":
        return year_from(value)
    if key == "authors" and isinstance(value, list):
        return author_key(value)
    if isinstance(value, str):
        return text_key(value)
    return value


def metadata_suggestions(book, item):
    """Separate missing-field suggestions from conflicts; never modify a label."""
    if item["status"] != "found":
        return {}, {}
    suggested, conflicts = {}, {}
    for field in ENRICH_FIELDS:
        candidate = item["record"].get(field)
        if not candidate:
            continue
        current = book.get(field)
        weak_title = field == "title" and book.get("title_source") == "filename"
        if not current or weak_title:
            suggested[field] = candidate
        elif comparison_value(field, current) != comparison_value(field, candidate):
            conflicts[field] = {"current": current, "candidate": candidate}
    return suggested, conflicts


def text_key(value):
    value = clean(value)
    normalized = unicodedata.normalize("NFKD", value.casefold())
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", normalized, re.UNICODE))


def title_key(value):
    return text_key(EDITION_SUFFIX.sub("", clean(value)))


def author_key(authors):
    # Normalize ordering within each name and in a list; require complete name match.
    keys = [tuple(sorted(text_key(name).split())) for name in list_of(authors)]
    return tuple(sorted(set(key for key in keys if key)))


def member_summary(record):
    return {key: record.get(key) for key in
            ("sha256", "title", "authors", "language", "year", "isbn",
             "work_id", "edition_id", "paths")}


def relation_groups(records):
    """Index by independent evidence without pairwise O(n^2) comparisons."""
    by_key = defaultdict(list)
    for book in records:
        candidates = isbn_candidates(list_of(book.get("isbn_candidates")) + [book.get("isbn")])
        if len(candidates) == 1:
            by_key[("same_isbn_candidate", candidates[0])].append(book)
        work = book.get("work_id")
        if isinstance(work, str) and WORK_ID.fullmatch(work):
            by_key[("shared_work_id_candidate", work)].append(book)
        title = title_key(book.get("title"))
        authors = author_key(book.get("authors"))
        if title and len(title) >= 4 and authors and book.get("title_source") != "filename":
            by_key[("same_title_author_candidate", (title, authors))].append(book)
    result = []
    for (basis, key), members in by_key.items():
        if len({b["sha256"] for b in members}) < 2:
            continue
        languages = {language_code(b.get("language")).split("-")[0] for b in members}
        languages.discard("")
        ids = {isbn13(b.get("isbn")) for b in members}
        ids.discard(None)
        years = {year_from(b.get("year")) for b in members}
        years.discard(None)
        if basis == "same_isbn_candidate":
            kind = "same_isbn_candidate"
        elif len(languages) >= 2:
            kind = "translation_or_language_variant_candidate"
        elif len(ids) >= 2 or len(years) >= 2:
            kind = "different_edition_candidate"
        else:
            kind = "same_work_candidate"
        result.append({"kind": kind, "basis": basis, "evidence_key": key,
                       "members": [member_summary(b) for b in members],
                       "action": "review_only"})
    return result
