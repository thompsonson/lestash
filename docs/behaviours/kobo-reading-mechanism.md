# Reading on the Kobo: mechanism

How LeStash does [the behaviours](kobo-reading.md) today, where that breaks them, and the
alternatives for each fix. **No alternative is chosen here:** the owner chooses, and the
choice is recorded under its section. A change to state is modelled before any code
(see the [README](README.md), step 4); for the Kobo plug-in the owner chose tests
instead (Decisions below).

As read on 6 Dec 2026, at `origin/main` 0ae7321, with the Kobo units in `deploy/`.

## A plug-in, step by step

The udev rule `deploy/99-lestash-kobo.rules` starts `lestash-kobo.service` when the
Kobo's storage appears. Its steps run in order:

| # | Step | Reads | Changes |
|---|---|---|---|
| 1 | Mount the Kobo read-only | | |
| 2 | `kobo snapshot`: copy the Kobo into the snapshot store | the Kobo | the store |
| 3 | Start the sync, **without waiting** (`--no-block`) | | |
| 4 | Unmount | | |
| 5 | `kobo write-collections --mount`: write the shown collections | the newest snapshot's database; LeStash's links | the Kobo's database |
| 6 | `kobo copy-files --mount`: copy each paper asked for | LeStash's links and copy records | files in `LeStash/` on the Kobo |
| 7 | `kobo eject` | | the Kobo imports new files and saves its database |

The sync, `lestash-kobo-sync@.service`, runs beside steps 4 to 7:

| # | Step | Changes |
|---|---|---|
| S1 | `sources sync kobo`: import the snapshot as books; then link copies (`link_copies`) | `kobo` items; `alternate_of` links |
| S2 | `kobo extract-notes`: read each new annotated state | notes, `annotated` activities |
| S3 | `kobo push-jelu --apply`: send reading status; its failure is ignored | Jelu |

### As built after #471

The decisions below changed the plug-in to run its steps one after another:

| # | Step |
|---|---|
| 1–2 | Mount read-only; snapshot |
| 3 | Unmount |
| 4 | Wait for `lestash-kobo-sync@`: `sources sync kobo` (import, link copies by copy record or bytes), then `kobo annotated` (each annotated state becomes the paper's next PDF version) |
| 5 | Start `lestash-kobo-jelu@` without waiting: `kobo push-jelu --apply` |
| 6 | `kobo write-collections --mount` |
| 7 | `kobo copy-files --mount`: never a second copy of an item copied and not taken off |
| 8 | `kobo eject` |

## Matching a copy to its paper

**As built in #473:** a Kobo file at a path LeStash copied to is matched to its paper by
the copy record (`item_places`: path, `copied_at`, not seen leave), whatever was drawn on
it; bytes match only files LeStash didn't copy. A copy put back unchanged is matched by
its record and its copied bytes. `copy-files` never copies an item it copied that hasn't
left. The bullets below are how it worked before #473, which caused the 6 December bugs.

- A book is linked `alternate_of` its paper when the book holds the paper's exact bytes
  (`link_copies`, `core/pdfs.py`).
- It compares the book's **first file version**: the bytes the first snapshot to see the
  file recorded. The docstring's reasoning: a copy's first version is the copied bytes, so
  the link survives notes drawn later.
- The copy record (`item_places`: path, SHA-256, `copied_at`) is not used for matching.
- `copy-files` treats a paper as on the Kobo when it is linked to a book still there, or
  when a file with its exact bytes is there.

## Notes

**As built in #473:** `kobo annotated` (`annotated.py`) replaces `notes.py`. Each
annotated state seen after the copy was made becomes the paper's next PDF version, with
an `annotated` activity on the paper; no state, no change, no version. No mark becomes
an item (R-2.8).

**As built in #491:**

- A state adds no version and no activity when its bytes equal the copy record's
  SHA-256 (the bytes LeStash copied to that path), or the paper's current PDF. It is
  still recorded as read.
- The glossary defines an annotated state as a copy's bytes "after the owner drew on
  it"; a copy still holding the copied bytes was never drawn on. R-2.4: "A plug-in
  where a copy's bytes did not change adds no version."
- So a second, clean copy of a paper never replaces the annotated PDF.
- Any other state is the next version, even when its bytes match an earlier version
  (R-2.3: the newest is the current PDF).

**Before #473:** the bullets below are how it worked; the existing mark items are still
to be removed.

- Each snapshot where a book's bytes changed is a new annotated state, kept as a version of
  the book's PDF (`notes.py`).
- Notes become children of the **book**. The `annotated` activity names the book's
  `alternate_of` paper, when it has one.
- States are read in order, and each note is matched across states, so a later state adds
  only new notes; an erased one is kept, marked.
- Today's notes break R-2.8 by design: each mark is a `pdf_annotation` item (321 on 9 books
  on 6 Dec 2026). The paper's own PDF never gets a new version; the annotated states are
  versions of the book's PDF, and the activity is recorded on the book.

