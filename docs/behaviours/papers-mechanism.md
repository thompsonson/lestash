# Papers: mechanism

How LeStash handles [papers](papers.md) today, and the alternatives for each change.
**No alternative is chosen here:** the owner chooses, and the choice is recorded below.
Papers add state, so they are modelled before any code; the model lives in LeStash, in
[`docs/models/papers/`](../models/papers/README.md), and checks B-2 to B-4. Tracked in
[#499](https://github.com/thompsonson/lestash/issues/499).

As read on 6 Dec 2026, at `origin/main` 0ae7321; links, history and copies updated on 7
Dec 2026, after #473.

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

- An item has `title`, `author` and `url`. `pdf add` sets the title from the file name and
  leaves `author` and `url` empty.
- An arXiv paper's authors are People, linked in `item_agents` with role `author` and a
  `position` (1 is first), origin `import:arxiv`: 61 papers on 6 Dec 2026. Its
  `metadata.authors` holds the names as text too.
- A PDF carries its own title and author in its document details, often wrong: Gray's
  says "Microsoft Word - TheTransactionConcept.doc", by "gray". Its first page usually
  shows the real title, the authors, and sometimes a DOI or arXiv id.
- `item_history` saves the old title, author, content and metadata when one of them
  changes; a change to `url` alone is not saved.
  It does not save `item_agents`, so a change to a People link is not versioned.
- The app's edit form changes the title and the text only.

### Alternatives for authors

- **A. Authors are People** (`item_agents`), as for arXiv; the paper's page links to each.
  - For: one model for every paper; an author's page lists their papers.
  - Against: a change to the authors isn't in the item's history unless history is
    extended to cover the links, which R-3.4 needs: see History below.
- **B. Authors are names in the paper's metadata,** versioned with the item.
  - For: R-3.4 holds with no change to history.
  - Against: arXiv papers would hold authors two ways, and an author has no page.

### Extraction, first iteration

1. The arXiv import, for an arXiv paper: already done.
2. The PDF's document details, title and author, as they are.

Reading the PDF's text (its first page's title, authors, a printed DOI or arXiv id) is
parked, as is any filter on bad titles.

## External links

- An item has one `url`. An arXiv item's link is its abstract page; a PDF from `pdf add`
  has none.
- `item_history` saves a row when an item's title, author, content or metadata changes;
  the row holds the old `url` too, but a change to `url` alone saves nothing. So details
  and links kept in the title, author and metadata are versioned already; `url` is not.

### Proposed: stubs, as the ontology has them

