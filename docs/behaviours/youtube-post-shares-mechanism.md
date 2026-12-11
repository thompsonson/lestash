# YouTube post shares: mechanism

How LeStash meets [YouTube post shares](youtube-post-shares.md), B-1 to B-6, as built
in #489. The code is `lestash_youtube/posts.py`; the page is
`app/src/js/objects/item/page.js` and `legacy.js`.

## The post

- The YouTube Data API has no endpoint for community posts. The post's public page,
  `https://www.youtube.com/post/<id>`, embeds it in `ytInitialData`. Its
  `backstagePostRenderer` holds `authorText`, `authorEndpoint.browseEndpoint.browseId`
  (the channel id), `contentText.runs` (a link run keeps its text) and
  `backstageAttachment`. No sign-in is needed; the request sends a browser's user agent
  and consent cookies, so a European request isn't sent to the consent page.
- When the app saves a share (`POST /api/items`, source `share`) whose address is a post,
  the server answers first, then fetches the post as a background task. The share is
  stored before anything is fetched, so a failure loses nothing (B-5).
- The page is fetched with no write open. Then one `write_transaction` turns the share
  into the post: `source_type` `youtube`, `source_id` `post:<id>`, metadata
  `source_subtype` `post` (so its kind is `post`) and `source` `share`. Its id, title,
  note, time, place and activities stay. Content is the post's text, after the share's
  note when it has one.
- A held `post:<id>` item, such as one Takeout's history made, takes the share in instead:
  its text and channel are updated, it keeps its title and notes, the share's note is
  added to its notes and the share's title kept as `shared_title`, as a paper already
  held does; then `merge_item` moves the share's links,
  activities, tags and collections onto it and deletes the share.
- A comment stub `stub:post:<id>` (YouTube comments, R-1.3) is merged into the post.
- The channel becomes a Person through `link_agents`, from `channel_id` and
  `channel_url`, as a video's channel does; the page shows it as "by" and the channel's name.
- A page that can't be fetched, or holds no post with that id, leaves the share as it is
  and logs a warning.

## Images

- Each image's largest thumbnail is downloaded with no write open, saved with
  `save_media_file`, then recorded in one write as an `image` row, `source_origin`
  `youtube-post`, at its position, and adopted into the file store.
- The image addresses are kept in `metadata.post_images`, so a run can fetch an image
  whose download failed. An image already stored, by address, isn't fetched again.

## Text in the images

- One Claude vision call per image, with the model and API key the PDF handwriting OCR
  uses (`core/pdf_enrich/ocr.py`: `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY`). One call per
  image keeps each read independent: one failure loses one image's text, and only the
  images not yet read are sent again.
- Cost per post: one call per image. With `claude-sonnet-4-6` at $3 / $15 per million
  input / output tokens, a 1080 px square image is about 1,600 input tokens and its text
  up to a few hundred output tokens: just under $0.01 an image, under $0.10 for a
  10-image post.
- Each read is kept in `metadata.image_text` as `{image, media_id, text, version}`, with
  `image_text_read_at`. An image read at `IMAGE_TEXT_VERSION` is not sent again (R-3.3).
- The text is also written into the content, after the line `<!-- text in the images -->`,
  as "Image n: …" lines, so full-text search and embeddings find it (R-3.2). A new read
  replaces that section (R-3.5). No schema change.
- Without an API key nothing is written, and `fetch-posts` reads the images later (R-3.4).
  The server's unit sets no key today, so a share's images are read by that command.

## The item page

- `cleanContent` drops everything from the marker on, so the post's text shows alone.
- `imageTextHtml` draws a closed `<details>` from `metadata.image_text`, under the images,
  only when some image has text.
- The gallery takes the class `grid` when it shows four or more images: CSS grid,
  `repeat(auto-fill, minmax(110px, 1fr))`, at most 760 px wide, square previews with
  `object-fit: cover`. Each preview is a link to the stored image with `target="_blank"`,
  which the app opens in the system browser; the app has no image viewer of its own.
- The header says "Shared" and the date for a post made from a share: its date is the share's.
- `scripts/check_post_grid.py` checks B-4 at 400 and 1200 px.

## Shares already held

- `lestash youtube fetch-posts` finds each share whose address is a post (B-6) and turns
  it into the post as above. Then it fetches any image still missing, and reads the text
  in any image not yet read. `--dry-run` lists all three and changes nothing.
- A share whose post can't be fetched stays a share, so the next run tries it again.

## Model

None. Turning a share into its post is a one-shot enrichment of one item, with no
lifecycle, retry state or work running at once beyond what each step's idempotence
covers.
