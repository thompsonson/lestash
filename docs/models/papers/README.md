# Papers: a checked model

A model of [papers](../../behaviours/papers.md), B-2, B-3 and B-4, and its
[mechanism](../../behaviours/papers-mechanism.md), as the
[ontology's Papers section](../../content-and-activity-ontology-design.md#papers-7-dec-2026-planned)
plans it. Issue #499.

## Files

- `Papers.tla`: one item that is, or becomes, a paper; its details, external links and
  history; the owner, extraction and the arXiv sync that write them; and crashes.
- `run.sh`: every case, with TLC 2.19 (the same jar as `docs/models/youtube-comments/`).
  `bash run.sh` prints the model's sha256 and commit, then each case with its start,
  finish and seconds. `TRACE=1` prints the trace of each violated case.

## What is modelled

- **The item:** its source is a PDF (a folder or a share) or arXiv; TLC runs both.
  - An arXiv item is a paper from its import (B-1).
  - A PDF item becomes a paper when the owner marks it, from its page or the share screen.
  - The flag is in the item's metadata; the kind rule reads it first, as the ontology says.
- **Details** are four fields, each a value that records who wrote it:
  - `title`: the items row's title and author text;
  - `meta`: the metadata: year, identifiers, notes, and the paper flag;
  - `authors`: the People in `item_agents`, in order; any add, remove or reorder is a new value;
  - `links`: the external links, each a stub linked `alternate_of`.
- **The enricher's record** (`record`) is not a detail. It is the PDF enricher's own keys
  in the same metadata as `meta`, so a write of the whole metadata carries both.
- **The owner** edits a detail, adds a link with or without its identifier in one write
  (R-3.7), removes a link, and asks for the details to be extracted again.
  - Before a mark, only the title is editable, as in today's edit form.
  - The edit form covers `title` and the whole metadata. A form that reads before it saves can be
    open while other writes land.
  - Asking again: the app asks before replacing what the owner typed, and the owner
    answers yes or no. Source: the paper's actions in
    [`docs/ux-object-model-design.md`](../../ux-object-model-design.md), "Extract details
    again … asks before replacing what you typed". That doc settles this, not an owner's
    decision here. How the app asks waits on #503.
- **Marking** asks for one extraction, in the same write as the flag.
- **Extraction** reads the PDF's document details (title and author), then writes.
  - The PDF may hold either, both or neither (R-3.3).
  - Every extraction finds the same values. Each PDF version of a paper is taken to carry
    its clean original's document details: an annotated state adds drawings, not new
    details. No source confirms this. If a new version's details differed, its
    extraction would be one more LeStash write, checked the same way, so no rule changes.
  - Between the read and the write the owner can edit, as #401's rule leaves a gap.
  - Several extractions can be running: the mark's, and the owner's asks.
- **The arXiv sync** reads arXiv and the held paper, then writes, as today's code does:
  - `sync()` phase 3 re-reads every saved arXiv paper
    (`packages/lestash-arxiv/src/lestash_arxiv/source.py`, "Update detection");
  - `_held_paper` reads the held metadata when the paper is yielded (same file);
  - `_UPSERT` in `packages/lestash/src/lestash/core/sync.py` then writes the title,
    author and metadata whenever they differ.
  - One sync runs at a time here. This is an assumption: no source says a manual sync
    (CLI or API) can't run beside the timer's. It doesn't matter in the design, where a
    re-sync writes no details, so two at once change none. In today's code, an overlap
    would only add more ways to fail.
- **The PDF enricher** runs before and after a mark: re-enrichment, `lestash enrich --all`,
  or POST /enrich. As built, `_update_parent_item`
  (`packages/lestash/src/lestash/core/pdf_enrich/persistence.py:604`) reads the
  metadata inside `write_transaction` (line 92) and sets only its own keys,
  `pdf_sha256`, `extractor_version`, `enrichment_status` and `enriched_at` (lines
  613-616), in that write. It never touches the title, author, identifiers or links.
- **A crash** loses what was in memory: an open form, a two-step mark's or enricher's
  read, a sync, and any extraction request not stored. What was written stays. One crash per run.
- **History** keeps a field's old value when it changes, if the trigger saves that field.
- **Writes are atomic.** Every write is one transaction.

### Switches

Each is TRUE in the design run. Each FALSE case shows the rule it breaks.

- `HistoryAgents`: each `item_history` row saves the authors (`agents_old`).
- `HistoryLinks`: each `item_history` row saves the external links (`links_old`).
- `MarkInOneWrite`: the flag is set inside one write. FALSE: the metadata is read first
  and written back with the flag.
- `MarkOnce`: marking an item already a paper does nothing. FALSE: it asks another extraction.
- `EditWritesChanged`: the owner's save writes only the field changed, in one write.
  FALSE: the form writes back its whole row as it read it, the paper flag included.
- `ExtractKeepsTyped`: an extraction writes no field whose current value the owner typed,
  unless the owner asked after typing it and said yes. **Conditional on #503**, which
  designs how LeStash records that the owner typed a detail.
- `AskConfirms`: an ask replaces a typed value only when the owner says yes.
- `CheckInWrite`: the extraction's "owner typed" check reads the item inside its write.
  FALSE: it uses what the extraction read while preparing.
- `ResyncKeepsDetails`: a sync of a held paper writes no details. FALSE is today's code, #502.
- `DurableRequest`: an extraction request is stored in the same write as the mark or ask,
  and read again after a restart.
- `DoneInSameWrite`: an extraction's write also marks its request done, so it runs at most once.
- `StubsStayStubs`: no import fills in a paper's external link stub (#476).
- `EnrichOwnKeys`: the enricher sets only its own keys, inside one write, as built.
  FALSE: it reads the metadata first, then writes the whole of it back, the paper flag included.

One more constant is FALSE in the design run:

- `ExtractSinceAsked`: an alternative to `ExtractKeepsTyped`. An extraction writes a
  field only if it is unchanged since the extraction was asked.

### Rules checked

| Rule | Model |
|---|---|
| R-2.3 marking loses nothing | `MarkLosesNothing`, `StaysPaper`, `HistoryNeverShrinks` |
| R-3.4 every change is a new version; the latest is current | `Versioned`, `HistoryKept` |
| R-3.5 an author correction shows before and after | `HistoryKept` |
| R-3.10 author adds, removals and reorders are versioned | `HistoryKept`, `Versioned` |
| R-3.6 extraction runs when the item becomes a paper, and again only when asked | `ExtractWhenAsked`, `ExtractionsRun`, `AtMostOnce` |
| R-3.6 for arXiv: "First time but not resync" | `ResyncChangesNothing` |
| R-3.6 never quietly replaces a detail the owner typed | `NoQuietReplace` (conditional on #503) |
| R-3.1, R-3.3 extraction fills what it found, else the item keeps its details | `FillsWhatItFound` |
| R-4.3 a paper has exactly one source; stubs are not sources | `OneSource` |

- **Quiet** means a LeStash write replaced a value the owner typed, unless the owner asked
  for that extraction after typing it and said yes. A mark's own extraction is never asked.
- **"Latest is current"** holds because each write is atomic and saves what it replaced.
- **`StaysPaper`:** once marked, the item stays a paper. Unmarking is parked, so only a
  lost flag can unmark it.
- **Two rules restate their switch,** so they check nothing more than it:
  - `OneSource` restates `StubsStayStubs`: only `FillStub`, off in the design, gives a
    stub a source of its own.
  - `ResyncChangesNothing` restates `ResyncKeepsDetails`: with it, a sync writes the
    values it found.
- **`FillsWhatItFound`** should fail in no case: in every alternative modelled, a found
  field is skipped only when the owner typed it. That is reasoned from each switch; only
  the design run checks it. It guards a future check that skips more.
- **`MarkLosesNothing`** can fail only through `MarkInOneWrite = FALSE`. Files are not
  modelled: no modelled writer touches `item_media`. What the failing case loses is the
  enricher's record: here nothing else in the metadata changes between the mark's read and
  its write. A note is in the same metadata, so a mark that read before a note was
  written would lose it the same way; no run shows that.

### Not modelled

- B-1, an arXiv import is a paper: a rule on import, with no state the others need.
- B-5, PDF versions and copies: built in #473 and #485, and checked there. No rule here
  depends on them.
- Which author is principal (R-3.9) and a paper with no identifier (R-3.8): no state.
- Re-extraction of an arXiv paper: extraction here reads the PDF only.
- Fields are coarse: the title and author text are one field, and the year, identifiers,
  notes and flag are another. Only the enricher's keys are split out.
  - So a stale write of the metadata is caught as a whole: `mark-writes-back-metadata`,
    `stale-edit-form` and `enricher-writes-whole-blob` show it.
  - Two writes to different keys of the details' metadata, each in one write, are not
    told apart. No run backs a claim about that finer split.
- Unmarking: parked by the owner.

## Results

Model `Papers.tla` sha256 `3d258cad90ba`, commit `54bb43a`. Run 22 Dec 2026 with 3
owner edits, link changes, asks or enricher writes; 2 mark presses; 1 new arXiv version;
1 crash; and 1 link. Times are UTC.

| Case | Outcome | States | Start | Finish | Seconds |
|---|---|---|---|---|---|
| Designed, every rule (`NoQuietReplace` conditional on #503) | pass | 3,167,126 | 11:35:31 | 11:44:09 | 518 |
| History without authors | HistoryKept violated | 34 | 11:44:09 | 11:44:10 | 1 |
| History without links | HistoryKept violated | 30 | 11:44:10 | 11:44:11 | 1 |
| Mark writes back metadata read earlier | MarkLosesNothing violated | 570 | 11:44:12 | 11:44:13 | 1 |
| Marking again extracts again | ExtractWhenAsked violated | 154 | 11:44:13 | 11:44:14 | 1 |
| A stale edit form writes back its row | StaysPaper violated | 471 | 11:44:14 | 11:44:15 | 1 |
| Extraction overwrites typed details | NoQuietReplace violated | 1,158 | 11:44:15 | 11:44:16 | 1 |
| Extraction checks "unchanged since asked" instead | NoQuietReplace violated | 1,429 | 11:44:17 | 11:44:18 | 1 |
| An ask replaces typed details without a yes | NoQuietReplace violated | 6,624 | 11:44:18 | 11:44:20 | 2 |
| The typed check uses what was read while preparing | NoQuietReplace violated | 5,978 | 11:44:20 | 11:44:21 | 1 |
| A re-sync writes details, as today (#502) | ResyncChangesNothing violated | 425 | 11:44:21 | 11:44:23 | 2 |
| A re-sync overwrites typed details, as today (#502) | NoQuietReplace violated | 570 | 11:44:23 | 11:44:24 | 1 |
| The extraction request is held in memory | ExtractionsRun violated | 44,710 | 11:44:24 | 11:44:28 | 4 |
| The request is marked done in a later step | AtMostOnce violated | 150,009 | 11:44:28 | 11:44:32 | 4 |
| An import fills in a link stub | OneSource violated | 245 | 11:44:32 | 11:44:34 | 2 |
| The enricher writes back the whole metadata it read | NoQuietReplace violated | 1,002 | 11:44:34 | 11:44:35 | 1 |
| The enricher writes back the metadata without the paper flag | StaysPaper violated | 319 | 11:44:35 | 11:44:36 | 1 |
| Reach: owner edits between extraction read and write | violated, so it happens | 1,016 | 11:44:36 | 11:44:38 | 2 |
| Reach: title typed, then marked | violated, so it happens | 65 | 11:44:38 | 11:44:39 | 1 |
| Reach: an ask while the mark's extraction runs | violated, so it happens | 232 | 11:44:39 | 11:44:40 | 1 |
| Reach: the PDF holds no details | violated, so it happens | 208 | 11:44:40 | 11:44:41 | 1 |
| Reach: an author change in history | violated, so it happens | 30 | 11:44:41 | 11:44:42 | 1 |
| Reach: a link change in history | violated, so it happens | 30 | 11:44:42 | 11:44:44 | 2 |
| Reach: a confirmed ask replaces a typed value | violated, so it happens | 5,378 | 11:44:44 | 11:44:45 | 1 |
| Reach: a crash before an extraction wrote, and it still ran | violated, so it happens | 4,966 | 11:44:45 | 11:44:47 | 2 |
| Reach: owner edits between sync read and write | violated, so it happens | 355 | 11:44:47 | 11:44:48 | 1 |

Larger runs (4 edits, or 2 links and 2 arXiv versions) did not finish in minutes, so the
constants stay at these.

A violated case stops at its first trace, so its state count varies from run to run.

What the failing cases show:

- **history-without-authors, history-without-links:** the first change to the authors or
  links leaves the old value nowhere. Today's trigger saves neither.
- **mark-writes-back-metadata:** a mark reads the metadata, the enricher changes it, and
  the mark writes the old metadata back.
- **mark-again-extracts-again:** marking a paper again asks for an extraction nobody asked for.
- **stale-edit-form:** the owner opens the edit form, marks the item, then saves the form;
  the form writes back the metadata without the flag, and the item is no longer a paper.
- **extraction-overwrites-typed:** the owner types a title, marks the item, and the mark's
  extraction replaces the title with the PDF's.
- **extraction-since-asked:** the same trace. The title was typed before the mark, so it is
  unchanged since the extraction was asked. Checking "unchanged since asked" is not enough.
- **ask-without-confirming:** the owner types, asks again, says no, and the extraction
  replaces the typed value anyway.
- **check-on-what-was-read:** an extraction reads the item, the owner edits it, and the
  write's check sees the old value.
- **resync-writes-details, resync-overwrites-typed:** today's code. A re-sync changes the
  details, and writes arXiv's title over one the owner corrected (#502).
- **request-in-memory:** a crash after a mark loses its extraction request, and the paper
  is never extracted.
- **done-in-a-later-step:** an extraction writes, a crash comes before its request is
  marked done, and it runs again after the restart.
- **enricher-writes-whole-blob:** the enricher reads the metadata, the owner marks the
  item and types an identifier, and the enricher writes the old metadata back over it.
  As built, the enricher sets only its own keys in one write, so this can't happen.
- **enricher-drops-the-flag:** the enricher reads the metadata, the owner marks the item,
  and the enricher writes the old metadata back without the flag. The item is no longer a
  paper. The same switch stops it.
- **import-fills-a-stub:** a stub merged into an imported item gives the paper a second
  item holding it, with a source of its own.

## For the owner to decide

Nothing is open in this model now. One mechanism waits on an issue:

- **#503: how LeStash records that the owner typed a detail.** `ExtractKeepsTyped` and
  `NoQuietReplace` depend on it, and so does how the app asks before replacing.
  The design run's pass of `NoQuietReplace` is conditional on #503.

## Decisions

The owner's decisions on papers are in the
[mechanism's Decisions](../../behaviours/papers-mechanism.md#decisions). Those this model
depends on:

- 6 Dec 2026: the details are versioned with the item, and the latest update wins.
- 6 Dec 2026: authors are People (alternative A); history is extended for them.
- 6 Dec 2026: a paper has exactly one source.
- 7 Dec 2026: external links are stubs, and history saves authors and links ("that's
  really clear… we now need to update the ontology first").

Model review round 1, 13 Dec 2026. The owner said each in session; each link is a
comment that quotes those words from the session, not a comment the owner posted.

- **r1.4b, is an arXiv sync an extraction?** "First time but not resync."
  Quoted from session [on #502](https://github.com/thompsonson/lestash/issues/502#issuecomment-7679637539).
  The first import fills the details; a re-sync changes none. `ResyncKeepsDetails` is the
  design, and today's code is its FALSE case.
- **r1.4a, the record that the owner typed a detail:** "A UI/UX review and design is
  needed for updating the metadata." Quoted from session
  [on #503](https://github.com/thompsonson/lestash/issues/503#issuecomment-7689791282).
  No mechanism is chosen here; results that need it say "conditional on #503".
- **#476, stubs:** "This seems good, let's try this out and see if it works."
  Quoted from session [on #476](https://github.com/thompsonson/lestash/issues/476#issuecomment-7679688860).
  A paper's own address stays its `url`; only other links are stubs; no import fills one in.

Model review round 2, 14 Dec 2026. The owner approved both proposals in session: "Yes
please go ahead". No comment quotes those words, so this line is their only record.

- **r2.1, the enricher after a mark:** a code fact, not a decision. It runs after a mark,
  and as built writes only its own keys in one write. Modelled as `EnrichOwnKeys`.
- **r2.5:** the #503 decision now links to the comment that quotes the owner's words.
  `NoQuietReplace` stays conditional on #503.

Settled by existing docs, not by an owner's decision in this round:

- **r1.2, a stale edit form:** R-2.3 says marking loses nothing, so a form must not write
  back a flag or fields the owner didn't change. Modelled as `EditWritesChanged`.
- **r1.3, a lost extraction:** R-3.6 says extraction runs when the item becomes a paper,
  so the request must survive a crash, and run at most once. Modelled as
  `DurableRequest` and `DoneInSameWrite`.
- **Asking again replaces typed details only after asking:** the paper's actions in
  `docs/ux-object-model-design.md`, "asks before replacing what you typed". Modelled as
  `AskConfirms`.
