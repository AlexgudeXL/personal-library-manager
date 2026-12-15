# Semantic classification and label format

## Principles

- Choose a single primary category using the subject a reader expects, not the folder name. Include secondary topics as tags. Use up to three category levels; adapt taxonomy with the user rather than forcing unsuitable books into existing labels.
- Observe title, author, EPUB package metadata, PDF metadata, optional short excerpts, and filenames. Filename guesses are weak evidence. Distinguish a real title from an internal PDF filename. Resolve uncertain classifications as "Unclassified"; state what evidence is missing.
- Preserve the original language/title and actual reading status. Do not guess reading progress or invent edition, ISBN, or publication year. An ISBN must be observed in metadata or independently verified with the user's permission.
- Example: a text on neural operators for PDEs can be primary "Science & Engineering / Scientific Computing / Scientific Machine Learning" and tag neural operators, PDEs, deep learning. A numerical analysis textbook belongs in Mathematics, even if it has programming examples.
- Optionally reuse old labels matching the same sha256 during incremental scans, and classify new hashes only. Different editions and translations can be flagged as candidates for user review but do not merge on a title match.

## Suggested taxonomy

- Mathematics: Linear Algebra; Calculus & Analysis; Probability & Statistics; Optimization; Numerical Analysis; Differential Equations; Discrete Mathematics
- Physics: Mechanics; Electromagnetism; Quantum Mechanics; Thermodynamics; Computational Physics
- Computer Science: Programming; Algorithms & Data Structures; Systems; Databases; Networks; Software Engineering; Security; Theory
- Artificial Intelligence: Machine Learning; Deep Learning; Generative AI; Agents; Natural Language Processing; Computer Vision
- Science & Engineering: Scientific Computing; Scientific Machine Learning; Engineering; Biology; Chemistry; Earth Science
- Languages: English; French; Other Languages
- Humanities & Social Sciences: Philosophy; History; Psychology; Economics; Sociology; Politics
- Business & Finance: Finance; Entrepreneurship; Management
- Literature: Fiction; Poetry; Essays; Classics
- Arts & Design: Visual Arts; Music; Architecture
- General & Reference
- Unclassified

## Labels JSON (UTF-8)

An object with one `books` map keyed by the exact inventory SHA-256, each value an object. Category is an array of 1–3 safe directory components, NOT a path string. Use `confidence` as low/medium/high; `status` as unread/reading/finished/reference/unknown. Omitted labels remain unclassified. Avoid separators, control chars, reserved Windows names, and trailing dots/spaces in category components. Keep values factual and short.

```json
{
  "books": {
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa": {
      "title": "An Example Book",
      "authors": ["Example Author"],
      "language": "en",
      "year": null,
      "isbn": "",
      "category": ["Mathematics", "Linear Algebra"],
      "tags": ["matrix algebra"],
      "confidence": "high",
      "evidence": "Title and opening pages agree.",
      "status": "reading"
    }
  }
}
```

The example SHA and metadata are fictitious. A missing status is unknown, not unread.

## Optional bibliographic fields (v0.2.0 development)

Labels may also include `publisher`, `publish_date`, `edition_id` (observed Open Library `/books/OL…M`), `work_id` (observed `/works/OL…W`), and `metadata_sources` (an object mapping each enriched field to its provenance). Leave unknown fields blank/null rather than guessing. For externally proposed metadata, read [enrichment.md](enrichment.md), accept only reviewed fields, and submit the associated source record in the same partial update. Existing metadata and reading status must not be silently overwritten.
