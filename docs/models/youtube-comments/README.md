# YouTube comments: a checked model

A model of [YouTube comments](../../behaviours/youtube-comments.md), B-1 to B-5, and its
[mechanism](../../behaviours/youtube-comments-mechanism.md). B-6, reading an export
already imported, is not modelled; the owner dropped it on 10 Dec 2026,
[on #478](https://github.com/thompsonson/lestash/issues/478#issuecomment-7586768549).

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

Each rule gets one test, in `packages/lestash/tests/test_youtube_comments.py`. Its
fixture is synthetic rows shaped like the real file.

| Rule | Model | Test |
|---|---|---|
| R-1.2 every comment's video has an item | `UnderVideo` | `test_a_comment_on_an_unwatched_video_is_under_a_video_item` |
| R-1.4 every comment in a read export is held | `AllHeld` | `test_every_row_of_the_file_is_a_comment_item` |
| R-2.2 a reply's link reaches an item | `RepliesReach` | `test_a_reply_to_someone_elses_comment_links_to_its_stub` |
| R-2.3 no stub for a held comment; its replies link to the comment | `NoStubForHeld`, `LinksToHeld` | `test_a_reply_read_before_its_comment_links_to_the_comment` |
| R-3.1, R-3.3 one item per comment, found by id | `OneItemPerComment` | `test_two_exports_of_an_edited_comment_make_one_item` |
| R-3.2 reading again changes nothing | `RereadLeavesAlone` | `test_reading_an_export_again_changes_nothing` |
| R-4.2 text from the newest export | `NewestText` | `test_an_older_export_read_after_a_newer_keeps_the_newer_text` |
| R-4.3 earlier text kept in history | `HistoryKept` | `test_an_edited_comments_earlier_text_is_in_its_history` |
| R-5.1 a held comment stays | `NeverLost` | `test_a_comment_a_newer_export_lacks_stays` |

## Results

Model `YouTubeComments.tla` sha256 `f840249165c3`, commit `0b42fbf2`, with `run.sh` at
`9aced756`. Run 9 Dec 2026 with 2 own comments, 1 other, 2 videos, 2 exports, 2 text
versions and 1 crash. Times are UTC.

| Case | Outcome | States | Start | Finish | Seconds |
|---|---|---|---|---|---|
| Designed, every rule | pass | 144,448 | 13:42:27 | 13:42:33 | 6 |
| No match: every import adds a copy | OneItemPerComment violated | 37,661 | 13:42:33 | 13:42:35 | 2 |
| Last export read wins | NewestText violated | 37,971 | 13:42:35 | 13:42:37 | 2 |
| Links left on a merged stub | LinksToHeld violated | 18,417 | 13:42:37 | 13:42:38 | 1 |
| A crash keeps the rows already written | pass | 257,152 | 13:42:38 | 13:42:48 | 10 |
| Reach: an older export read just after a newer one | violated, so it happens | 40,369 | 13:42:48 | 13:42:50 | 2 |
| Reach: a reply's row before its comment's, in one import | violated, so it happens | 5,553 | 13:42:50 | 13:42:51 | 1 |
| Reach: a stub merged into its comment | violated, so it happens | 18,203 | 13:42:51 | 13:42:52 | 1 |
| Reach: a deleted comment kept | violated, so it happens | 26,022 | 13:42:52 | 13:42:53 | 1 |
| Reach: an edit kept in history | violated, so it happens | 40,089 | 13:42:53 | 13:42:55 | 2 |
| Reach: a crash | violated, so it happens | 4,417 | 13:42:55 | 13:42:56 | 1 |

A violated case stops at its first trace, so its state count varies from run to run.

## Decisions

The owner's words for each decision are on
[#478](https://github.com/thompsonson/lestash/issues/478#issuecomment-7552982012).

Model review round 1, 8 Dec 2026:

- **r1.1 and r1.6, community posts: dropped.** "the first two seem like just fucking
  completely wanky what ifs … we've got 2 exports."
- **r1.7: dropped,** since B-2 answers it. "it's already answered, so I don't know why it's
  considered valid." B-2 now says "directly answers".
- **r1.2 and r1.6, history: modelled.** "rows text replace stored text only if an export is
  newer … we've got history as well, so we want that".
- **r1.3: the failure cases are described as they are,** and comments are matched by id. "I
  don't think we want to match comments by their text. We should match them by their ID. I
  think that should be a rule".
- **r1.4: state the transactions, and import nothing twice.** "we need to state whether
  we're importing via transactions and have idempotency on the data being imported so it
  doesn't get imported twice." The owner did not choose one transaction per zip; the
  model's `OneTransaction` is a modelling choice. The build uses one per comment.
- **r1.5: modelled,** since Takeout promises no order. "we need to model this if the data
  can arrive like that".
- **r1.8: each run records the model's version, start, finish and time taken,** and reports
  "violated", not "error". "we do need to track the version of a model that was run and
  when. I'd also like to track how long it took."
- **r1.9: fixed.** "I think our 1.9, yes, we need to do that."

Model review round 2, 8 and 9 Dec 2026:

- **r2.5: dropped.** "is 2.5 really an issue? Because we don't need to compare it, we just
  need to match by ID."
- **r2.3: added to B-6's open question,** with no model change: the old export is already
  marked imported, so its comments need their own mark.
- **r2.1 and r2.2: fixed.** The reachability checks now show their case, and each case's
  run is recorded above.
- **r2.6: the claim that one transaction per comment would do is dropped.**
- **r2.4: these decisions are on #478,** linked above. The first two round-1 findings, as
  shown to the owner, were r1.1 and r1.6. AllHeld gained strong fairness because an
  export can now be read again, not for r1.1.
- The owner said "Yes" to this plan on 9 Dec 2026.

Model review round 3, 9 Dec 2026, the owner's words on
[#478](https://github.com/thompsonson/lestash/issues/478#issuecomment-7553255812):

- **r3.1: dropped.** "we read exports in the order that they're done."
- **r3.2: the R-3.4 row is dropped** from the conformance list. "drop the mapping."
- **r3.3: the mechanism says the model checks B-1 to B-5, except what this README lists.**
- **r3.4: dropped.** "seems pedantic and unnecessary."
- **r3.5: dropped,** as a what-if.
