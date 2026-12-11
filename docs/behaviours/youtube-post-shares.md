# YouTube post shares

**Status:** proposed in #489; the owner agreed the behaviours and the mock-ups on
11 Dec 2026. Each behaviour is `evolving` until the owner's walkthrough settles it.

## Problem

The owner shares YouTube community posts into LeStash. A shared `youtube.com/post/…` link
is stored as a bare link: no author, no text, no images. In the case that prompted this,
the post's content, a list of GitHub repositories, is only in its 10 images, so search
can't find it.

## Terms

The shared terms are in the [glossary](../glossary.md): item, kind, share, YouTube post,
text in the images, image grid. A Person is as in the
[ontology](../content-and-activity-ontology-design.md).

## Behaviours

### B-1 — A shared post is a YouTube post

- **Observed behaviour:** sharing a YouTube community post's link makes its item a
  YouTube post: the post's text as content, its channel as author, and the share's own
  title kept.
- **Done when:** the item is of kind `post` from YouTube, holds the post's text, and is by
  the post's channel.
- **Settled in:** #489, 11 Dec 2026.
- **Mechanism lives in:** [mechanism, The post](youtube-post-shares-mechanism.md#the-post).
- **Rules:**
  - R-1.1 (example): sharing `youtube.com/post/<id>?si=…` gives an item of kind `post`,
    with the post's text, author the channel, address the post's without tracking.
  - R-1.2 (invariant): the share's title, note and time stay the item's; an untitled share
    takes the post's first line as its title.
  - R-1.3 (example): the channel is a Person, named as the post's author ("by" and the channel's name).
  - R-1.4 (safety): a post LeStash already holds, such as one viewed in a Takeout export,
    stays one item: the share joins it, and the share's time is on the Timeline. The held
    item keeps its title and notes; the share's title and note are added to them.
  - R-1.5 (example): a stub for the post, made by a comment on it, is merged into it.
  - R-1.6 (experience): the item page's header reads
    `Post · YouTube · Shared 11 Dec 2026 · by Brevin & KD · open original`.

### B-2 — The post's images are the item's files

- **Observed behaviour:** the post's images are stored as the item's files, in the post's
  order.
- **Done when:** each image of the post is a stored image of the item.
- **Settled in:** #489, 11 Dec 2026.
- **Mechanism lives in:** [mechanism, Images](youtube-post-shares-mechanism.md#images).
- **Rules:**
  - R-2.1 (example): a post with 3 images gives the item 3 stored images, image 1 first.
  - R-2.2 (liveness): an image that failed to download is fetched by a later run; images
    already stored aren't fetched again.

### B-3 — The text in the images is read once

- **Observed behaviour:** the text in the post's images is read once and kept with the
  item, so search finds it.
- **Done when:** a search for a word only in an image finds the item, and reading again
  sends no image already read.
- **Settled in:** #489, 11 Dec 2026.
- **Mechanism lives in:** [mechanism, Text in the images](youtube-post-shares-mechanism.md#text-in-the-images).
- **Rules:**
  - R-3.1 (example): each image's text is kept with the item, by image number.
  - R-3.2 (example): a search for a word only in an image finds the item.
  - R-3.3 (safety): an image read at the current version is never sent to be read again.
  - R-3.4 (liveness): images not read, because no API key was set, are read by a later
    run, and nothing half-read is written before then.
  - R-3.5 (invariant): the item holds one copy of the text in its images, however often
    they are read.

### B-4 — Four or more images show as a grid

- **Observed behaviour:** an item with four or more images shows them as a grid of
  square previews; tapping one opens it full size. Other items look as they do now.
- **Done when:** the page of an item with 4 or more images shows the grid, and one with
  fewer shows its images as before.
- **Settled in:** #489, 11 Dec 2026: option B of the mock-ups.
- **Mechanism lives in:** [mechanism, The item page](youtube-post-shares-mechanism.md#the-item-page).
- **Rules:**
  - R-4.1 (experience): 10 images show as square previews, three across at 400 px and
    six across at 1200 px.
  - R-4.2 (example): tapping a preview opens that image full size.
  - R-4.3 (example): an item with 3 images shows them as before.
  - R-4.4 (experience): the text in the images is under the images, closed, as "Text in
    the images (10 images, read 11 Dec 2026)", with one paragraph "Image n: …" for each image
    with text; the post's text above doesn't repeat it.

### B-5 — A post that can't be fetched stays a link

- **Observed behaviour:** if the post can't be fetched, the share keeps its link, as
  today.
- **Done when:** a failed fetch leaves the share as it was saved.
- **Settled in:** #489, 11 Dec 2026.
- **Mechanism lives in:** [mechanism, The post](youtube-post-shares-mechanism.md#the-post).
- **Rules:**
  - R-5.1 (safety): a page that can't be read, or holds no post, changes nothing; the
    reason is logged.
  - R-5.2 (safety): a share of any other link is never fetched as a post.

### B-6 — The shares already held are fetched once

- **Observed behaviour:** the shares of YouTube posts already held are fetched once.
- **Done when:** after `lestash youtube fetch-posts`, no share of a post's link remains,
  except one whose post can't be fetched.
- **Settled in:** #489, 11 Dec 2026: "fetching the three older shares once".
- **Mechanism lives in:** [mechanism, Shares already held](youtube-post-shares-mechanism.md#shares-already-held).
- **Rules:**
  - R-6.1 (example): the command turns each held share of a post into the post; run again,
    it fetches nothing.
  - R-6.2 (safety): `--dry-run` lists what it would do and changes nothing.

## Not in scope

- A post's poll, quiz or video attachment: only its text and images.
- Comments under the post: the YouTube comments import (#478) holds the owner's own.
- A full-size image viewer inside the app: a preview opens the image as a link does.