## Copying

**As built in #473:** a copy LeStash made that hasn't left the Kobo is never copied
again, whatever was drawn on it. A copy you removed goes back only when you request it
(R-1.5).

- A copy goes to `LeStash/<title>.pdf`, named from the paper's title. If that name is
  taken by other bytes, the name gets the hash's start: `<title> (d1ea5a8e).pdf`.
- A file on the Kobo is never overwritten or deleted. A copy counts once its SHA-256 is
  read back and matches.

## Collections

- A collection lists only books LeStash has linked to its papers (`kobo_books`).
- The write uses the newest snapshot's database, and refuses when that database looks
  stale: the Kobo holds files it doesn't list.
- A book changed after the database's newest reading time counts as stale only when it
  also changed after the database file did (#492). The Kobo sets the reading time when a
  book is opened, so a long pen session ends after it.
- The Kobo imports a new file only on eject, so a book copied at step 6 has no entry in
  its database until then.

## Paper details

- The Kobo lists a PDF by the title and author inside the file, and keeps them by file
  path.
- LeStash writes nothing into a copy: Gray's PDF still says "Microsoft Word -
  TheTransactionConcept.doc", by "gray".
- An item has a title and an `author` field, but `pdf add` fills neither from the paper,
  and leaves `url` empty, so there is no external link.

## Jelu

- `push-jelu` sends "reading" and "finished", moving a status only forward.
- It sends only books: a title with an ISBN, one already in Jelu, or one asked for by item
  id. A paper has no ISBN, so it is left out unless it is already in Jelu.
- Its failure is ignored, so the import and the notes complete (S3 runs last).

## Status

- A collection's status counts on the Kobo, list changes, to copy and copied (#468, PR
  #470). A paper's own status is `ItemPlace.text()`.

## Where it breaks the behaviours

### 1. An annotated copy is lost and copied again (breaks R-1.3, R-1.6, R-2.2, R-2.5)

What happened on 6 Dec 2026 (times UTC):

1. **06:04**, plug-in 1. Step 2 snapshots the Kobo: no Saga copy there yet. Step 6 copies
   the three papers. Step 7 ejects; the Kobo imports them.
2. The owner reads Gray to the end, drawing 110 notes, and draws 5 on Garcia-Molina 1983.
3. **07:08**, plug-in 2. Step 2's snapshot is the first to see the three files. Its first
   version of Gray and of Garcia-Molina 1983 is already annotated, so the bytes differ from
   the copies. Only Sagas, not drawn on, matches.
4. Steps 5 and 6 run before S1 has linked even Sagas (bug 2). Step 6 finds no linked book,
   and no file with the copied bytes, for Gray and Garcia-Molina 1983. It copies both
   again, to `… (d1ea5a8e).pdf` and `… (80f08490).pdf`.
5. S2 reads the notes onto the two unlinked books, 114552 and 114553, not the papers.

The cause: matching assumes LeStash sees a copy on the Kobo before the owner draws on it.
A copy made after the snapshot, and drawn on before the next one, is never seen unchanged.

### 2. The collection is written before the import that links its books (breaks R-1.1)

Step 3 starts the sync without waiting, so steps 5 and 6 run on links from the plug-in
before. On 6 Dec, step 5 wrote "Saga reading set" with 0 books at 07:08:56; S1 linked
Sagas at 07:09:01.

## Alternatives

### Matching a copy to its paper

- **A. Match by the copy record.** LeStash records the path and bytes of each copy it
  makes. The first book seen at that path is that paper's copy, whatever its bytes.
  - For: works however soon the owner draws; uses what LeStash already records.
  - Against: a file the owner moves or renames on the Kobo is a new book; to look at.
- **B. Snapshot again after copying, before the eject.** LeStash sees each copy unchanged,
  so byte matching works as designed.
  - For: no change to matching.
  - Against: the Kobo hasn't imported the file yet, so the second snapshot shows a file
    with no book entry; and a copy changed by B-3's details needs the same care.
- **C. Match by content.** Compare the text, which notes don't change.
  - For: survives renames.
  - Against: inexact; two versions of a paper look alike.
- The owner, 6 Dec 2026, asked to settle what a paper is first; matching follows from
  [Papers, B-5](papers.md#b-5--a-paper-knows-its-pdf-versions-and-its-copies).

### The order of a plug-in

- **A. Wait for the import before writing.** Step 3 runs S1 to the end before steps 5
  and 6; S2 and S3 can still run after.
  - For: steps 5 and 6 see this plug-in's links.
  - Against: the Kobo stays connected longer; a slow import delays the eject.
- **B. Also list a copy in its collection the moment it is copied.** The Kobo names a
  book by its path, which LeStash chooses, so step 5 could list a copy made in step 6.
  - For: one plug-in (R-1.1).
  - Against: the database has no entry for the file until the eject; the stale check
    refuses such a write today, and what the Kobo does with the entry is unknown.
- **C. Keep two plug-ins, and say so.** The status line says "copied, imported when you
  eject", then the collection fills at the next plug-in.
  - For: no change to the Kobo's database rules.
  - Against: R-1.1 becomes two plug-ins.

### Paper details

- **A. LeStash writes its details into each copy it makes,** and records the copy's
  bytes, so matching (A) still finds it.
  - For: the Kobo reads the PDF's own fields.
  - Against: a copy already on the Kobo keeps its old details unless copied again under a
    new path (B-3, open).
- **B. LeStash writes the details into the Kobo's database** at the collection write.
  - For: no change to the file.
  - Against: the Kobo may replace them from the file when it re-reads it.

### Duplicates already on the Kobo

LeStash never deletes a file on the Kobo (R-1.2). The two duplicates of 6 Dec are the
owner's to remove; once matching is fixed, LeStash must not copy them back (R-1.5).

### Papers and Jelu

- **A. Send every paper the owner reads,** creating it in Jelu by title and author.
- **B. Send only papers already in Jelu,** as now.

## Decisions

Recorded here as the owner makes them, with the owner's words.

- 6 Dec 2026, in session: who owns what, and Jelu updated at sync only. See
  [Who owns what](kobo-reading.md#who-owns-what) and [B-4](kobo-reading.md#b-4--reading-status-reaches-jelu-when-jelu-is-up).
- 6 Dec 2026, in session, on the order of a plug-in: "The book should be copied before a
  collection, and I think so at least, and that's why I say I want to analyse it, just in
  case that creates another issue elsewhere."
- 6 Dec 2026, in session: two plug-ins for now (alternative C): "let's just go with 2
  plugins for now. Raise an issue for us to investigate it". One plug-in (B) is
  investigated in #472. Bug 2 still needs a fix: without one, the second plug-in also
  writes the collection before its own links, so it takes a third.
- 6 Dec 2026, in session, on how notes are kept: the paper's PDF is the latest annotated
  version, with the clean original kept; single marks are not extracted, and the existing
  mark items are removed. See [B-2](kobo-reading.md#b-2--the-papers-pdf-is-the-latest-annotated-version).
- 6 Dec 2026, in session: matching by the copy record (alternative A under Matching) and
  waiting for the import before writing (alternative A under Order). With the plug-in's
  steps one after another, nothing left runs at once, so no formal model: the rules are
  checked by tests over sequences of plug-ins and drawing. The owner: "Go with your
  recommendation, document it and continue."
- 6 Dec 2026, in session, on review r4.1: if LeStash copied a file, only its copy record
  matches it to a paper; bytes match only files LeStash didn't copy. The owner: "Do it on
  bytes, decided."
- 6 Dec 2026, in session, on R-1.5: a request counts even before LeStash has seen the PDF
  leave. A request is kept until the next plug-in: it copies the PDF back if it is gone,
  and otherwise is done with. The owner: "a PDF that is removed from Kobo is allowed to
  be returned to Kobo when the user requests".
