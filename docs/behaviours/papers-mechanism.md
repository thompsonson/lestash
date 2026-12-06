# Papers: mechanism

How LeStash handles [papers](papers.md) today, and the alternatives for each change.
**No alternative is chosen here:** the owner chooses, and the choice is recorded below,
then modelled in atomicguard before any code.

As read on 6 Dec 2026, at `origin/main` 0ae7321.

## Kind

- An item's kind is a generated column, `items.kind`, from `KIND_SQL` in `core/kinds.py`
  (migration 24). It is worked out from the source, a few metadata keys, whether the item
  has a parent, and whether LeStash holds it.
- `paper` comes only from `source_type = 'arxiv'`. A PDF from `pdf add` is a `document`;
  a Kobo file is a `book`.
- The [ontology](../content-and-activity-ontology-design.md) says the rule is fixed:
  changing it needs a migration that drops and re-adds the column.

### Alternatives

- **A. A flag on the item, read by the kind rule.** The owner's mark is a flag in the
  item's metadata, and `KIND_SQL` returns `paper` when it is set, before the source rule.
  - For: one place still decides the kind; listings and their index are unchanged.
  - Against: a migration, as the rule changes.
- **B. A papers table beside items.** A paper is a row naming its item.
  - For: room for details and identifiers of its own.
  - Against: a second place that says what an item is.

## Details

- An item has `title`, `author` and `url`. arXiv items keep their authors in
  `metadata.authors`.
- `pdf add` fills none of them from the paper: Gray's copy on the Kobo shows the title
  inside the PDF, "Microsoft Word - TheTransactionConcept.doc".
- Nothing fetches details from a DOI.

### Alternatives

- **Fetch from the identifier:** arXiv's API for an arXiv id (already used by the arXiv
  source); a DOI registry for a DOI. Which registry is to be chosen.
- **Where the owner's edits live:** in the item's fields, with the item's history showing
  each change.

## External links

- An item has one `url`. An arXiv item's link is its abstract page; a PDF from `pdf add`
  has none.
- Every change to an item saves its old title, author, `url`, content and metadata in
  `item_history`. So details and links kept in the item's fields and metadata are
  versioned already.

### Proposed

- The paper's flag, identifiers, year and external links live in the item's metadata;
  title and principal author in its own fields. All are versioned by `item_history`, with
  no new table.

## Files and copies

- A PDF's versions are kept as versions of the item's `pdf` media.
- `item_places` records each copy LeStash made: path, SHA-256, `copied_at`,
  `removed_at`. Matching a Kobo copy to its paper uses bytes, not this record: see
  [Reading on the Kobo, mechanism](kobo-reading-mechanism.md#matching-a-copy-to-its-paper).

## Decisions

Recorded here as the owner makes them, with the owner's words.

- 6 Dec 2026, in session: arXiv imports are papers; the owner marks others in the app,
  including while sharing; details fetched when possible, typed otherwise; one paper,
  many sources (superseded below: one source only). See [papers](papers.md).
- 6 Dec 2026, in session: a paper can be unmarked, though it is not expected; details are
  versioned with the item, and the latest update wins. See [B-2](papers.md#b-2--the-owner-marks-an-item-as-a-paper)
  and [B-3](papers.md#b-3--a-papers-details-are-fetched-when-possible-typed-otherwise).
- 6 Dec 2026, in session: a paper has many external links, no single published one; a
  preprint and its published version are one paper. See [B-4](papers.md#b-4--a-paper-has-many-external-links).
- 6 Dec 2026, in session: an identifier is an optional detail, taken from the import, the
  shared link or the PDF, suggested by a title search, or added by the owner; it is never
  the paper's LeStash identity. See [B-3](papers.md#b-3--a-papers-details-are-fetched-when-possible-typed-otherwise).
- 6 Dec 2026, in session, on how a paper is stored: "I do think that we can just keep it
  as an item with a flag or something like that." That is alternative A under Kind.
- 6 Dec 2026, in session: a source, to the owner, is an external link.
- 6 Dec 2026, in session, using the glossary's sense of source: a paper has exactly one
  source; LeStash doesn't merge or link duplicates, which are a data input problem. See [B-4](papers.md#b-4--a-paper-has-many-external-links).
