# Papers

**Status:** proposed, for the owner's review. Every behaviour is `evolving` until the
owner settles it.

## Problem

The owner reads papers: arXiv preprints, and published papers kept as PDFs. LeStash has a
`paper` kind, but only for arXiv items: a PDF of a paper added any other way is a
`document`, with no authors and no external links. A paper's external links, beyond one URL,
have nowhere to go.

It matters because the paper is what the owner thinks about. Its details are what the
Kobo shows ([Reading on the Kobo](kobo-reading.md), B-3), its PDF versions hold the
owner's notes (B-2 there), and its copies on the Kobo must be known as its own (B-1
there).

The owner, 6 Dec 2026, in session: "So we almost have a type that is paper."

## Terms

The shared terms are in the [glossary](../glossary.md): paper, item, kind, external
link, identifier, details, version, copy.

## Behaviours

### B-1 — An arXiv import is a paper

- **Observed behaviour:** an item imported from arXiv is a paper, with its details filled
  from arXiv.
- **Done when:** every arXiv item is of kind `paper`, with its title, authors and arXiv
  link.
- **Settled in:** the owner, 6 Dec 2026, in session: "we can automatically mark imports
  from archive as papers".
- **Mechanism lives in:** [mechanism, Kind](papers-mechanism.md#kind).
- **Rules:**
  - R-1.1 (example): The owner shares "SagaLLM" from arXiv. LeStash holds a paper by
    Edward Y. Chang and Longling Geng, linked to arXiv 2503.11951.
  - R-1.2 (invariant): Every item from arXiv is a paper.

### B-2 — The owner marks an item as a paper

- **Observed behaviour:** in the app, the owner marks an item as a paper: from its page,
  or while sharing it to LeStash.
- **Done when:** the item's page and the share screen each offer "Mark as a paper", and a
  marked item is listed under Papers in the Library.
- **Settled in:** the owner, 6 Dec 2026, in session: "otherwise I mark them via the Stash
  UI. When sharing, it would be good to have the ability to mark it as a paper there".
- **Mechanism lives in:** [mechanism, Kind](papers-mechanism.md#kind).
- **Rules:**
  - R-2.1 (example): The owner opens "Sagas", a PDF added from a folder, and marks it as a
    paper. It is listed under Papers.
  - R-2.2 (example): The owner shares a PDF to LeStash from the phone and marks it as a
    paper on the share screen. It arrives as a paper.
  - R-2.3 (safety): Marking an item as a paper loses none of its files, links, notes or
    history.
  - R-2.4 (example): The owner can unmark a paper, though it is not expected. The owner,
    6 Dec 2026: "technically you could unmark a paper, but I don't think you'd want to."

### B-3 — A paper's details are fetched when possible, typed otherwise

- **Observed behaviour:** when a paper has an identifier, LeStash fills its details from
  it. When it has none, or the fetch finds nothing, the owner types them. The owner can
  edit the details either way. The details are part of the item and versioned with it:
  the latest update wins, whoever made it, and every earlier one stays in the history.
- **Done when:** the paper's page shows its title, authors, principal author and published
  link, and lets the owner edit each.
- **Settled in:** the owner, 6 Dec 2026, in session:
  - "have automated metadata if possible. You know, it might be that it isn't possible and
    I have to manually add it. That's fine."
  - "You should be able to edit the details, definitely. I'd say whoever updates wins, but
    we version it as well. Add that as part of the actual item to be versioned."
- **Mechanism lives in:** [mechanism, Details](papers-mechanism.md#details).
- **Rules:**
  - R-3.1 (example): The owner marks Garcia-Molina & Salem 1987 as a paper and gives its
    DOI. LeStash fills the title "Sagas", the authors, and the DOI link.
  - R-3.2 (example): The owner marks Gray 1981 as a paper; no identifier is found. The owner
    types the title "The Transaction Concept: Virtues and Limitations" and the principal
    author "Jim Gray".
  - R-3.3 (example, negative): The fetch fails. The paper is still a paper, with the details
    it had.
  - R-3.4 (invariant): Every change to a paper's details, by the owner or by a fetch, is a
    new version of the item; the latest is current.
  - R-3.5 (example): The owner corrects the principal author, then a fetch changes it back.
    The fetched value is current, and the owner's correction is in the history.
  - R-3.6 (example): LeStash takes an identifier from the arXiv import, the shared link or
    the PDF's first page or details. A title search only suggests one, for the owner to
    confirm. The owner can add one, such as a DOI, at any time.
  - R-3.7 (invariant): A paper needs no identifier; one without is a paper all the same.
- **Settled further:** the owner, 6 Dec 2026, in session: "we should have the ability to
  add a DOI if available but that is not the LeStash ID for a paper."

### B-4 — A paper has many external links

- **Observed behaviour:** a paper lists every external link the owner or LeStash adds to
  it: arXiv, a DOI, a publisher's page. None is the single "published link". A preprint
  and its published version are one paper.
- **Done when:** a paper's page lists all its external links.
- **Settled in:** the owner, 6 Dec 2026, in session:
  - "there isn't a single publish link, there will be multiples"
  - "we don't differentiate between preprint and published here. This is just about, you
    know, tracking papers that are interesting for me and my notes on them and their
    external sources."
  - "For me, a source is just a link to an external document… really sources are very
    secondary." These documents call that an external link; see the
    [glossary](../glossary.md).
- **Mechanism lives in:** [mechanism, External links](papers-mechanism.md#external-links).
- **Rules:**
  - R-4.1 (example): SagaLLM's arXiv preprint and its published version are one paper,
    with both links.
  - R-4.2 (example): The owner adds Sagas' DOI link to the paper. The paper lists it beside
    any link it had.
- **Assumed:** a paper has exactly one source: the one way it reached LeStash, as the
  [glossary](../glossary.md) defines source. LeStash doesn't merge or link two items
  holding the same paper; that is a data input problem, for the owner. The owner, 6 Dec
  2026, in session: "We don't merge or link or anything like that. That's a data input
  challenge. We may come back and change the behavior later, but for the moment… we
  assume there is only ever one source."
  - R-4.3 (invariant): A paper has exactly one source.

### B-5 — A paper knows its PDF versions and its copies

- **Observed behaviour:** a paper holds its PDF versions, from the clean original to the
  latest annotated one, and knows where each copy LeStash made of it is.
- **Done when:** the paper's page shows its current PDF, its earlier versions, and where
  its copies are, such as "on the Kobo".
- **Settled in:** the versions, by [Reading on the Kobo, B-2](kobo-reading.md#b-2--the-papers-pdf-is-the-latest-annotated-version);
  the copies, `evolving`.
- **Mechanism lives in:** [mechanism, Files and copies](papers-mechanism.md#files-and-copies).
- **Rules:**
  - R-5.1 (invariant): A copy LeStash made is known as its paper's copy, whatever the owner
    draws on it.
  - R-5.2 (example): Gray's copy is on the Kobo, annotated. The paper's page says it is on
    the Kobo, and opens the annotated version.
