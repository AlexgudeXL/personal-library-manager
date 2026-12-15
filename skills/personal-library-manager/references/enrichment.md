# Optional metadata enrichment, relationships, and filename previews

These v0.2.0 development features are local and review-only by default. They do not delete or move source books or automatically accept external metadata.

## ISBN enrichment (Open Library)

Use the current [Open Library ISBN/Edition API](https://openlibrary.org/dev/docs/api/books) in accordance with its [API usage and rate limits](https://openlibrary.org/developers/api).

First generate an **offline preview**:

```bash
python scripts/library.py enrich-isbn --workspace "WORK" --out "WORK/metadata-report.json"
```

The report lists observed ISBN candidates per active book, unique eligible ISBNs, cache hits, and uncached ISBNs. ISBN-10 and ISBN-13 values are checksum-validated and converted to canonical ISBN-13. The identifiers may originate in labels, EPUB package identifiers, or explicit PDF ISBN metadata fields. A valid checksum does not prove a particular file is the correct edition. Missing or multiple distinct valid ISBNs are held for manual review. After upgrading an older inventory, use `refresh-workspace --reextract` once to collect newly supported fields.

**Only if the user explicitly approves specific ISBNs**, request them:

```bash
python scripts/library.py enrich-isbn --workspace "WORK" --out "WORK/metadata-report.json" --allow-network --isbn 9780140328721
```

That ISBN is an illustrative public identifier from the provider's documentation; replace it with an approved, unambiguous observed identifier. Repeat `--isbn` to approve up to ten values in a batch. The CLI sends ISBNs (not local paths, labels, titles, reading status, book text, files or catalog data) to Open Library over HTTPS. An ISBN query can still reveal a reading interest to the provider; normal network/request metadata is visible to the provider. Ask before transmitting any identifiers. Do not use this command for bulk metadata harvesting.

The CLI identifies the application, uses a conservative one-request-per-second pacing, accepts only documented same-origin HTTPS edition redirects, caps response size, caches successful/not-found/mismatched results in `metadata-cache.json`, and stops a batch after a provider error (including throttling). Use `--refresh-cache` only with an explicitly approved network query. Offline use never sends a request.

The provider response must contain the requested ISBN among its declared identifiers before suggesting values; a mismatch is not accepted. The report separates:

- **`proposed_patch`:** fields missing locally, or a replacement candidate for a provisional filename-derived title. Its per-field `metadata_sources` records provider, ISBN, URL and retrieval date.
- **`conflicts`:** a nonempty existing value differs from the provider. Present both; do not overwrite an accepted local value without approval.
- **`provider_record`:** the limited extracted fields. Edition API records frequently contain author references rather than author names; the CLI does not fetch extra author records and may be unable to enrich authors. A record can contain multiple languages or works; ambiguous fields are omitted.

After user review, use the existing `merge-labels` command with a selected subset of proposed fields, including matching `metadata_sources` entries. Keep provenance with each adopted field. For example, a patch may add a publisher and its source; never merge the entire report as a label file. A later independent field edit removes old provenance unless a new source is supplied.

## Edition and translation candidates

```bash
python scripts/library.py relations --workspace "WORK" --out "WORK/relations.json"
```

Compare distinct file hashes using independent, conservative signals:

- Same checksum-valid ISBN: same-identifier candidate, not proof of an exact duplicate.
- Same recorded Open Library work ID: work relationship candidate; different documented language codes suggest a possible translation/language variant.
- Same normalized title (including conservative edition-suffix normalization) and matching complete normalized author names: possible related editions. Different years or valid ISBNs strengthen the candidate.

Groups may overlap. Titles derived solely from filenames do not create title-author relationship candidates. Translated titles often differ; without a shared work identifier or sufficiently matching title-author evidence, no automatic translation candidate is created. Review all groups manually. Exact SHA-256 duplicate detection is a separate process; identical titles or ISBNs are never sufficient to delete or merge files.

## Standardized copy filenames

The default style remains `original`. The profile may persist `"naming": "author-title"`, or use `--naming` to override for a single preview or plan.

```bash
python scripts/library.py filename-preview --workspace "WORK" --naming author-title --out "WORK/filenames.json"
python scripts/library.py plan --workspace "WORK" --naming author-title --destination "DEST" --out "WORK/plan.json"
```

Styles: `original` (source stem), `title` (available title), and `author-title` (first available author + title). All styles retain the actual source extension and a short content-hash suffix, remove unsafe filename characters, and bound both character and UTF-8 byte length. These are proposals, not source-file renames. Long complete paths still depend on operating system/filesystem limits. Flag filename-derived or weak titles for review before selecting a naming style.

## Optional copy operation log

Only after explicit approval of the reviewed plan:

```bash
python scripts/library.py apply --plan "WORK/plan.json" --confirm-copy --log "WORK/copy-001.jsonl"
```

The new JSON Lines log must not already exist and must be outside source and destination directories. It records the plan's SHA-256, source and target paths, per-file result (copied, already present, error), and a final summary when completed. It is local/private and is not an automatic rollback mechanism. An interrupted run may leave partial logs or verified copies; inspect the log and plan before repeating. Re-applying the same plan safely skips matching existing copies. Use a new log filename.
