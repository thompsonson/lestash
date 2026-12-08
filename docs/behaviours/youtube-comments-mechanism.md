# YouTube comments: mechanism

How LeStash would meet [YouTube comments](youtube-comments.md), B-1 to B-6. Proposed, for
the owner's choice where alternatives are listed. The model is in
[`docs/models/youtube-comments/`](../models/youtube-comments/README.md).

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
- No later export holds the file: the 6 Nov and 13 Nov 2026 exports have no comments.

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
- Found again by `source_id`, so a second export adds nothing (B-3).

## Replies

- A reply's `parent_id` stays its video, and `in_reply_to` links it to the comment it
  answers (ontology, "a YouTube comment … has both").
- The comment it answers is the owner's own held comment, or a stub with `comment_id`.
- A stub is merged into the owner's comment once that comment is held, as LinkedIn's
  comment stubs are.

## Edits

- An export's time comes from its name, as the Takeout sync's `export_time` reads it.
- A held comment takes a row's text only when the row's export is newer than the one its
  text came from. The old text goes to item history by the existing trigger.
- A comment absent from a newer export is left as it is (B-5).

## Reading old exports

The Takeout sync never reads a zip again once it is imported. A newer `IMPORTER_VERSION`
retries only zips that held nothing it knew or that failed. The 22 Jan 2026 export was
imported for its history, so its comments wait for one of these:

- **A. Re-read every imported Takeout zip once, for comments.** Simple, but downloads
  every part again: about 25 GB across the exports on Drive today.
- **B. Re-read only the parts that hold `comments.csv`.** Each part's file list is at its
  end, read with a ranged download (about 1 MB a part), and only the matching file is
  fetched. This was tried by hand on 8 Dec 2026 and fetched the 32 KB file from the 1.4 GB
  part.
- **C. A command to import one file:** `lestash youtube comments FILE`. The owner fetches
  the file; nothing is automatic for later exports.

Recommended: B, because later exports then need nothing from the owner. Open, for the
owner to choose.

## Model

The model checks B-1 to B-5 with exports read in any order and any number of times. It
finds that each of three choices above is needed:

- found by comment id, not by text (`by-text-not-id` breaks R-3.1);
- newest export's text, not the last read (`last-read-wins` breaks R-4.2);
- stubs merged once the comment is held (`stubs-kept` breaks R-2.3).
