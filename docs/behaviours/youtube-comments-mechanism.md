# YouTube comments: mechanism

How LeStash meets [YouTube comments](youtube-comments.md), B-1 to B-5, as built in #478.
The model is in [`docs/models/youtube-comments/`](../models/youtube-comments/README.md).
The code is `importers/youtube_comments.py`.

## The data

`YouTube and YouTube Music/comments/comments.csv`, in the 22 Jan 2026 export (Drive file
`takeout-20260122T210608Z-3-001.zip`):

- 79 rows, Dec 2010 to Dec 2025, all from the owner's one channel.
- Columns: `Comment ID`, `Channel ID`, `Comment create timestamp`, `Price`,
  `Parent comment ID`, `Post ID`, `Video ID`, `Comment text`, `Top-level comment ID`.
- `Comment text` is a list of JSON parts with no brackets around it, such as
  `{"text":"…"},{"text":"@name","mention":{"externalChannelId":"UC…"}}`. 16 rows have a
  mention.
- 41 rows are replies. None of them answers another of the owner's comments in this
  export; 6 are in a thread the owner started.
- 2 rows are on community posts (`Post ID`), the rest on videos.
- Rows are newest first, so a reply's row comes before the row of the comment it answers.
  Nothing in Takeout promises an order.
- All 79 `Comment ID`s are distinct. It is the id YouTube's own API uses for a comment; a
  reply's id is its thread's id, a dot, then its own. That it stays the same from one export
  to the next is assumed from the API, and is checked when a second export with comments
  arrives.
- The 6 Nov and 13 Nov 2026 exports have no comments. The 9 Dec 2026 export
  (`takeout-20261209T182356Z-1-001.zip`) holds 138 rows, Dec 2010 to 9 Dec 2026, 71 of
  them replies, including all 79 of the 22 Jan export. Its file starts with a UTF-8 byte
  order mark, and some of its times have microseconds.

## Comments

- One item per comment: `source_type` `youtube`, `source_id` `comment:{Comment ID}`, kind
  `comment`, `is_own_content`, `created_at` from `Comment create timestamp`.
- Content is the text parts joined; a mention keeps its @name.
- Metadata keeps `video_id`, `post_id`, `parent_comment_id`, `channel_id` and the export
  it came from with that export's time.
- Parent: the video's `history:{video_id}` item, as the ontology says ("Transcripts and
  comments name `history:` as their parent", #368). A video not held gets that item
  without a watch, as a like does today.
- A comment on a community post has the post's item as parent, or a stub for the post.
- A `commented` activity on the video, at the comment's time.
- Found again by `source_id`, which holds YouTube's comment id, never by text (B-3).
- Each zip's comments are written in one transaction, and the zip is marked imported in
  the same transaction. A crash rolls it all back and the zip is read again (R-3.4).
- As built, the sync's writer (`SyncStore`) writes a zip's items in batches of up to 500
  and commits its last batch with the zip's mark. The comments come last of the items
  `parse_zip` reads, before the part's NotebookLM artifacts, so they share the mark's
  transaction when they and what follows fit in that last batch, as the 9 Dec 2026
  part's 138 do. In a zip whose comments straddle a batch, or one whose NotebookLM index
  is saved before its mark, comments can be committed before the mark.
  A crash then leaves the zip unmarked, and it is read again in full; every comment, its
  link and its stub's merge are written together, so no comment is half-written.

## Replies

- A reply's `parent_id` stays its video, and `in_reply_to` links it to the comment it
  directly answers: `Parent comment ID`, not `Top-level comment ID` (ontology, "a YouTube
  comment … has both"). The thread's first comment is kept in metadata.
- The comment it answers is the owner's own held comment, or a stub with `comment_id`:
  `youtube` / `stub:comment:{id}`. A community post not held is a stub too:
  `stub:post:{post_id}`, merged into the post's item when the post is stored.
- A stub is merged into the owner's comment once that comment is held, as LinkedIn's
  comment stubs are; `merge_item` moves the stub's links to the comment.

## Edits

- An export's time comes from its name, as the Takeout sync's `export_time` reads it.
- A held comment takes a row only when the row's export is newer than the one its text
  came from, and then records that export. When the text changes, the old text goes to
  item history by the existing trigger.
- A comment absent from a newer export is left as it is, with no "deleted" mark (B-5).
- A zip whose name gives no export time, such as an upload renamed, adds the comments
  LeStash lacks. Its text never replaces stored text, and a later export's never replaces
  its text, since neither is known to be newer.

## Reading exports

- The Takeout sync reads each zip once. `IMPORTER_VERSION` 5 retries the zips an older
  importer found nothing in, such as the 9 Dec 2026 part holding `comments.csv`.
- An export already imported is not read again for its comments: B-6 is dropped. The
  owner, 10 Dec 2026,
  [on #478](https://github.com/thompsonson/lestash/issues/478#issuecomment-7586768549).

## Model

The model checks B-1 to B-5, except what the
[model's README](../models/youtube-comments/README.md#what-is-modelled) lists, with exports read in any order and any number of times, rows
in any order, and a crash during an import. Each of three choices above is needed:

- found by comment id (`no-match-adds-a-copy` breaks R-3.1);
- a newer export's text only (`last-read-wins` breaks R-4.2);
- a merged stub's links moved to the comment (`links-left-on-stub` breaks R-2.3).

One transaction per zip, as the owner decided (model review r1.4). `rows-kept-after-crash`
checks only the states between imports, so it doesn't show that one per comment would do.
