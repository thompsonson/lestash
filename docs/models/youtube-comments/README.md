# YouTube comments: a checked model

A model of [YouTube comments](../../behaviours/youtube-comments.md), B-1 to B-5, and its
[mechanism](../../behaviours/youtube-comments-mechanism.md). B-6, reading an export
already imported, is a choice of mechanism and is not modelled.

## Files

- `YouTubeComments.tla`: exports, the owner's comments, replies, stubs, video items,
  item history, and an import's transaction.
- `run.sh`: every case, with TLC 2.19 (the same jar as `docs/models/themes/`).
  `bash run.sh` prints the model's sha256 and commit, then each case with its start,
  finish and seconds.

## What is modelled

- **Exports:** each is a snapshot of the owner's comments. TLC picks every history YouTube
  can produce: a comment can be edited or deleted in a later export, but never goes back to
  older text or comes back after deletion.
- **Replies:** a reply answers nothing, an earlier comment of the owner's, or someone
  else's comment. It can't answer a later comment, so two comments can't answer each other.
- **Rows:** one export's rows are written one at a time, in any order. Takeout lists them
  newest first, so a reply's row can come before the comment it answers.
- **Transaction:** an export's rows and its "imported" mark commit together. A crash rolls
  them back, and the export is read again. Exports are read one at a time, in any order,
  and any export can be read again.
- **History:** when a comment's text changes, the old text is kept, as the item history
  trigger does.
- **Switches,** each TRUE in the design:
  - `ByCommentId`: a row finds its held comment by YouTube's comment id.
  - `NewestWins`: a row is taken only if its export is newer than the stored one.
  - `MovesLinks`: merging a stub into a comment moves the replies' links to the comment.
  - `OneTransaction`: a crash rolls back the whole export.
- **Not modelled:**
  - comments on community posts (R-1.3);
  - the `commented` activity;
  - the stub's own metadata.
  - These add no state the rules depend on.
- **Rules are checked between imports,** since a transaction's inside is never seen.

## Conformance list

Each rule gets one test.

| Rule | Model | Test |
|---|---|---|
| R-1.2 every comment's video has an item | `UnderVideo` | a comment on an unwatched video |
| R-1.4 every comment in a read export is held | `AllHeld` | the 22 Jan 2026 file's 79 rows |
| R-2.2 a reply's link reaches an item | `RepliesReach` | a reply to someone else's comment |
| R-2.3 no stub for a held comment; its replies link to the comment | `NoStubForHeld`, `LinksToHeld` | a reply's row before the row of the comment it answers |
| R-3.1, R-3.3 one item per comment, found by id | `OneItemPerComment` | two exports with the same comment, its text edited |
| R-3.2 reading again changes nothing | `RereadLeavesAlone` | read one export twice |
| R-3.4 a stopped import leaves nothing half-written | the designed run, with a crash | an import that fails partway, then runs again |
| R-4.2 text from the newest export | `NewestText` | the newer export read before the older |
| R-4.3 earlier text kept in history | `HistoryKept` | an edited comment's item history |
| R-5.1 a held comment stays | `NeverLost` | a later export lacks a comment |

## Results

Model sha256 `ac02ae30d04b`, run 8 Dec 2026 from 10:05:06 to 10:05:36 UTC, with 2 own
comments, 1 other, 2 videos, 2 exports, 2 text versions and 1 crash.

| Case | Outcome | States | Seconds |
|---|---|---|---|
| Designed, every rule | pass | 81,969 | 7 |
| No match: every import adds a copy | OneItemPerComment violated | 35,713 | 1 |
| Last export read wins | NewestText violated | 36,022 | 2 |
| Links left on a merged stub | LinksToHeld violated | 18,395 | 2 |
| A crash keeps the rows already written | pass | 67,446 | 10 |

Each reachability check is violated, as it should be. That shows each of these happens:
- an older export read after a newer one;
- a reply's row before its comment's;
- a stub merged into a comment;
- a deleted comment kept;
- an edit kept in history;
- a crash.

A transaction per export isn't needed for the rules: when rows already written survive a
crash, the next read finishes the rest and adds nothing twice.

## Decisions

The owner's decisions on model review round 1, 8 Dec 2026, in session:

- **r1.1 and r1.6, community posts: dropped.** "the first two seem like just fucking
  completely wanky what ifs … we've got 2 exports."
- **r1.7: dropped,** since B-2 answers it. "it's already answered, so I don't know why it's
  considered valid." B-2 now says "directly answers".
- **r1.2 and r1.6, history: modelled.** "rows text replace stored text only if an export is
  newer … we've got history as well, so we want that".
- **r1.3: the failure cases are described as they are,** and comments are matched by id. "I
  don't think we want to match comments by their text. We should match them by their ID. I
  think that should be a rule".
- **r1.4: one transaction per zip, and nothing imported twice.** "we need to state whether
  we're importing via transactions and have idempotency on the data being imported so it
  doesn't get imported twice."
- **r1.5: modelled,** since Takeout promises no order. "we need to model this if the data
  can arrive like that".
- **r1.8: each run records the model's version, start, finish and time taken,** and reports
  "violated", not "error". "we do need to track the version of a model that was run and
  when. I'd also like to track how long it took."
- **r1.9: fixed.** "I think our 1.9, yes, we need to do that."
