# Papers: a checked model

A model of [papers](../../behaviours/papers.md), B-2, B-3 and B-4, and its
[mechanism](../../behaviours/papers-mechanism.md), as the
[ontology's Papers section](../../content-and-activity-ontology-design.md#papers-7-dec-2026-planned)
plans it. Issue #499.

## Files

- `Papers.tla`: one item that is, or becomes, a paper; its details, external links and
  history; the owner, extraction and the arXiv sync that write them.
- `run.sh`: every case, with TLC 2.19 (the same jar as `docs/models/youtube-comments/`).
  `bash run.sh` prints the model's sha256 and commit, then each case with its start,
  finish and seconds. `TRACE=1` prints the trace of each violated case.

## What is modelled

- **The item:** its source is a PDF (a folder or a share) or arXiv; TLC runs both.
  - An arXiv item is a paper from its import (B-1).
  - A PDF item becomes a paper when the owner marks it, from its page or the share screen.
  - The flag is in the item's metadata; the kind rule reads it first, as the ontology says.
- **Details** are three fields, each a value that records who wrote it:
  - `row`: the title, author text, year and identifiers, in the items row and its metadata;
  - `authors`: the People in `item_agents`, in order; any add, remove or reorder is a new value;
  - `links`: the external links, each a stub linked `alternate_of`.
- **The owner** edits any detail, adds a link with or without its identifier in one write
  (R-3.7), removes a link, and asks for the details to be extracted again.
  - Before a mark, only the title is editable, as in today's edit form.
- **Marking** asks for one extraction.
- **Extraction** reads the PDF's document details (title and author), then writes.
  - The PDF may hold either, both or neither (R-3.3).
  - Between the read and the write the owner can edit, as #401's rule leaves a gap.
  - Several extractions can be running: the mark's, and the owner's asks.
- **The arXiv sync** reads arXiv and the held paper, then writes, as `_held_paper` and the
  upsert do today. arXiv can publish a new version between syncs.
- **History** keeps a field's old value when it changes, if the trigger saves that field.
- **Writes are atomic.** Every write is one transaction.

### Switches

Each is TRUE in the design run. Each FALSE case shows the rule it breaks.

- `HistoryAgents`: each `item_history` row saves the authors (`agents_old`).
- `HistoryLinks`: each `item_history` row saves the external links (`links_old`).
- `MarkInOneWrite`: the flag is set inside one write. FALSE: the metadata is read first
  and written back with the flag, as a read-modify-write.
- `MarkOnce`: marking an item already a paper does nothing. FALSE: it asks another extraction.
- `ExtractKeepsTyped`: an extraction writes no field whose current value the owner typed.
- `SyncKeepsTyped`: an arXiv sync writes no field whose current value the owner typed.
- `CheckInWrite`: those checks read the item inside the write. FALSE: they use what the
  writer read while preparing.
- `StubsStayStubs`: no import fills in a paper's external link stub (#476).

Two more constants are FALSE in the design run:

- `ExtractSinceAsked`: an alternative to `ExtractKeepsTyped`. An extraction writes a
  field only if it is unchanged since the extraction was asked.
- `AskReplacesTyped`: when the owner asks for extraction after typing a value, the
  extraction may replace it. This is an owner's choice; see below.

### Rules checked

| Rule | Model |
|---|---|
| R-2.3 marking loses nothing | `MarkLosesNothing`, `HistoryNeverShrinks` |
| R-3.4 every change is a new version; the latest is current | `Versioned`, `HistoryKept` |
| R-3.5 an author correction shows before and after | `HistoryKept` |
| R-3.10 author adds, removals and reorders are versioned | `HistoryKept`, `Versioned` |
| R-3.6 extraction runs on becoming a paper, again only when asked | `ExtractWhenAsked`, `ExtractionsFinish` |
| R-3.6 never quietly replaces a detail the owner typed | `NoQuietReplace` |
| R-3.6, read strictly: no extraction or sync replaces a typed detail | `TypedNeverExtracted` |
| R-3.1, R-3.3 extraction fills what it found, else the item keeps its details | `FillsWhatItFound` |
| R-4.3 a paper has exactly one source; stubs are not sources | `OneSource` |

- **Quiet** means a LeStash write replaced a value the owner typed, and the write was not
  an extraction the owner asked for after typing it. A mark's own extraction is never asked.
- **"Latest is current"** holds because each write is atomic and saves what it replaced.

### Not modelled

- B-1, an arXiv import is a paper: a rule on import, with no state the others need.
- B-5, PDF versions and copies: built in #473 and #485, and checked there. No rule here
  depends on them.
- Which author is principal (R-3.9) and a paper with no identifier (R-3.8): no state.
- Owner edits are taken as atomic, without a stale form: the latest update wins, and
  history keeps what it replaced.
- Re-extraction of an arXiv paper: extraction here reads the PDF only.
- The arXiv paper's own address as a stub, the proposed backfill: open on #476.
- Fields are coarse: the title, year and identifiers are one field. A finer split gives the
  same results field by field.
- Unmarking: parked by the owner.

## Results

Model `Papers.tla` sha256 `347521426791`, commit `b51207b5`. Run 13 Dec 2026 with 3
owner edits or asks, 2 mark presses, 1 new arXiv version and 1 link. Times are UTC.

| Case | Outcome | States | Start | Finish | Seconds |
|---|---|---|---|---|---|
| Designed, every rule, strict reading too | pass | 83,993 | 19:56:57 | 19:57:06 | 9 |
| History without authors | HistoryKept violated | 50 | 19:57:06 | 19:57:07 | 1 |
| History without links | HistoryKept violated | 75 | 19:57:07 | 19:57:08 | 1 |
| Mark writes back metadata read earlier | MarkLosesNothing violated | 548 | 19:57:08 | 19:57:09 | 1 |
| Marking again extracts again | ExtractWhenAsked violated | 255 | 19:57:09 | 19:57:10 | 1 |
| Extraction overwrites typed details | NoQuietReplace violated | 784 | 19:57:10 | 19:57:11 | 1 |
| Extraction checks "unchanged since asked" instead | NoQuietReplace violated | 1,076 | 19:57:11 | 19:57:11 | 0 |
| Sync overwrites typed details, as today | NoQuietReplace violated | 525 | 19:57:11 | 19:57:12 | 1 |
| Checks use what was read while preparing | NoQuietReplace violated | 810 | 19:57:12 | 19:57:13 | 1 |
| An import fills in a link stub | OneSource violated | 318 | 19:57:13 | 19:57:14 | 1 |
| Ask replaces typed, every rule but the strict one | pass | 90,243 | 19:57:14 | 19:57:23 | 9 |
| Ask replaces typed, strict reading | TypedNeverExtracted violated | 2,156 | 19:57:23 | 19:57:24 | 1 |
| Reach: owner edits between extraction read and write | violated, so it happens | 765 | 19:57:24 | 19:57:25 | 1 |
| Reach: owner edits between sync read and write | violated, so it happens | 508 | 19:57:25 | 19:57:26 | 1 |
| Reach: title typed, then marked | violated, so it happens | 326 | 19:57:26 | 19:57:27 | 1 |
| Reach: an ask while the mark's extraction runs | violated, so it happens | 254 | 19:57:27 | 19:57:28 | 1 |
| Reach: the PDF holds no details | violated, so it happens | 283 | 19:57:28 | 19:57:29 | 1 |
| Reach: an author change in history | violated, so it happens | 50 | 19:57:29 | 19:57:29 | 0 |
| Reach: a link change in history | violated, so it happens | 86 | 19:57:29 | 19:57:30 | 1 |
| Reach: a sync changes an untyped detail | violated, so it happens | 648 | 19:57:30 | 19:57:31 | 1 |

Larger runs (4 edits or asks, or 2 links and 2 arXiv versions) did not finish in
minutes, so the constants stay at these.

A violated case stops at its first trace, so its state count varies from run to run.

What the failing cases show:

- **history-without-authors, history-without-links:** the first change to the authors or
  links leaves the old value nowhere. Today's trigger saves neither.
- **mark-writes-back-metadata:** a mark reads the metadata, the owner edits it, and the mark
  writes the old metadata back.
- **mark-again-extracts-again:** marking a paper again asks for an extraction nobody asked for.
- **extraction-overwrites-typed:** the owner types a title, marks the item, and the mark's
  extraction replaces the title with the PDF's.
- **extraction-since-asked:** the same trace. The title was typed before the mark, so it is
  unchanged since the extraction was asked. Checking "unchanged since asked" is not enough.
- **sync-overwrites-typed:** the owner corrects an arXiv paper's title; the next sync
  writes arXiv's back. Today's code does this: see below.
- **check-on-what-was-read:** a sync or extraction reads the item, the owner edits it, and
  the write's check sees the old value.
- **import-fills-a-stub:** a stub merged into an imported item gives the paper a second
  item holding it, with a source of its own.
- **ask-replaces-typed-strict:** the owner types, then asks; the extraction replaces the
  typed value. It passes `NoQuietReplace`, and fails the strict reading.

## For the owner to decide

1. **Does the owner's ask for extraction replace details they typed?**
   - The model passes R-3.6 either way, as read: the owner asked, so it is not quiet.
   - `AskReplacesTyped = FALSE`: extraction never touches a typed detail; to get the
     PDF's value back, the owner types it.
   - `AskReplacesTyped = TRUE`: asking restores the PDF's values over what was typed.
2. **Is an arXiv sync an extraction, under R-3.6?**
   - Today every sync re-reads every saved arXiv paper, and the upsert writes arXiv's title,
     author and metadata whenever they differ.
   - With `SyncKeepsTyped`, a sync keeps what the owner typed, and still changes details
     the owner never typed when arXiv publishes a new version (`reach-sync-changes-details`).
   - If a sync counts as extraction, it must not change details at all once the paper is
     held, since "again only when the owner asks".
3. **How does LeStash know a detail was typed by the owner?** `ExtractKeepsTyped` and
   `SyncKeepsTyped` need it per field. The docs name no record of it. `item_history`
   marks a row `user-edit`, but a history row is the old value, not who wrote the current one.
4. **Is a paper's external link stub ever filled in by an import?** #476 is open. The
   ontology's general rule fills stubs in; with it, R-4.3 fails (`import-fills-a-stub`).

No decision is recorded here yet. The owner's decisions on papers are in the
[mechanism's Decisions](../../behaviours/papers-mechanism.md#decisions); those this
model depends on:

- 6 Dec 2026: the details are versioned with the item, and the latest update wins.
- 6 Dec 2026: authors are People (alternative A); history is extended for them.
- 6 Dec 2026: a paper has exactly one source.
- 7 Dec 2026: external links are stubs, and history saves authors and links ("that's
  really clear… we now need to update the ontology first").
