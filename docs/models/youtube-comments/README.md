# YouTube comments: a checked model

A model of [YouTube comments](../../behaviours/youtube-comments.md), B-1 to B-5, and its
[mechanism](../../behaviours/youtube-comments-mechanism.md).

## Files

- `YouTubeComments.tla`: exports, the owner's comments, replies, stubs and video items.
- `run.sh`: every case, with TLC 2.19 (the same jar as `docs/models/themes/`). `bash run.sh`.

## What is modelled

- Each export is a snapshot of the owner's comments. TLC picks every plausible history:
  a comment can be edited (a newer text version) or deleted in a later export, but never
  goes back to older text or comes back after deletion.
- A comment answers nothing, one of the owner's comments, or someone else's.
- Exports are read one at a time, in any order, and any export can be read again.
- Three switches, each TRUE in the design:
  - `ByCommentId`: a held comment is found by its id.
  - `NewestWins`: a comment's text comes from the newest export read.
  - `MergeStubs`: a stub is merged into the comment once it is held.

## Conformance list

Each rule gets one test.

| Rule | Model | Test |
|---|---|---|
| R-1.2 every comment's video has an item | `UnderVideo` | a comment on an unwatched video |
| R-1.4 every comment in a read export is held | `AllHeld` | the 22 Jan 2026 file's 79 rows |
| R-2.2 a reply's link reaches an item | `RepliesReach` | a reply to someone else's comment |
| R-2.3 no stub for a held comment | `NoStubForHeld` | reply read before the comment it answers |
| R-3.1 one item per comment | `OneItemPerComment` | two exports with the same comment |
| R-3.2 reading again changes nothing | `RereadLeavesAlone` | read one export twice |
| R-4.2 text from the newest export | `NewestText` | newer export read before the older |
| R-5.1 a held comment stays | `NeverLost` | a later export lacks a comment |

## Results (2 own comments, 1 other, 2 videos, 2 exports, 2 text versions)

| Case | Outcome | States |
|---|---|---|
| Designed, every rule | pass | 20,736 |
| Found by text, not id | OneItemPerComment violated | 8,386 |
| Last export read wins | NewestText violated | 8,396 |
| Stubs kept after the comment is held | NoStubForHeld violated | 8,661 |

Reachability checks show the cases happen: an older export read after a newer one, a
reply to the owner's own comment, and a held comment a later export lacks.
