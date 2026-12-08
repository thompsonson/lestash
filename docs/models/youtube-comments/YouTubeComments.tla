------------------------------ MODULE YouTubeComments ------------------------------
(* Importing the owner's YouTube comments from Takeout exports.
   docs/behaviours/youtube-comments.md, B-1 to B-5.

   Each export is a snapshot of the owner's comments at its export time. A comment
   can be edited (a newer text version) or deleted (absent) in a later export. A
   reply answers one of the owner's earlier comments, or someone else's comment.

   One export's comments are imported row by row, in any order (Takeout lists them
   newest first, so a reply's row comes before the row of the comment it answers),
   inside one transaction per zip. The zip is marked imported in that same
   transaction. A crash rolls the transaction back, and the zip is read again.
   Exports are imported one at a time, in any order, any number of times.

   Switches name the design choices; TRUE is the proposed design. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Own,          \* the owner's comment ids: 1..n, a higher id is a later comment
          Others,       \* other people's comment ids a reply can answer (above Own)
          Videos,       \* video ids
          Exports,      \* export times, 1..N: a higher number is a newer export
          MaxText,      \* text versions 1..MaxText; 0 = absent from that export
          MaxCrashes,   \* crashes allowed in one run
          ByCommentId,  \* a row finds its held comment by YouTube's comment id (else adds an item)
          NewestWins,   \* a row's text replaces the stored text only if its export is newer
          MovesLinks,   \* merging a stub into a comment moves the links that pointed at it
          OneTransaction \* a crash rolls back the whole zip (else rows already written stay)

None == 0

VARIABLES
  text,      \* text[e][c]: comment c's text version in export e; 0 = not in it
  parent,    \* parent[c]: the comment c answers, or None (fixed by YouTube)
  video,     \* video[c]: the video c is on (fixed by YouTube)
  imported,  \* exports committed so far
  items,     \* comment items: a set of [key, id, text, from]
  stubs,     \* ids with a stub item
  links,     \* in_reply_to links: [from, to], both item keys
  history,   \* <<id, text>> pairs kept in item history
  shown,     \* ghost: every <<id, text>> a comment item has stored
  videoItems,\* videos with an item (history:{video_id})
  cur,       \* the export being imported, or 0
  todo,      \* its rows not yet written
  snap,      \* the committed state when the import began, for a rollback
  crashes    \* crashes so far

data == <<items, stubs, links, history, shown, videoItems>>
vars == <<text, parent, video, imported, data, cur, todo, snap, crashes>>

CKey(c, e) == [k |-> "c", id |-> c, e |-> e]
SKey(p) == [k |-> "s", id |-> p, e |-> 0]

\* What YouTube can produce: once deleted a comment stays gone; text never goes back;
\* a comment a reply answers existed before the reply, so if an export holds the reply
\* but not that comment, the comment was deleted.
Plausible(t, p) ==
  /\ \A c \in Own, e1, e2 \in Exports :
       (e1 < e2 /\ t[e1][c] = 0 /\ (\E e0 \in Exports : e0 < e1 /\ t[e0][c] > 0)) => t[e2][c] = 0
  /\ \A c \in Own, e1, e2 \in Exports :
       (e1 < e2 /\ t[e1][c] > 0 /\ t[e2][c] > 0) => t[e1][c] <= t[e2][c]
  /\ \A c \in Own, e1 \in Exports :
       (p[c] \in Own /\ t[e1][c] > 0 /\ t[e1][p[c]] = 0) =>
         \A e2 \in Exports : e2 > e1 => t[e2][p[c]] = 0

HeldIds == {i.id : i \in items}
KeysOf(c) == {i.key : i \in {j \in items : j.id = c}}
ItemKeys == {i.key : i \in items} \cup {SKey(p) : p \in stubs}

TypeOK ==
  /\ imported \subseteq Exports
  /\ \A i \in items : i.id \in Own /\ i.text \in 1..MaxText /\ i.from \in Exports
  /\ stubs \subseteq Own \cup Others
  /\ videoItems \subseteq Videos
  /\ cur \in Exports \cup {0}
  /\ todo \subseteq Own
  /\ crashes \in 0..MaxCrashes

Init ==
  /\ parent \in {p \in [Own -> Own \cup Others \cup {None}] :
                   \A c \in Own : p[c] \in Own => p[c] < c}
  /\ text \in {t \in [Exports -> [Own -> 0..MaxText]] : Plausible(t, parent)}
  /\ video \in [Own -> Videos]
  /\ imported = {}
  /\ items = {} /\ stubs = {} /\ links = {} /\ history = {} /\ shown = {}
  /\ videoItems = {}
  /\ cur = 0 /\ todo = {} /\ snap = <<{}, {}, {}, {}, {}, {}>> /\ crashes = 0

InE(e) == {c \in Own : text[e][c] > 0}

Begin(e) ==
  /\ cur = 0
  /\ cur' = e
  /\ todo' = InE(e)
  /\ snap' = data
  /\ UNCHANGED <<text, parent, video, imported, data, crashes>>

\* Write one row of the export being imported
Row(c) ==
  LET e == cur
      t == text[e][c]
      held == {i \in items : i.id = c}
      found == ByCommentId /\ held # {}
      old == CHOOSE i \in held : TRUE
      \* the row is taken when its export is newer than the one the stored text came from
      replace == found /\ (~NewestWins \/ e > old.from)
      key == IF found THEN old.key ELSE CKey(c, e)
      items1 == IF found
                  THEN IF replace THEN (items \ {old}) \cup {[old EXCEPT !.text = t, !.from = e]}
                       ELSE items
                  ELSE items \cup {[key |-> key, id |-> c, text |-> t, from |-> e]}
      \* the history trigger keeps the old text when the text changes
      hist1 == IF replace /\ old.text # t THEN history \cup {<<c, old.text>>} ELSE history
      \* the comment's own stub, if a reply read earlier made one, merges into it
      merging == c \in stubs
      links1 == IF merging /\ MovesLinks
                  THEN {IF l.to = SKey(c) THEN [l EXCEPT !.to = key] ELSE l : l \in links}
                  ELSE links
      stubs1 == stubs \ {c}
      p == parent[c]
      target == IF p \in HeldIds THEN CHOOSE k \in KeysOf(p) : TRUE ELSE SKey(p)
      hasLink == \E l \in links1 : l.from = key
  IN
  /\ cur # 0 /\ c \in todo
  /\ items' = items1
  /\ history' = hist1
  /\ shown' = shown \cup {<<c, IF found /\ ~replace THEN old.text ELSE t>>}
  /\ videoItems' = videoItems \cup {video[c]}
  /\ stubs' = IF p # None /\ ~hasLink /\ p \notin HeldIds THEN stubs1 \cup {p} ELSE stubs1
  /\ links' = IF p # None /\ ~hasLink THEN links1 \cup {[from |-> key, to |-> target]} ELSE links1
  /\ todo' = todo \ {c}
  /\ UNCHANGED <<text, parent, video, imported, cur, snap, crashes>>

\* The transaction commits: the zip is marked imported with its rows
Commit ==
  /\ cur # 0 /\ todo = {}
  /\ imported' = imported \cup {cur}
  /\ cur' = 0
  /\ UNCHANGED <<text, parent, video, data, todo, snap, crashes>>

\* A crash mid-import: the zip is not marked imported, so it is read again
Crash ==
  /\ cur # 0 /\ crashes < MaxCrashes
  /\ IF OneTransaction
       THEN /\ items' = snap[1] /\ stubs' = snap[2] /\ links' = snap[3]
            /\ history' = snap[4] /\ shown' = snap[5] /\ videoItems' = snap[6]
       ELSE UNCHANGED data
  /\ cur' = 0 /\ todo' = {} /\ crashes' = crashes + 1
  /\ UNCHANGED <<text, parent, video, imported, snap>>

Next == (\E e \in Exports : Begin(e)) \/ (\E c \in Own : Row(c)) \/ Commit \/ Crash

Spec == Init /\ [][Next]_vars /\ WF_vars((\E c \in Own : Row(c)) \/ Commit)
          /\ \A e \in Exports : SF_vars(e \notin imported /\ Begin(e))

\* ---- Rules (docs/behaviours/youtube-comments.md); checked between imports ----
Quiet == cur = 0

\* R-1.2: every held comment's video has an item
UnderVideo == Quiet => \A i \in items : video[i.id] \in videoItems

\* R-3.1, R-3.3: one item per comment, found by YouTube's comment id
OneItemPerComment == Quiet => \A c \in Own : Cardinality(KeysOf(c)) <= 1

\* R-2.2: a reply's link reaches an item that exists
RepliesReach == Quiet => \A l \in links : l.to \in ItemKeys

\* R-2.3: no stub stands for a held comment, and a reply to a held comment links to it
NoStubForHeld == Quiet => \A s \in stubs : s \notin HeldIds
LinksToHeld == Quiet =>
  \A l \in links : \A i \in items :
    (l.from = i.key /\ parent[i.id] \in HeldIds) => l.to \in KeysOf(parent[i.id])

\* R-4.2: a held comment's text is from the newest export read that holds it
NewestText == Quiet =>
  \A i \in items : \A e \in imported : text[e][i.id] > 0 => e <= i.from

\* R-4.3: every text a comment has stored is its current text or in its history
HistoryKept == Quiet =>
  \A s \in shown : (\E i \in items : i.id = s[1] /\ i.text = s[2]) \/ s \in history

\* R-5.1: a comment once held stays held, even when a later export lacks it
NeverLost == Quiet => \A e \in imported : \A c \in InE(e) : c \in HeldIds

\* R-3.2: reading an export again changes nothing
RereadLeavesAlone == [][(Commit /\ cur \in imported) => data = snap]_vars

\* B-1 liveness: every export is read, and every comment in it is held
AllHeld == <>(imported = Exports /\ \A e \in Exports : \A c \in InE(e) : c \in HeldIds)

\* Reachability: negations that should be violated, to show each case happens
NeverOlderReadLater ==
  ~(Quiet /\ \E i \in items : \E e \in imported : e < i.from /\ text[e][i.id] > 0
                               /\ text[e][i.id] # i.text)
NeverReplyBeforeItsComment ==
  ~(\E c \in Own : cur # 0 /\ c \notin todo /\ parent[c] \in todo /\ parent[c] \in stubs)
NeverStubMerged == ~(Quiet /\ \E l \in links : \E i \in items : l.to = i.key /\ i.id \in Own
                      /\ \E j \in items : j.key = l.from /\ parent[j.id] = i.id
                      /\ \E e \in imported : text[e][j.id] > 0 /\ text[e][i.id] > 0)
NeverDeletedKept == ~(Quiet /\ \E i \in items : \E e \in imported : e > i.from /\ text[e][i.id] = 0)
NeverEditKeptInHistory == ~(Quiet /\ history # {})
NeverCrash == crashes = 0
=============================================================================