- Each external link is a stub item holding the address and identifier, linked to the
  paper `alternate_of`, as the [ontology](../content-and-activity-ontology-design.md#papers-7-dec-2026-planned)
  says. A list of links in the paper's metadata was proposed first; it would break the
  ontology's rule that a link joins two items, so it is dropped.
- The paper's flag, identifiers and year live in its metadata, and its title in its own
  field, versioned by `item_history` as it is. Authors are People in `item_agents`.
- A paper's own address stays its `url`; only its other links are stubs. The backfill
  that would have made an arXiv paper's `url` a stub is dropped.
- No import fills in an external-link stub: a duplicate stays a data input problem (#476).

## History

- `item_history` is filled by a trigger on `items`: a change to the title, author,
  content or metadata saves the old values. Authors (`item_agents`) and links
  (`item_links`) are rows in other tables, so a change to them saves nothing.
- History came first (migration 1); People and links came later and were never added.
- Intentions already solve this: `intention_history` saves the whole old record, links
  included, as JSON, before each change.
- **Proposed:** each `item_history` row also saves the item's authors in order
  (`agents_old`) and its external links (`links_old`: each link's kind and its far end,
  since `alternate_of` is stored either way round), as JSON. A change to the authors or
  links alone saves a row too (R-3.4, R-3.10).

## Files and copies

- A paper's PDF versions are versions of its `source_pdf` media: the clean original,
  then each annotated state from the Kobo, as built in #473. The latest is current.
- `item_places` records each copy LeStash made: path, SHA-256, `copied_at`,
  `removed_at`. Since #473, a copy LeStash made is matched to its paper by this record,
  whatever was drawn on it; bytes match only files LeStash didn't copy (R-5.1). See
  [Reading on the Kobo, mechanism](kobo-reading-mechanism.md#matching-a-copy-to-its-paper).

## Decisions

Recorded here as the owner makes them, with the owner's words.

- 6 Dec 2026, in session: arXiv imports are papers; the owner marks others in the app,
  including while sharing; details fetched when possible, typed otherwise (superseded
  below: no fetching for now); one paper, many sources (superseded below: one source only). See [papers](papers.md).
- 6 Dec 2026, in session: a paper can be unmarked, though it is not expected (parked below); details are
  versioned with the item, and the latest update wins. See [B-2](papers.md#b-2--the-owner-marks-an-item-as-a-paper)
  and [B-3](papers.md#b-3--a-papers-details-are-extracted-and-the-owner-edits-them).
- 6 Dec 2026, in session: a paper has many external links, no single published one; a
  preprint and its published version are one paper. See [B-4](papers.md#b-4--a-paper-has-many-external-links).
- 6 Dec 2026, in session: an identifier is an optional detail, taken from the import, the
  shared link or the PDF, suggested by a title search, or added by the owner; it is never
  the paper's LeStash identity. See [B-3](papers.md#b-3--a-papers-details-are-extracted-and-the-owner-edits-them). The title search is parked with fetching.
- 6 Dec 2026, in session, on how a paper is stored: "I do think that we can just keep it
  as an item with a flag or something like that." That is alternative A under Kind.
- 6 Dec 2026, in session: a source, to the owner, is an external link.
- 6 Dec 2026, in session, using the glossary's sense of source: a paper has exactly one
  source; LeStash doesn't merge or link duplicates, which are a data input problem. See [B-4](papers.md#b-4--a-paper-has-many-external-links).
- 6 Dec 2026, in session: no fetching for now; details are extracted from what the paper
  arrived with, and the owner edits them. See [B-3](papers.md#b-3--a-papers-details-are-extracted-and-the-owner-edits-them).
- 6 Dec 2026, in session: the first iteration takes the PDF's own details as they are;
  reading the PDF's text is parked. See [B-3](papers.md#b-3--a-papers-details-are-extracted-and-the-owner-edits-them).
- 6 Dec 2026, in session, on authors: "Authors let's create people." Alternative A under
  Details: authors are People in `item_agents`, and the item's history is extended to
  version author links (R-3.10).
- 6 Dec 2026, in session: unmarking is parked: "We don't need that feature right now."
- 7 Dec 2026, in session: papers add state, so they are modelled; "the model can and
  should go in the stash". The model lives in LeStash, in `docs/models/papers/`.
- 7 Dec 2026, in session, on the proposal to keep external links as stubs and to version
  authors and links in history: "that's really clear… we now need to update the ontology
  first." See [External links](#external-links) and [History](#history).
- 13 Dec 2026, in session, on whether an arXiv sync is an extraction (R-3.6): "First
  time but not resync." The first import fills a paper's details; a re-sync of a held
  paper changes none. Quoted from session
  [on #502](https://github.com/thompsonson/lestash/issues/502#issuecomment-7679637539),
  which tracks today's code, where every sync rewrites them.
- 13 Dec 2026, in session, on how LeStash records that the owner typed a detail: "A
  UI/UX review and design is needed for updating the metadata." Quoted from session
  [on #503](https://github.com/thompsonson/lestash/issues/503#issuecomment-7689791282);
  until #503 is designed, the model's results that depend on that record are conditional
  on it.
- 13 Dec 2026, in session, on the #476 proposal: "This seems good, let's try this out and
  see if it works." A paper's own address stays its `url`, the backfill is dropped, only
  its other links are stubs, and no import fills in an external-link stub. Quoted from
  session [on #476](https://github.com/thompsonson/lestash/issues/476#issuecomment-7679688860).
