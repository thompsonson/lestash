# YouTube comments

**Status:** proposed, for the owner's review. Every behaviour is `evolving` until the
owner settles it.

## Problem

The owner comments on YouTube videos. LeStash holds the videos the owner watched and
liked, but none of the owner's comments. Those comments are the owner's own words about
what they watched, and they belong beside the videos.

The YouTube Data API can't list the comments one person wrote. Google Takeout can: its
`YouTube and YouTube Music/comments/comments.csv` holds every comment the owner wrote. The
22 Jan 2026 export holds 79 of them, from Dec 2010 to Dec 2025, and 41 of them are
replies. LeStash already imported that export's watch and search history, but not its
comments.

The owner, 8 Dec 2026, in session: "let's model this, document any behaviors as needed,
and create an issue for it." Tracked in #478.

## Terms

The shared terms are in the [glossary](../glossary.md): item, kind. Stubs and links are as
in the [ontology](../content-and-activity-ontology-design.md): a stub is an item for
something LeStash doesn't hold, and `in_reply_to` links a reply to what it answers.
An export is one Google Takeout export, in one or more zip parts on Drive.

## Behaviours

### B-1 — The owner's YouTube comments are in LeStash

- **Observed behaviour:** each comment in a Takeout export is an item of the owner's own,
  of kind `comment`, under the video it is on.
- **Done when:** every row of every `comments.csv` LeStash has read is a comment item, and
  the video's page lists it.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Comments](youtube-comments-mechanism.md#comments).
- **Rules:**
  - R-1.1 (example): The owner's comment on video `Mu4uVd4Rbf4` on 27 Dec 2025, "Iiuc
    Italian was designed as well…", is an item under that video.
  - R-1.2 (invariant): Every comment's video has an item, even a video the owner never
    watched.
  - R-1.3 (example): A comment on a community post is under that post's item, or a stub for
    the post when LeStash doesn't hold it.
  - R-1.4 (liveness): Once every export has been read, every comment in any of them is held.

### B-2 — A reply knows what it answers

- **Observed behaviour:** a reply shows the comment it directly answers, whether that
  comment is the owner's own or someone else's. That is the comment it was written under,
  not the first comment of its thread.
- **Done when:** each reply links `in_reply_to` the comment it directly answers, whatever
  order the rows come in.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Replies](youtube-comments-mechanism.md#replies).
- **Rules:**
  - R-2.1 (example): A reply to someone else's comment links to a stub for that comment.
  - R-2.2 (invariant): A reply's link reaches an item: the comment it answers, or that
    comment's stub.
  - R-2.3 (safety): No stub stands for a comment LeStash holds. A stub is merged into the
    owner's comment once that comment is held, whichever was read first, and the replies
    linked to the stub then link to the comment.

### B-3 — One comment is one item

- **Observed behaviour:** a comment held in several exports is one item.
- **Done when:** reading a second export that holds the same comments adds none of them
  again.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Comments](youtube-comments-mechanism.md#comments).
- **Rules:**
  - R-3.1 (safety): There is at most one item per comment.
  - R-3.2 (safety): Reading an export again changes nothing.
  - R-3.3 (invariant): A comment is found by YouTube's comment id, never by its text.
  - R-3.4 (safety): An import that stops partway leaves no comment half-written, and the
    export is read again in full.

### B-4 — An edited comment has its newest text

- **Observed behaviour:** a comment the owner edited on YouTube has the text of the newest
  export, and its older text is in the item's history. A row's text replaces the stored
  text only when the row's export is newer.
- **Done when:** after reading two exports in either order, the comment has the newer
  export's text.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Edits](youtube-comments-mechanism.md#edits).
- **Rules:**
  - R-4.1 (example): The owner edits a comment between two exports, and LeStash reads the
    newer one first. Reading the older one afterwards leaves the newer text.
  - R-4.2 (invariant): A comment's text is from the newest export read that holds it.
  - R-4.3 (safety): Every text a comment has had in LeStash is its current text or in its
    history.

### B-5 — A comment deleted on YouTube stays in LeStash

- **Observed behaviour:** a comment the owner deleted on YouTube stays in LeStash.
- **Done when:** reading an export that lacks a held comment leaves that comment as it was.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Edits](youtube-comments-mechanism.md#edits).
- **Rules:**
  - R-5.1 (safety): A comment once held stays held.
- **Open:** whether LeStash marks a comment that a newer export lacks as deleted on YouTube.

### B-6 — An export already read gives up its comments

- **Observed behaviour:** the comments in the 22 Jan 2026 export reach LeStash, though
  LeStash read that export before it knew about comments.
- **Done when:** the 79 comments are held, with no new export requested.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Reading old exports](youtube-comments-mechanism.md#reading-old-exports).
- **Rules:**
  - R-6.1 (example): After the change, the 79 comments from the 22 Jan 2026 export are
    held.
- **Open:** how LeStash reads an export it has already imported. The mechanism doc lists
  the choices. That export is already marked imported for its watch history, so the
  choice must also record that its comments were read. Otherwise a crash partway through,
  or a second read, isn't covered by R-3.4.

## Not in scope

- Live chat messages (`live chats.csv`) and clips (`clips.csv`): separate data, not
  comments.
- Linking a mentioned channel to a person: the comment keeps the @name as text. The name
  linker is tracked in #248.
