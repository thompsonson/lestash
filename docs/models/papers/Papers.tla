------------------------------ MODULE Papers ------------------------------
(* One item that is, or becomes, a paper: its details, its external links, its
   history, and the writers that change them.
   docs/behaviours/papers.md, B-2, B-3 and B-4.

   The item came from a PDF folder or a share ("pdf"), or from arXiv ("arxiv").
   An arXiv item is a paper from its import (B-1). A PDF item becomes a paper when the
   owner marks it, from its page or the share screen; that asks for one extraction.

   Details are three fields:
     row      the title, author text, year and identifiers: the items row and its
              metadata, saved by the item_history trigger;
     authors  the People in item_agents, in order;
     links    the external links: stubs linked alternate_of.
   A value says who wrote it and when: the owner, an extraction, or the import.

   LeStash's writers prepare first, then write (#401): an extraction reads the PDF and
   the item, then writes; a sync reads arXiv and the held paper, then writes. The owner
   can edit in the gap. A write is atomic.

   Switches name the design choices; TRUE is the proposed design. *)
EXTENDS Naturals, FiniteSets

CONSTANTS MaxClock,          \* owner edits and asks in one run
          MaxMarks,          \* times the owner may press "Mark as a paper"
          MaxArxiv,          \* new versions arXiv may publish
          LinkIds,           \* external link stubs the owner can add
          HistoryAgents,     \* item_history saves the authors (agents_old)
          HistoryLinks,      \* item_history saves the external links (links_old)
          MarkInOneWrite,    \* the flag is set inside one write (else metadata read earlier is written back)
          MarkOnce,          \* marking a paper again does nothing (else it asks another extraction)
          ExtractKeepsTyped, \* an extraction writes no field whose value the owner typed
          ExtractSinceAsked, \* alternative: an extraction writes a field only if unchanged since it was asked
          AskReplacesTyped,  \* the owner's ask for extraction replaces values they typed before asking
          SyncKeepsTyped,    \* an arXiv sync writes no field whose value the owner typed
          CheckInWrite,      \* a writer's "owner typed" check reads the item inside its write
          StubsStayStubs     \* an import never fills in a paper's external link stub (#476)

Fields == {"row", "authors", "links"}
Extracted == {"row", "authors"}   \* the PDF's document details: title and author
Who == {"none", "import", "extract", "owner"}
V(w, n) == [by |-> w, n |-> n]
Ext == V("extract", 0)            \* what the PDF's details say; the PDF never changes them
NoSnap == V("unread", 0)          \* a two-step mark has read nothing yet
NoSync == [ver |-> 0, snap |-> [f \in Fields |-> V("none", 0)], on |-> FALSE]

VARIABLES
  src,      \* the item's source: "pdf" or "arxiv"
  isPaper,  \* KIND_SQL says paper: the owner's flag, or source arxiv
  val,      \* val[f]: the current value of each detail
  stubs,    \* external link stubs linked to the paper alternate_of
  filled,   \* stubs an import filled in: now held items with a source of their own
  hist,     \* <<field, value>> pairs saved in item_history
  shown,    \* ghost: every <<field, value>> that was ever current
  clock,    \* ghost time: owner edits and asks, so "asked after typed" can be told
  jobs,     \* extractions asked and not finished
  runs,     \* ghost: extractions asked
  became,   \* ghost: times the item became a paper by a mark
  asks,     \* ghost: re-extractions the owner asked for
  marks,    \* presses of "Mark as a paper"
  markSnap, \* the row a two-step mark read, or NoSnap
  axv,      \* arXiv's current version of the paper
  sync,     \* the arXiv sync in progress
  quiet,    \* ghost: owner-typed values a LeStash write replaced without the owner asking after typing them
  extracted,\* ghost: owner-typed values any extraction or sync replaced
  missed,   \* ghost: fields an extraction found, left with neither its value nor the owner's
  lastMark  \* ghost: what the last mark step changed besides the kind: TRUE if anything

vars == <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, became,
          asks, marks, markSnap, axv, sync, quiet, extracted, missed, lastMark>>

Values == {V(w, n) : w \in Who, n \in 0..(MaxClock + MaxArxiv)}

