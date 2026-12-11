# Glossary

The terms LeStash's documents use, one line each. A behaviour or design document uses
these words in these senses; a new term is added here first.

## Things LeStash keeps

- **Item:** anything LeStash keeps: a post, a video, a book, a paper, a note. One row in
  `items`.
- **Kind:** what an item is (post, video, book, paper…), worked out from its other data by
  the kind rule in `core/kinds.py`; see the [ontology](content-and-activity-ontology-design.md).
- **Paper:** an item of kind `paper`: one work the owner finds interesting, with their
  notes on it. Preprint and published versions are one paper. See
  [Papers](behaviours/papers.md).
- **Details:** a paper's title, authors with a principal author, year, identifiers and
  external links. LeStash owns them.
- **External link:** a link from an item to a document elsewhere: arXiv, a DOI, a
  publisher's page. A paper has any number of them, and none is "the" link. The owner
  calls these sources.
- **Identifier:** an arXiv id or a DOI. An optional detail. Fetching details by it, and
  spotting the same work twice, are parked. Never a paper's identity: that is its item.
- **Source:** where an item was imported from, such as arXiv, LinkedIn, a PDF folder or
  the Kobo (`source_type`, `lestash sources sync`). Not an external link.
- **History:** the saved earlier values of an item's title, author, content and metadata
  (`item_history`); a change to its `url` alone is not saved. A paper's details are versioned by it.
- **PDF version:** one of an item's PDFs, oldest first: for a paper, the clean original,
  then each annotated state. The newest is the current PDF.
- **Collection:** a list of items the owner makes. A shown collection is one switched on
  for the Kobo.
- **Activity:** something that happened to an item at a time, on the Timeline, such as
  "annotated".

## The Kobo

- **Copy:** a paper's PDF as LeStash put it on the Kobo, recorded in `item_places`.
- **Kobo book:** the Kobo's entry for a file in its library; in LeStash, an item from the
  `kobo` source, of kind `book`.
- **Pin:** ask for an item on the Kobo on its own: `lestash kobo pin`, or the item page's
  "Pinned to the Kobo" switch.
- **Unpin:** stop asking for a pinned item on the Kobo: `lestash kobo unpin`, or that
  switch off. A shown collection that holds it still asks for it. A copy already on the Kobo
  stays; LeStash never deletes a file there.
- **Annotated state:** the bytes of a copy at one snapshot, after the owner drew on it.
- **Plug-in:** the owner connects the Kobo by USB; LeStash works on it, then ejects it.
  Not a LeStash source plugin.
- **Eject:** the Kobo leaves USB mode, saves its own database, and adds new files to its
  library.
- **Snapshot:** LeStash's read-only copy of the Kobo's files at a plug-in.
- **Sync:** LeStash's import of one plug-in's snapshot, its annotated states and its Jelu
  update.

## Shares

- **Share:** a link, text or file the owner sends to LeStash from another app or the
  capture dialog. Saved as an item of source `share` until LeStash knows what it is.
- **YouTube post:** a community post on a YouTube channel, at `youtube.com/post/…`: text
  and images. An item of kind `post` from the `youtube` source. See
  [YouTube post shares](behaviours/youtube-post-shares.md).
- **Text in the images:** the words in an item's images, read once by Claude vision and
  kept with the item, so search finds them.
- **Image grid:** the item page's square previews of an item's images, used when it
  shows four or more.
