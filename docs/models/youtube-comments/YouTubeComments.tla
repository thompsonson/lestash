------------------------------ MODULE YouTubeComments ------------------------------
(* Importing the owner's YouTube comments from Takeout exports.
   docs/behaviours/youtube-comments.md, B-1 to B-5.

   Each export is a snapshot of the owner's comments at its export time. A comment
   can be edited (a newer text version) or deleted (absent) in a later export. A
   reply answers either one of the owner's own comments or someone else's comment.
   Exports are imported one at a time, in any order, any number of times.

   Switches name the design choices; TRUE is the proposed design. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Own,          \* the owner's comment ids
          Others,       \* other people's comment ids a reply can answer
          Videos,       \* video ids
          Exports,      \* export times, 1..N: a higher number is a newer export
          MaxText,      \* text versions 1..MaxText; 0 = absent from that export
          ByCommentId,  \* an import finds a held comment by its id (else adds another)
          NewestWins,   \* text comes from the newest export imported (else the last read)
          MergeStubs    \* a stub for a comment is merged into it once held

None == "none"
Answers == Own \cup Others \cup {None}

VARIABLES
  text,     \* text[e][c]: comment c's text version in export e; 0 = not in it
  parent,   \* parent[c]: the comment c answers, or None (fixed by YouTube)
  video,    \* video[c]: the video c is on (fixed by YouTube)
  imported, \* exports read so far
  items,    \* comment items: a set of [id, text, from]
  stubs,    \* ids with a stub item
  videoItems, \* videos with an item (history:{video_id})
  links,    \* in_reply_to links: [from, to] by comment id
  last      \* the last import: <<export, was it already imported>>

vars == <<text, parent, video, imported, items, stubs, videoItems, links, last>>

\* Edits only move forward: once deleted a comment stays gone; text versions never go back
Plausible(t) ==
  /\ \A c \in Own, e1, e2 \in Exports :
       (e1 < e2 /\ t[e1][c] = 0 /\ (\E e0 \in Exports : e0 < e1 /\ t[e0][c] > 0)) => t[e2][c] = 0
  /\ \A c \in Own, e1, e2 \in Exports :
       (e1 < e2 /\ t[e1][c] > 0 /\ t[e2][c] > 0) => t[e1][c] <= t[e2][c]

Held(c) == {i \in items : i.id = c}
HeldIds == {i.id : i \in items}

TypeOK ==
  /\ imported \subseteq Exports
  /\ \A i \in items : i.id \in Own /\ i.text \in 1..MaxText /\ i.from \in Exports
  /\ stubs \subseteq Own \cup Others
  /\ videoItems \subseteq Videos
  /\ \A l \in links : l.from \in Own /\ l.to \in Own \cup Others

Init ==
  /\ text \in {t \in [Exports -> [Own -> 0..MaxText]] : Plausible(t)}
  /\ parent \in {p \in [Own -> Answers] : \A c \in Own : p[c] # c}
  /\ video \in [Own -> Videos]
  /\ imported = {}
  /\ items = {}
  /\ stubs = {}
  /\ videoItems = {}
  /\ links = {}
  /\ last = <<0, FALSE>>

InE(e) == {c \in Own : text[e][c] > 0}

\* The newest export read so far, this one included, that holds c
Newest(c, done) == CHOOSE e \in done : text[e][c] > 0 /\ \A f \in done : text[f][c] > 0 => f <= e

\* The item c gets from export e, given what was held before
NewItem(c, e, done) ==
  LET src == IF NewestWins THEN Newest(c, done) ELSE e
  IN [id |-> c, text |-> text[src][c], from |-> src]

Import(e) ==
  LET done == imported \cup {e}
      inE == InE(e)
      kept == IF ByCommentId THEN {i \in items : i.id \notin inE} ELSE items
      newItems == kept \cup {NewItem(c, e, done) : c \in inE}
      held == {i.id : i \in newItems}
      answered == {parent[c] : c \in {c2 \in inE : parent[c2] # None}}
      newStubs == IF MergeStubs THEN (stubs \cup answered) \ held
                  ELSE stubs \cup (answered \ held)
  IN
  /\ imported' = done
  /\ items' = newItems
  /\ stubs' = newStubs
  /\ videoItems' = videoItems \cup {video[c] : c \in inE}
  /\ links' = links \cup {[from |-> c, to |-> parent[c]] : c \in {c2 \in inE : parent[c2] # None}}
  /\ last' = <<e, e \in imported>>
  /\ UNCHANGED <<text, parent, video>>

Next == \E e \in Exports : Import(e)

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

\* ---- Rules (docs/behaviours/youtube-comments.md) ----

\* R-1.2: every held comment's video has an item
UnderVideo == \A i \in items : video[i.id] \in videoItems

\* R-3.1: one item per comment, however many exports hold it
OneItemPerComment == \A c \in Own : Cardinality(Held(c)) <= 1

\* R-2.2: a reply's link reaches an item: the held comment, or a stub
RepliesReach == \A l \in links : l.to \in HeldIds \cup stubs

\* R-2.3: no stub stands for a comment LeStash holds
NoStubForHeld == \A s \in stubs : s \notin HeldIds

\* R-4.2: a held comment's text is from the newest export read that holds it
NewestText ==
  \A i \in items : \A e \in imported : text[e][i.id] > 0 => e <= i.from

\* R-5.1: a comment once held stays held, even when a later export lacks it
NeverLost == \A e \in imported : \A c \in InE(e) : c \in HeldIds

\* R-3.2: reading an export again changes nothing
RereadLeavesAlone == [][last'[2] => UNCHANGED <<items, stubs, videoItems, links>>]_vars

\* B-1 liveness: once every export is read, every comment in any of them is held
AllHeld == <>(\A e \in Exports : \A c \in InE(e) : c \in HeldIds)

\* Reachability: a negation that should be violated, to show the case happens
NeverEditedThenOlderRead ==
  ~(\E i \in items : \E e \in imported : e < i.from /\ text[e][i.id] > 0
                       /\ text[e][i.id] # i.text /\ last[1] = e)
NeverReplyToOwn == ~(\E l \in links : l.to \in HeldIds)
NeverDeletedKept == ~(\E i \in items : \E e \in imported : e > i.from /\ text[e][i.id] = 0)
=============================================================================