TypeOK ==
  /\ src \in {"pdf", "arxiv"}
  /\ isPaper \in BOOLEAN
  /\ val \in [Fields -> Values]
  /\ stubs \subseteq LinkIds /\ filled \subseteq stubs
  /\ clock \in 0..MaxClock
  /\ marks \in 0..MaxMarks
  /\ axv \in 0..MaxArxiv

Init ==
  /\ src \in {"pdf", "arxiv"}
  /\ isPaper = (src = "arxiv")
  \* a PDF's title is its file name; an arXiv paper's title and authors are arXiv's
  /\ val = [f \in Fields |-> IF f = "row" \/ (src = "arxiv" /\ f = "authors")
                              THEN V("import", 0) ELSE V("none", 0)]
  /\ stubs = {} /\ filled = {} /\ hist = {}
  /\ shown = {<<f, val[f]>> : f \in Fields}
  /\ clock = 0 /\ jobs = {} /\ runs = 0 /\ became = 0 /\ asks = 0 /\ marks = 0
  /\ markSnap = NoSnap /\ axv = 0 /\ sync = NoSync
  /\ quiet = {} /\ extracted = {} /\ missed = {} /\ lastMark = FALSE

\* ---- Writing details: every write goes through Write ----
Saved(f) == f = "row" \/ (f = "authors" /\ HistoryAgents) \/ (f = "links" /\ HistoryLinks)
Changed(new) == {f \in Fields : new[f] # val[f]}

\* new: the values after the write. asked: the write is an extraction the owner asked
\* for at time at. lestash: LeStash wrote it, not the owner.
WriteDetails(new, lestash, asked, at) ==
  LET ch == Changed(new)
      typedLost == {f \in ch : val[f].by = "owner"}
  IN
  /\ val' = new
  /\ hist' = hist \cup {<<f, val[f]>> : f \in {g \in ch : Saved(g)}}
  /\ shown' = shown \cup {<<f, new[f]>> : f \in Fields}
  /\ quiet' = IF lestash
                THEN quiet \cup {val[f] : f \in {g \in typedLost : ~(asked /\ at > val[g].n)}}
                ELSE quiet
  /\ extracted' = IF lestash THEN extracted \cup {val[f] : f \in typedLost} ELSE extracted

\* ---- The owner ----
Editable(f) == isPaper \/ f = "row"   \* before a mark, the edit form has the title

Edit(f) ==
  /\ clock < MaxClock /\ Editable(f)
  /\ clock' = clock + 1
  /\ WriteDetails([val EXCEPT ![f] = V("owner", clock + 1)], FALSE, FALSE, 0)
  /\ UNCHANGED <<src, isPaper, stubs, filled, jobs, runs, became, asks, marks, markSnap,
                 axv, sync, missed, lastMark>>

\* Adding a link, with or without its identifier (a DOI) in the same write (R-3.7)
AddLink(l, withId) ==
  /\ clock < MaxClock /\ isPaper /\ l \notin stubs
  /\ clock' = clock + 1
  /\ stubs' = stubs \cup {l}
  /\ WriteDetails([val EXCEPT !["links"] = V("owner", clock + 1),
                              !["row"] = IF withId THEN V("owner", clock + 1) ELSE @],
                  FALSE, FALSE, 0)
  /\ UNCHANGED <<src, isPaper, filled, jobs, runs, became, asks, marks, markSnap, axv,
                 sync, missed, lastMark>>

RemoveLink(l) ==
  /\ clock < MaxClock /\ l \in stubs
  /\ clock' = clock + 1
  /\ stubs' = stubs \ {l} /\ filled' = filled \ {l}
  /\ WriteDetails([val EXCEPT !["links"] = V("owner", clock + 1)], FALSE, FALSE, 0)
  /\ UNCHANGED <<src, isPaper, jobs, runs, became, asks, marks, markSnap, axv, sync,
                 missed, lastMark>>

NewJob(asked, at) == [id |-> runs + 1, asked |-> asked, at |-> at, base |-> val,
                      phase |-> "asked", snap |-> val, found |-> {}]

\* The owner asks for the details to be extracted again
Ask ==
  /\ clock < MaxClock /\ src = "pdf" /\ isPaper
  /\ clock' = clock + 1 /\ asks' = asks + 1 /\ runs' = runs + 1
  /\ jobs' = jobs \cup {NewJob(TRUE, clock + 1)}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, became, marks, markSnap,
                 axv, sync, quiet, extracted, missed, lastMark>>

\* ---- Marking as a paper: from the page, or on the share screen ----
CanMark == src = "pdf" /\ marks < MaxMarks /\ (~isPaper \/ ~MarkOnce)

\* A two-step mark reads the metadata first
MarkRead ==
  /\ ~MarkInOneWrite /\ CanMark /\ markSnap = NoSnap
  /\ markSnap' = val["row"]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, became,
                 asks, marks, axv, sync, quiet, extracted, missed, lastMark>>

Mark ==
  /\ CanMark
  /\ MarkInOneWrite \/ markSnap # NoSnap
  /\ LET row == IF MarkInOneWrite THEN val["row"] ELSE markSnap
         new == [val EXCEPT !["row"] = row]
     IN /\ WriteDetails(new, TRUE, FALSE, 0)
        /\ lastMark' = (new # val)
  /\ isPaper' = TRUE
  /\ marks' = marks + 1 /\ markSnap' = NoSnap
  /\ became' = IF isPaper THEN became ELSE became + 1
  /\ runs' = runs + 1 /\ jobs' = jobs \cup {NewJob(FALSE, 0)}
  /\ UNCHANGED <<src, stubs, filled, clock, asks, axv, sync, missed>>

\* ---- Extraction: read the PDF and the item, then write ----
ExtractRead(j) ==
  /\ j \in jobs /\ j.phase = "asked"
  /\ \E found \in SUBSET Extracted :   \* what the PDF's document details hold (R-3.3)
       jobs' = (jobs \ {j}) \cup {[j EXCEPT !.phase = "read", !.snap = val, !.found = found]}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, runs, became, asks,
                 marks, markSnap, axv, sync, quiet, extracted, missed, lastMark>>

\* The value a writer's "owner typed" check sees
Seen(snap, f) == IF CheckInWrite THEN val[f] ELSE snap[f]

ExtractWrites(j, f) ==
  /\ f \in j.found
  /\ ExtractKeepsTyped =>
       (Seen(j.snap, f).by # "owner"
        \/ (AskReplacesTyped /\ j.asked /\ j.at > Seen(j.snap, f).n))
  /\ ExtractSinceAsked => val[f] = j.base[f]

ExtractWrite(j) ==
  /\ j \in jobs /\ j.phase = "read"
  /\ LET new == [f \in Fields |-> IF ExtractWrites(j, f) THEN Ext ELSE val[f]]
     IN /\ WriteDetails(new, TRUE, j.asked, j.at)
        /\ missed' = missed \cup {f \in j.found : new[f] # Ext /\ new[f].by # "owner"}
  /\ jobs' = jobs \ {j}
  /\ UNCHANGED <<src, isPaper, stubs, filled, clock, runs, became, asks, marks, markSnap,
                 axv, sync, lastMark>>

\* ---- arXiv: a new version, and the sync that reads it ----
ArxivUpdate ==
  /\ src = "arxiv" /\ axv < MaxArxiv
  /\ axv' = axv + 1
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, became,
                 asks, marks, markSnap, sync, quiet, extracted, missed, lastMark>>

\* The sync reads arXiv and the held paper (_held_paper), then writes (the upsert)
SyncRead ==
  /\ src = "arxiv" /\ ~sync.on
  /\ sync' = [ver |-> axv, snap |-> val, on |-> TRUE]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, became,
                 asks, marks, markSnap, axv, quiet, extracted, missed, lastMark>>

SyncWrites(f) ==
  /\ f \in Extracted
  /\ SyncKeepsTyped => Seen(sync.snap, f).by # "owner"

SyncWrite ==
  /\ sync.on
  /\ WriteDetails([f \in Fields |-> IF SyncWrites(f) THEN V("import", sync.ver) ELSE val[f]],
                  TRUE, FALSE, 0)
  /\ sync' = NoSync
  /\ UNCHANGED <<src, isPaper, stubs, filled, clock, jobs, runs, became, asks, marks,
                 markSnap, axv, missed, lastMark>>

\* An import of a stub's identifier fills the stub in (the ontology's general rule)
FillStub(l) ==
  /\ ~StubsStayStubs /\ l \in stubs \ filled
  /\ filled' = filled \cup {l}
  /\ UNCHANGED <<src, isPaper, val, stubs, hist, shown, clock, jobs, runs, became, asks,
                 marks, markSnap, axv, sync, quiet, extracted, missed, lastMark>>

