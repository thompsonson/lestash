# Reading on the Kobo

**Status:** proposed, for the owner's review. Every behaviour is `evolving` until the
owner settles it.

## Problem

The owner reads papers on a Kobo and draws notes on them with its pen. LeStash holds the
papers and is where the owner finds and thinks with what they read. Jelu is where reading
status is tracked.

Today a paper sent to the Kobo can take two plug-ins to appear in its collection. Once
the owner draws on a copy, LeStash can lose track of it: the notes land on a stray book
entry rather than on the paper, and LeStash copies the paper to the Kobo a second time. The
Kobo shows file names and missing authors, not the paper's details. Reading status reaches
Jelu only for books with an ISBN, and not at all while Jelu is down.

It matters because notes are the owner's thinking about a paper. Notes that don't reach the
paper are as good as lost, and duplicates on the Kobo split the notes across copies.

## Who owns what

Decided by the owner, 6 Dec 2026, in session.

| Data | Owner | LeStash's part |
|---|---|---|
| A paper's details: title, principal author, published link | LeStash | holds and edits them |
| Annotations | the Kobo | keeps every annotated state it receives |
| Reading status | the Kobo | passes it on to Jelu |
| Reading status, tracked | Jelu, when it is available | none: it does not store it |

The owner's words on the details: "maybe the metadata we don't treat as a Kobo or
anything. It's something we do in Listash."

## Terms

- **Paper:** an item in LeStash holding a PDF the owner reads.
- **Copy:** a paper's PDF as LeStash put it on the Kobo.
- **Book:** the Kobo's entry for a file in its library; in LeStash, a `kobo` item.
- **Annotated state:** the bytes of a copy at one snapshot, after the owner drew on it.
- **Note:** one annotation read from an annotated state.
- **Plug-in:** the owner connects the Kobo; LeStash works on it, then ejects it.
- **Eject:** the Kobo leaves USB mode, saves its own database and imports new files.
- **Sync:** LeStash's import of one plug-in's snapshot, its notes and its Jelu update.
- **Shown collection:** a LeStash collection the owner has switched on for the Kobo.

## Behaviours

### B-1 — A paper asked for reaches the Kobo, once

- **Observed behaviour:** a paper in a shown collection, or sent on its own, is on the
  Kobo after a plug-in, and in its collection there. LeStash puts it there once. After the
  owner draws on it, LeStash still knows it is there and doesn't copy it again.
