------------------------------ MODULE Papers ------------------------------
(* One item that is, or becomes, a paper: its details, its external links, its
   history, and the writers that change them.
   docs/behaviours/papers.md, B-2, B-3 and B-4.

   The item came from a PDF folder or a share ("pdf"), or from arXiv ("arxiv").
   An arXiv item is a paper from its import (B-1). A PDF item becomes a paper when the
   owner marks it, from its page or the share screen; that asks for one extraction.

   Details are four fields:
     title    the items row's title and author text;
     meta     the paper's metadata: year, identifiers, notes, and the paper flag;
     authors  the People in item_agents, in order;
     links    the external links: stubs linked alternate_of.
   A value says who wrote it and when: the owner, an extraction, or the import.

   LeStash's writers prepare first, then write (#401): an extraction reads the PDF and
   the item, then writes; a sync reads arXiv and the held paper, then writes. The owner
   can edit in the gap. Each write is atomic. A crash loses what is held in memory.

   Switches name the design choices; TRUE is the proposed design. *)
EXTENDS Naturals, FiniteSets

CONSTANTS MaxClock,          \* owner edits, link changes, asks and enricher writes in one run
          MaxMarks,          \* times the owner may press "Mark as a paper"
          MaxArxiv,          \* new versions arXiv may publish
          MaxCrashes,        \* crashes in one run
          LinkIds,           \* external link stubs the owner can add
          HistoryAgents,     \* item_history saves the authors (agents_old)
          HistoryLinks,      \* item_history saves the external links (links_old)
          MarkInOneWrite,    \* the flag is set inside one write (else metadata read earlier is written back)
          MarkOnce,          \* marking a paper again does nothing (else it asks another extraction)
          EditWritesChanged, \* an owner's save writes only the field changed, in one write (else the form's whole row)
          ExtractKeepsTyped, \* an extraction writes no field whose value the owner typed (record: #503)
          ExtractSinceAsked, \* alternative: an extraction writes a field only if unchanged since it was asked
          AskConfirms,       \* an ask replaces typed values only if the owner confirms (else always)
          CheckInWrite,      \* the extraction's "owner typed" check reads the item inside its write
          ResyncKeepsDetails,\* a sync of a held paper writes no details (else today's upsert, #502)
          DurableRequest,    \* an extraction request is stored in the mark's or ask's write, and survives a crash
          DoneInSameWrite,   \* an extraction's write also marks its request done (else a later step does)
          StubsStayStubs,    \* no import fills in a paper's external link stub (#476)
          EnrichOwnKeys      \* the PDF enricher writes only its own keys, inside one write (as built)

\* "record" is not a detail: it is the PDF enricher's own metadata keys. It sits in the
\* same metadata as "meta", so a write of the whole metadata carries both.
Fields == {"title", "meta", "record", "authors", "links"}
Metadata == {"meta", "record"}
Details == Fields \ {"record"}     \* what the owner edits
Extracted == {"title", "authors"}  \* the PDF's document details: title and author
Form == {"title", "meta", "record"} \* what the edit form reads and saves: the row and its metadata
Who == {"none", "import", "extract", "owner"}
V(w, n) == [by |-> w, n |-> n]
\* What the PDF's document details say. One value: every PDF version of a paper is taken
\* to carry the same document details as its clean original (see the README).
Ext == V("extract", 0)
NoVals == [f \in Fields |-> V("none", 0)]
NoSnap == [read |-> FALSE, snap |-> NoVals, paper |-> FALSE]   \* a two-step mark or enricher has read nothing yet
NoSync == [ver |-> 0, snap |-> NoVals, on |-> FALSE]
NoForm == [snap |-> NoVals, paper |-> FALSE, open |-> FALSE]

VARIABLES
  src,      \* the item's source: "pdf" or "arxiv"
  isPaper,  \* KIND_SQL says paper: the flag in meta, or source arxiv
  val,      \* val[f]: the current value of each detail
  stubs,    \* external link stubs linked to the paper alternate_of
  filled,   \* stubs an import filled in: now held items with a source of their own
  hist,     \* <<field, value>> pairs saved in item_history
  shown,    \* ghost: every <<field, value>> that was ever current
  clock,    \* ghost time: owner edits, link changes, asks and enricher writes,
            \* so "asked after typed" can be told
  jobs,     \* extraction requests not done
  runs,     \* ghost: extraction requests made
  written,  \* ghost: request ids whose extraction wrote
  doubled,  \* ghost: an extraction wrote twice for one request
  became,   \* ghost: times the item became a paper by a mark
  asks,     \* ghost: re-extractions the owner asked for
  marks,    \* presses of "Mark as a paper"
  markSnap, \* what a two-step mark read, or NoSnap
  form,     \* the owner's open edit form, when it reads before it saves
  axv,      \* arXiv's current version of the paper
  sync,     \* the arXiv sync in progress
  resynced, \* ghost: a re-sync changed a detail
  crashes,  \* crashes so far
  quiet,    \* ghost: owner-typed values a LeStash write replaced without the owner's confirmed ask
  missed,   \* ghost: fields an extraction found, left with neither its value nor the owner's
  lastMark, \* ghost: a mark step changed a detail
  lostAt,   \* ghost: request ids not yet written when a crash came
  enr       \* what a two-step enricher read, or NoSnap

vars == <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
          doubled, became, asks, marks, markSnap, form, axv, sync, resynced, crashes,
          quiet, missed, lastMark, lostAt, enr>>

Values == {V(w, n) : w \in Who, n \in 0..(MaxClock + MaxArxiv)}

TypeOK ==
  /\ src \in {"pdf", "arxiv"}
  /\ isPaper \in BOOLEAN
  /\ val \in [Fields -> Values]
  /\ stubs \subseteq LinkIds /\ filled \subseteq stubs
  /\ clock \in 0..MaxClock
  /\ marks \in 0..MaxMarks
  /\ axv \in 0..MaxArxiv
  /\ crashes \in 0..MaxCrashes
  /\ written \subseteq 1..runs

Init ==
  /\ src \in {"pdf", "arxiv"}
  /\ isPaper = (src = "arxiv")
  \* a PDF's title is its file name; the first arXiv import fills title, metadata and authors
  /\ val = [f \in Fields |-> IF f \in {"title", "meta"} \/ (src = "arxiv" /\ f = "authors")
                              THEN V("import", 0) ELSE V("none", 0)]
  /\ stubs = {} /\ filled = {} /\ hist = {}
  /\ shown = {<<f, val[f]>> : f \in Fields}
  /\ clock = 0 /\ jobs = {} /\ runs = 0 /\ written = {} /\ doubled = FALSE
  /\ became = 0 /\ asks = 0 /\ marks = 0
  /\ markSnap = NoSnap /\ form = NoForm /\ axv = 0 /\ sync = NoSync /\ resynced = FALSE
  /\ crashes = 0 /\ quiet = {} /\ missed = {} /\ lastMark = FALSE /\ lostAt = {}
  /\ enr = NoSnap

\* ---- Writing details: every write goes through WriteDetails ----
Saved(f) == f \in {"title"} \cup Metadata \/ (f = "authors" /\ HistoryAgents) \/ (f = "links" /\ HistoryLinks)
Changed(new) == {f \in Fields : new[f] # val[f]}

\* new: the values after the write. lestash: LeStash wrote it, not the owner.
\* allowed(f): the owner asked, after typing f, and confirmed it may be replaced.
WriteDetails(new, lestash, allowed(_)) ==
  LET ch == Changed(new)
      typedLost == {f \in ch : val[f].by = "owner"}
  IN
  /\ val' = new
  /\ hist' = hist \cup {<<f, val[f]>> : f \in {g \in ch : Saved(g)}}
  /\ shown' = shown \cup {<<f, new[f]>> : f \in Fields}
  /\ quiet' = IF lestash THEN quiet \cup {val[f] : f \in {g \in typedLost : ~allowed(g)}}
                         ELSE quiet

Never(f) == FALSE

\* ---- The owner ----
Editable(f) == isPaper \/ f = "title"   \* before a mark, the edit form has the title

\* A form that reads before it saves: open it
EditOpen ==
  /\ ~EditWritesChanged /\ ~form.open
  /\ form' = [snap |-> val, paper |-> isPaper, open |-> TRUE]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
                 doubled, became, asks, marks, markSnap, axv, sync, resynced, crashes, quiet,
                 missed, lastMark, lostAt, enr>>

Edit(f) ==
  /\ clock < MaxClock /\ Editable(f)
  /\ clock' = clock + 1
  /\ LET typed == V("owner", clock + 1)
         stale == ~EditWritesChanged /\ f \in Form
     IN
     /\ ~stale \/ form.open
     \* a stale save writes back the form's whole row, the paper flag in meta with it
     /\ WriteDetails(IF stale
                       THEN [g \in Fields |-> IF g = f THEN typed
                                              ELSE IF g \in Form THEN form.snap[g] ELSE val[g]]
                       ELSE [val EXCEPT ![f] = typed], FALSE, Never)
     /\ isPaper' = IF stale /\ src = "pdf" THEN form.paper ELSE isPaper
  /\ form' = NoForm
  /\ UNCHANGED <<src, stubs, filled, jobs, runs, written, doubled, became, asks, marks,
                 markSnap, axv, sync, resynced, crashes, missed, lastMark, lostAt, enr>>

\* Adding a link, with or without its identifier (a DOI) in the same write (R-3.7)
AddLink(l, withId) ==
  /\ clock < MaxClock /\ isPaper /\ l \notin stubs
  /\ clock' = clock + 1
  /\ stubs' = stubs \cup {l}
  /\ WriteDetails([val EXCEPT !["links"] = V("owner", clock + 1),
                              !["meta"] = IF withId THEN V("owner", clock + 1) ELSE @],
                  FALSE, Never)
  /\ UNCHANGED <<src, isPaper, filled, jobs, runs, written, doubled, became, asks, marks,
                 markSnap, form, axv, sync, resynced, crashes, missed, lastMark, lostAt, enr>>

RemoveLink(l) ==
  /\ clock < MaxClock /\ l \in stubs
  /\ clock' = clock + 1
  /\ stubs' = stubs \ {l} /\ filled' = filled \ {l}
  /\ WriteDetails([val EXCEPT !["links"] = V("owner", clock + 1)], FALSE, Never)
  /\ UNCHANGED <<src, isPaper, jobs, runs, written, doubled, became, asks, marks, markSnap,
                 form, axv, sync, resynced, crashes, missed, lastMark, lostAt, enr>>

\* ---- The PDF enricher: it runs before and after a mark (re-enrichment, enrich --all,
\* POST /enrich). As built, _update_parent_item (core/pdf_enrich/persistence.py:604)
\* reads the metadata inside write_transaction (line 92) and sets only its own keys
\* (lines 613-616) in that write. ----
Enrich ==
  /\ EnrichOwnKeys /\ clock < MaxClock
  /\ clock' = clock + 1
  /\ WriteDetails([val EXCEPT !["record"] = V("import", clock + 1)], TRUE, Never)
  /\ UNCHANGED <<src, isPaper, stubs, filled, jobs, runs, written, doubled, became, asks,
                 marks, markSnap, form, axv, sync, resynced, crashes, missed, lastMark, lostAt, enr>>

\* Not as built: an enricher that reads the metadata first, then writes the whole of it
EnrichRead ==
  /\ ~EnrichOwnKeys /\ clock < MaxClock /\ ~enr.read
  /\ enr' = [read |-> TRUE, snap |-> val, paper |-> isPaper]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
                 doubled, became, asks, marks, markSnap, form, axv, sync, resynced, crashes,
                 quiet, missed, lastMark, lostAt>>

EnrichWrite ==
  /\ enr.read /\ clock < MaxClock
  /\ clock' = clock + 1
  /\ WriteDetails([val EXCEPT !["meta"] = enr.snap["meta"],
                              !["record"] = V("import", clock + 1)], TRUE, Never)
  \* the paper flag is in the metadata, so the old flag goes back with it
  /\ isPaper' = IF src = "pdf" THEN enr.paper ELSE isPaper
  /\ enr' = NoSnap
  /\ UNCHANGED <<src, stubs, filled, jobs, runs, written, doubled, became, asks,
                 marks, markSnap, form, axv, sync, resynced, crashes, missed, lastMark, lostAt>>

\* confirm: the owner's answer when asked whether to replace what they typed
NewJob(asked, at, confirm) ==
  [id |-> runs + 1, asked |-> asked, at |-> at, confirm |-> confirm, base |-> val,
   phase |-> "asked", snap |-> val, found |-> {}]

\* The owner asks for the details to be extracted again
Ask(confirm) ==
  /\ clock < MaxClock /\ src = "pdf" /\ isPaper
  /\ clock' = clock + 1 /\ asks' = asks + 1 /\ runs' = runs + 1
  /\ jobs' = jobs \cup {NewJob(TRUE, clock + 1, confirm)}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, written, doubled, became,
                 marks, markSnap, form, axv, sync, resynced, crashes, quiet, missed, lastMark, lostAt, enr>>

\* ---- Marking as a paper: from the page, or on the share screen ----
CanMark == src = "pdf" /\ marks < MaxMarks /\ (~isPaper \/ ~MarkOnce)

\* A two-step mark reads the metadata first
MarkRead ==
  /\ ~MarkInOneWrite /\ CanMark /\ ~markSnap.read
  /\ markSnap' = [read |-> TRUE, snap |-> val, paper |-> isPaper]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
                 doubled, became, asks, marks, form, axv, sync, resynced, crashes, quiet,
                 missed, lastMark, lostAt, enr>>

Mark ==
  /\ CanMark
  /\ MarkInOneWrite \/ markSnap.read
  \* a two-step mark writes back the whole metadata it read
  /\ LET new == IF MarkInOneWrite THEN val
                ELSE [f \in Fields |-> IF f \in Metadata THEN markSnap.snap[f] ELSE val[f]]
     IN /\ WriteDetails(new, TRUE, Never)
        /\ lastMark' = (lastMark \/ new # val)
  /\ isPaper' = TRUE
  /\ marks' = marks + 1 /\ markSnap' = NoSnap
  /\ became' = IF isPaper THEN became ELSE became + 1
  /\ runs' = runs + 1 /\ jobs' = jobs \cup {NewJob(FALSE, 0, FALSE)}
  /\ UNCHANGED <<src, stubs, filled, clock, written, doubled, asks, form, axv, sync,
                 resynced, crashes, missed, lostAt, enr>>

\* ---- Extraction: read the PDF and the item, then write ----
ExtractRead(j) ==
  /\ j \in jobs /\ j.phase = "asked"
  /\ \E found \in SUBSET Extracted :   \* what the PDF's document details hold (R-3.3)
       jobs' = (jobs \ {j}) \cup {[j EXCEPT !.phase = "read", !.snap = val, !.found = found]}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, runs, written,
                 doubled, became, asks, marks, markSnap, form, axv, sync, resynced, crashes,
                 quiet, missed, lastMark, lostAt, enr>>

\* The value the extraction's "owner typed" check sees
Seen(j, f) == IF CheckInWrite THEN val[f] ELSE j.snap[f]

\* The owner asked after typing f, and confirmed replacing it
Confirmed(j, f) == j.asked /\ j.confirm /\ j.at > val[f].n
\* What the extraction treats as confirmed: with AskConfirms FALSE, any ask replaces
Replaces(j, f) == j.asked /\ (j.confirm \/ ~AskConfirms) /\ j.at > Seen(j, f).n

ExtractWrites(j, f) ==
  /\ f \in j.found
  /\ ExtractKeepsTyped => (Seen(j, f).by # "owner" \/ Replaces(j, f))
  /\ ExtractSinceAsked => val[f] = j.base[f]

ExtractWrite(j) ==
  /\ j \in jobs /\ j.phase = "read"
  /\ LET new == [f \in Fields |-> IF ExtractWrites(j, f) THEN Ext ELSE val[f]]
         Ok(f) == Confirmed(j, f)
     IN /\ WriteDetails(new, TRUE, Ok)
        /\ missed' = missed \cup {f \in j.found : new[f] # Ext /\ new[f].by # "owner"}
  /\ written' = written \cup {j.id}
  /\ doubled' = (doubled \/ j.id \in written)
  /\ jobs' = IF DoneInSameWrite THEN jobs \ {j}
             ELSE (jobs \ {j}) \cup {[j EXCEPT !.phase = "written"]}
  /\ UNCHANGED <<src, isPaper, stubs, filled, clock, runs, became, asks, marks, markSnap,
                 form, axv, sync, resynced, crashes, lastMark, lostAt, enr>>

\* Without DoneInSameWrite, the request is marked done in a later step
ExtractDone(j) ==
  /\ j \in jobs /\ j.phase = "written"
  /\ jobs' = jobs \ {j}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, runs, written,
                 doubled, became, asks, marks, markSnap, form, axv, sync, resynced, crashes,
                 quiet, missed, lastMark, lostAt, enr>>

\* ---- A crash: what was in memory is lost; what was written stays ----
\* A durable request is read again after the restart, and starts over
Crash ==
  /\ crashes < MaxCrashes
  /\ crashes' = crashes + 1
  /\ jobs' = IF DurableRequest THEN {[j EXCEPT !.phase = "asked"] : j \in jobs} ELSE {}
  /\ markSnap' = NoSnap /\ form' = NoForm /\ sync' = NoSync /\ enr' = NoSnap
  /\ lostAt' = lostAt \cup {j.id : j \in {k \in jobs : k.phase # "written"}}
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, runs, written,
                 doubled, became, asks, marks, axv, resynced, quiet, missed, lastMark>>

\* ---- arXiv: a new version, and the sync that reads it ----
ArxivUpdate ==
  /\ src = "arxiv" /\ axv < MaxArxiv
  /\ axv' = axv + 1
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
                 doubled, became, asks, marks, markSnap, form, sync, resynced, crashes,
                 quiet, missed, lastMark, lostAt, enr>>

\* The sync reads arXiv and the held paper (_held_paper), then writes (the upsert).
\* The timer runs one sync at a time.
SyncRead ==
  /\ src = "arxiv" /\ ~sync.on
  /\ sync' = [ver |-> axv, snap |-> val, on |-> TRUE]
  /\ UNCHANGED <<src, isPaper, val, stubs, filled, hist, shown, clock, jobs, runs, written,
                 doubled, became, asks, marks, markSnap, form, axv, resynced, crashes, quiet,
                 missed, lastMark, lostAt, enr>>

\* Today's upsert: arXiv's title and authors, and the metadata as read, merged with arXiv's
Upsert == [f \in Fields |-> CASE f \in Extracted -> V("import", sync.ver)
                              [] f = "meta"      -> sync.snap["meta"]
                              [] OTHER           -> val[f]]

SyncWrite ==
  /\ sync.on
  /\ LET new == IF ResyncKeepsDetails THEN val ELSE Upsert
     IN /\ WriteDetails(new, TRUE, Never)
        /\ resynced' = (resynced \/ new # val)
  /\ sync' = NoSync
  /\ UNCHANGED <<src, isPaper, stubs, filled, clock, jobs, runs, written, doubled, became,
                 asks, marks, markSnap, form, axv, crashes, missed, lastMark, lostAt, enr>>

\* An import of a stub's identifier fills the stub in (the ontology's general rule)
FillStub(l) ==
  /\ ~StubsStayStubs /\ l \in stubs \ filled
  /\ filled' = filled \cup {l}
  /\ UNCHANGED <<src, isPaper, val, stubs, hist, shown, clock, jobs, runs, written, doubled,
                 became, asks, marks, markSnap, form, axv, sync, resynced, crashes, quiet,
                 missed, lastMark, lostAt, enr>>

JobStep == \E j \in jobs : ExtractRead(j) \/ ExtractWrite(j) \/ ExtractDone(j)

Next ==
  \/ \E f \in Details : Edit(f)
  \/ EditOpen \/ Enrich \/ EnrichRead \/ EnrichWrite
  \/ \E l \in LinkIds, w \in BOOLEAN : AddLink(l, w)
  \/ \E l \in LinkIds : RemoveLink(l) \/ FillStub(l)
  \/ \E c \in BOOLEAN : Ask(c)
  \/ MarkRead \/ Mark \/ JobStep \/ Crash
  \/ ArxivUpdate \/ SyncRead \/ SyncWrite

Spec == Init /\ [][Next]_vars /\ WF_vars(JobStep)

\* ---- Rules (docs/behaviours/papers.md) ----

\* R-2.3: marking an item as a paper loses none of its details, links, notes or history
MarkLosesNothing == ~lastMark
HistoryNeverShrinks == [][hist \subseteq hist']_vars
\* R-2.3 and B-2: once marked, the item stays a paper (unmarking is parked)
StaysPaper == became > 0 => isPaper

\* R-3.4, R-3.5, R-3.10: every change to a detail is a new version; the latest is
\* current, and every earlier value is in the history
Versioned == [][\A f \in Fields : val'[f] # val[f] => <<f, val[f]>> \in hist']_vars
HistoryKept == \A s \in shown : val[s[1]] = s[2] \/ s \in hist

\* R-3.6: extraction runs when the item becomes a paper, and again only when the owner asks
ExtractWhenAsked == runs = became + asks
ExtractionsRun == <>[](jobs = {} /\ written = 1..runs)
AtMostOnce == ~doubled
\* R-3.6, as the owner settled it for arXiv: "First time but not resync".
\* It restates ResyncKeepsDetails: with it, SyncWrite writes the values it found.
ResyncChangesNothing == ~resynced

\* R-3.6: LeStash never quietly replaces a detail the owner typed: only an extraction the
\* owner asked for after typing it, and confirmed, may replace it
NoQuietReplace == quiet = {}

\* R-3.1, R-3.3: an extraction fills what it found, except what the owner typed.
\* No case breaks it: in every alternative modelled, a found field is skipped only when
\* the owner typed it. It guards against a check that skips more than that.
FillsWhatItFound == missed = {}

\* R-4.3: a paper has exactly one source; its external links are stubs, not sources.
\* It restates StubsStayStubs: only FillStub, off in the design, gives a stub a source.
OneSource == filled = {}

\* ---- Reachability: negations that should be violated, to show each case happens ----
\* An extraction read the item, then the owner edited a detail before it wrote
NeverExtractAcrossEdit ==
  ~\E j \in jobs : j.phase = "read" /\ \E f \in Extracted : val[f] # j.snap[f] /\ val[f].by = "owner"
\* The owner typed the title, then marked the item: its extraction is pending
NeverTypedBeforeMark == ~(isPaper /\ val["title"].by = "owner" /\ \E j \in jobs : ~j.asked)
\* The owner asked again while the mark's extraction was still running
NeverTwoExtractions == Cardinality(jobs) < 2
\* The PDF held no details (R-3.3)
NeverFoundNothing == ~\E j \in jobs : j.phase = "read" /\ j.found = {}
\* An author change and a link change are in the history (R-3.5, R-3.10)
NeverAuthorsInHistory == ~\E s \in hist : s[1] = "authors"
NeverLinksInHistory == ~\E s \in hist : s[1] = "links"
\* A confirmed ask replaced a value the owner typed before asking
NeverConfirmedReplace == ~\E s \in hist : s[2].by = "owner" /\ val[s[1]] = Ext
\* A crash came before an extraction wrote, and the extraction still ran
NeverRunAfterCrash == lostAt \cap written = {}
\* A sync ran over an owner edit made after it read
NeverSyncAcrossEdit == ~(sync.on /\ \E f \in Fields : val[f] # sync.snap[f] /\ val[f].by = "owner")
=============================================================================