Next ==
  \/ \E f \in Fields : Edit(f)
  \/ \E l \in LinkIds, w \in BOOLEAN : AddLink(l, w)
  \/ \E l \in LinkIds : RemoveLink(l) \/ FillStub(l)
  \/ Ask \/ MarkRead \/ Mark
  \/ \E j \in jobs : ExtractRead(j) \/ ExtractWrite(j)
  \/ ArxivUpdate \/ SyncRead \/ SyncWrite

Spec == Init /\ [][Next]_vars
          /\ WF_vars(\E j \in jobs : ExtractRead(j) \/ ExtractWrite(j))

\* ---- Rules (docs/behaviours/papers.md) ----

\* R-2.3: marking an item as a paper loses none of its files, links, notes or history
MarkLosesNothing == ~lastMark
HistoryNeverShrinks == [][hist \subseteq hist']_vars

\* R-3.4, R-3.5, R-3.10: every change to a detail is a new version; the latest is
\* current, and every earlier value is in the history
Versioned == [][\A f \in Fields : val'[f] # val[f] => <<f, val[f]>> \in hist']_vars
HistoryKept == \A s \in shown : val[s[1]] = s[2] \/ s \in hist

\* R-3.6: extraction runs when the item becomes a paper, and again only when the owner asks
ExtractWhenAsked == runs = became + asks
ExtractionsFinish == (jobs # {}) ~> (jobs = {})

\* R-3.6: LeStash never quietly replaces a detail the owner typed: only an extraction the
\* owner asked for after typing it may replace it
NoQuietReplace == quiet = {}
\* R-3.6, read strictly: no extraction or sync ever replaces a detail the owner typed
TypedNeverExtracted == extracted = {}

\* R-3.1, R-3.3: an extraction fills what it found, except what the owner typed
FillsWhatItFound == missed = {}

\* R-4.3: a paper has exactly one source; its external links are stubs, not sources
OneSource == filled = {}

\* ---- Reachability: negations that should be violated, to show each case happens ----
\* An extraction read the item, then the owner edited a detail before it wrote
NeverExtractAcrossEdit ==
  ~\E j \in jobs : j.phase = "read" /\ \E f \in Extracted : val[f] # j.snap[f] /\ val[f].by = "owner"
\* A sync read the held paper, then the owner edited a detail before it wrote
NeverSyncAcrossEdit ==
  ~(sync.on /\ \E f \in Extracted : val[f] # sync.snap[f] /\ val[f].by = "owner")
\* The owner typed the title, then marked the item: its extraction is pending
NeverTypedBeforeMark == ~(isPaper /\ val["row"].by = "owner" /\ \E j \in jobs : ~j.asked)
\* The owner asked again while the mark's extraction was still running
NeverTwoExtractions == Cardinality(jobs) < 2
\* The PDF held no details (R-3.3)
NeverFoundNothing == ~\E j \in jobs : j.phase = "read" /\ j.found = {}
\* An author change and a link change are in the history (R-3.5, R-3.10)
NeverAuthorsInHistory == ~\E s \in hist : s[1] = "authors"
NeverLinksInHistory == ~\E s \in hist : s[1] = "links"
\* A sync wrote arXiv's newer version over a detail the owner never typed
NeverSyncChangesDetails == ~\E f \in Extracted : val[f] = V("import", 1)
\* An owner-asked extraction replaced a value the owner typed earlier
NeverAskReplacesTyped == extracted = {}
=============================================================================