- **Done when:** after a plug-in and eject, the Kobo lists the paper in its collection, and
  holds exactly one copy of it, whatever the owner drew on it.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Copying](kobo-reading-mechanism.md#copying) and
  [Collections](kobo-reading-mechanism.md#collections).
- **Rules:**
  - R-1.1 (example): The owner shows "Saga reading set", with three papers, and plugs the
    Kobo in. After the eject, the Kobo lists the three papers in "Saga reading set".
  - R-1.2 (safety): LeStash never overwrites or deletes a file on the Kobo.
  - R-1.3 (safety): While a copy of a paper is on the Kobo, LeStash makes no other copy of
    it, whatever the owner drew on it.
  - R-1.4 (liveness): A paper asked for, with a PDF, is eventually on the Kobo, unless the
    owner took its copy off.
  - R-1.5 (safety): A copy the owner took off the Kobo is not put back until the owner asks
    for it again.
  - R-1.6 (example, negative): The owner draws on the Gray copy and plugs in. LeStash does
    not copy Gray again. (Broken on 6 Dec 2026: it made "… (d1ea5a8e).pdf".)
- **Open:**
  - R-1.1 asks for one plug-in. Today it takes two, as the Kobo only imports a new file on
    eject. Is one plug-in required, or is two acceptable if LeStash says so (B-5)?

### B-2 — Notes reach the paper

- **Observed behaviour:** the notes the owner draws on a copy show on the paper in
  LeStash, after the plug-in that follows. Each annotated state adds the notes new in it; a
  note the owner erased stays, marked erased.
- **Done when:** the paper's page in LeStash lists every note drawn on its copy, and opens
  the annotated PDF.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Matching a copy to its paper](kobo-reading-mechanism.md#matching-a-copy-to-its-paper)
  and [Notes](kobo-reading-mechanism.md#notes).
- **Rules:**
  - R-2.1 (safety): LeStash never loses an annotated state it has received.
  - R-2.2 (liveness): Every annotated state of a copy reaches its paper, including one
    drawn before LeStash first saw the copy on the Kobo.
  - R-2.3 (invariant): Every note belongs to exactly one paper, and is listed once however
    many annotated states hold it.
  - R-2.4 (example): The owner finishes Gray 1981 with 110 notes and plugs in. The paper
    "The Transaction Concept: Virtues and Limitations" lists the 110 notes. (Broken on 6 Dec
    2026: they went to a stray book entry.)
  - R-2.5 (example): The owner erases a note and plugs in. The paper still lists it, marked
    erased.

### B-3 — The Kobo shows the paper's details

- **Observed behaviour:** the owner sets a paper's title, principal author and published
  link in LeStash. The Kobo lists the paper by that title and author.
- **Done when:** the Kobo's library shows each paper by its LeStash title and principal
  author; the paper's page in LeStash shows its own PDF and its published link.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Paper details](kobo-reading-mechanism.md#paper-details).
- **Rules:**
  - R-3.1 (example): The Kobo lists Gray's paper as "The Transaction Concept: Virtues and
    Limitations", by Gray, not "Microsoft Word - TheTransactionConcept.doc", by "gray".
  - R-3.2 (example): A paper added as "2022_JAAMAS (1)" and renamed in LeStash to
    "Accountability in Multi-Agent Organizations" shows under that name on the Kobo.
  - R-3.3 (invariant): A copy carrying LeStash's details is still known as its paper's
    copy (B-1, B-2).
- **Open:**
  - A copy already on the Kobo with old details: does it keep them, or get the new ones?
    The Kobo keeps a book's details by file path, and LeStash never overwrites a file.

### B-4 — Reading status reaches Jelu, when Jelu is up

- **Observed behaviour:** at each sync, if Jelu is reachable, the reading status the Kobo
  holds (reading, finished) is sent to Jelu. If Jelu isn't reachable, that sync sends
  nothing, and the import and the notes still complete.
- **Done when:** after a sync with Jelu up, Jelu shows the status the Kobo shows.
- **Settled in:** the owner, 6 Dec 2026, in session: "For now I suggest we just update at
  sync, if available great otherwise it is lost. There is no need to 'poll' for Jelu."
- **Mechanism lives in:** [mechanism, Jelu](kobo-reading-mechanism.md#jelu).
- **Rules:**
  - R-4.1 (example): The owner finishes Gray 1981 and plugs in with Jelu up. Jelu shows it
    finished.
  - R-4.2 (example, negative): Jelu is down at a sync. Nothing is sent; the notes still
    reach the paper.
  - R-4.3 (safety): A status only moves forward in Jelu: unread, reading, finished.
  - R-4.4 (safety): Jelu being down never stops the import or the notes.
- **Accepted violation:** a status change seen while Jelu is down is not sent later. It
  goes at the next sync with Jelu up, if the Kobo still shows it. The owner: "if available
  great otherwise it is lost."
- **Open:**
  - Papers have no ISBN. Today only a book with an ISBN, or one already in Jelu, is sent.
    Should every paper the owner reads go to Jelu?

### B-5 — The owner can see where each paper stands

- **Observed behaviour:** for each paper, and for each shown collection, LeStash says
  where it stands on the Kobo: to copy, copied and waiting for the Kobo to import it, or on
  the Kobo.
- **Done when:** the collection's page and the paper's page say so, in the words below.
- **Settled in:** the status line, the owner, 6 Dec 2026, approving #468's wording.
- **Mechanism lives in:** [mechanism, Status](kobo-reading-mechanism.md#status).
- **Rules:**
  - R-5.1 (experience): A shown collection reads "N on the Kobo", then any of "N to change
    on the Kobo's list", "N to copy at the next plug-in", "N copied, imported when you
    eject".
  - R-5.2 (experience): An annotated copy is never shown as "to copy".
