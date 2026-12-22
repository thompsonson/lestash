# UX Object Model — an ORCA pass over the ontology

Status: decisions taken 11 Nov 2026 (see "Decided"). Tracked in #268 (waypoints U1–U7). ORCA round 2 proposed 11 Nov 2026, closing with your walkthrough. ORCA round 3 (suggested themes) proposed 26 Nov 2026, closing with your walkthrough. ORCA round 4 (intentions) proposed 29 Nov 2026, closing with your walkthrough. Refs #257, #222.

## Why

The web app is a feed of identical cards, sorted by source.
The ontology (`content-and-activity-ontology-design.md`) now says what things are, who made them, what you did, and how they link.
The app shows little of that, so the walk-through of 11 Nov 2026 found pages that stack, lists that hide what each row is, and no way to reach a person.

This document designs the screens from the ontology, not from the sources.

## Method

- **ORCA**, from Object-Oriented UX (Sophia Prater): Objects, Relationships, Calls to action, Attributes.
- This is round one, *discovery*: name the objects, map how they relate, list what you do with them and what they hold.
- Each object gets one **card** (how it looks in a list) and one **page** (its own address).
- Cards are kept, but each object and kind gets its own card face. One card for everything is the problem, not cards.
- Supporting sources: faceted navigation (Marti Hearst, *Search User Interfaces*); entity pages and backlinks (Wikipedia, IMDb, Obsidian); Nielsen's heuristics for the findings.
- Counts below are from the live database on 11 Nov 2026, read-only.

## How a screen is built (adopted 2 Dec 2026)

Any new or changed screen goes through six steps; steps 2 and 5 are where you see it.

| Step | What happens | Your part |
|---|---|---|
| 1. ORCA | Objects, relationships, calls to action and attributes, written in this document. | Read it. |
| 2. Mock-ups | Each new or changed screen, at phone (400 px) and desktop (1200 px) width, on a private review page. | Comment or approve, before any code. |
| 3. Build | The pull request, built to the approved mock-ups. | None. |
| 4. Review rounds | `review-round run`, as for any change. | Decide repeated findings. |
| 5. Review page | Screenshots of the build from a test server, beside the mock-ups, with every open decision. | Decide; then the merge ask. |
| 6. Walkthrough | Your think-aloud walkthrough, which closes the ORCA round. | Walk it. |

- **Mock-ups:** draw them with the app's own styles where they exist, so they show what will ship.
- **Test server:** run the branch with `HOME` pointed at a test folder, never against the live database.
- **Screenshots:** take them with Playwright, at the same two widths.
- **Review pages stay private:** they may show your own data, so they never go into this repository.
- **Redraws:** something you didn't do, such as a reconnect, must not redraw a page or lose an edit in progress. After your own change, a page may redraw from the server, even if that drops a half-done edit elsewhere on it.
- **How pages keep that rule:** through the router, as "How a page redraws" at the top of `app/src/js/router.js` says (#459). `scripts/check_redraws.py` checks it on every page.
- **A change of plan:** when review rounds change a screen, the review page shows the new screenshots before the merge ask.
- **Why:** #451 went from the ORCA round straight to code, so its review page was the first time the screens were seen.

## O — Objects

| Object | What it is to you | Ontology | Count |
|---|---|---|---|
| **Item** | Anything you keep: a post, a book, a paper, a video, a chat, a notebook, a note | `items` | 104,864 (26,104 of them parts of another) |
| **Person** | Someone or something that makes or receives items: a person, a channel, a group, an AI | `people` | 18,781 (590 people, 18,187 organisations, 1 group, 3 software) |
| **Activity** | Something you did at a time: watched, liked, prompted, searched | `activities` | 85,754 over 2,196 days |
| **File** | A recording, PDF, slide image or book file that an item holds | `item_media`, `blobs` | 4,703 |
| **Topic** | A subject you tag items with | `tags` | 23 |
| **Collection** | A set of items you put together, with a description, in a reading order | `collections`, `collection_items` | 25 (14 Nov 2026) |

Not objects, and why:

- **Link** is a relationship between two items, so it lives in R.
- **Account** (`person_identities`) belongs inside Person; you never browse accounts alone.
- **Source** is configuration: connect, sync, see errors. It moves to Settings.
- **Day** is a view of Activities, not a thing of its own. It still gets an address, `/day/<date>`.

### Item kinds

An item's kind decides its card face and the extra section on its page.
`items.kind` (migration 24) holds it, generated from source and metadata by `core/kinds.py`.
The 21 kinds, where each comes from, and which kinds each link joins: `content-and-activity-ontology-design.md`, "Item kinds".

| Kind | Where it comes from | Extra on its page |
|---|---|---|
| Post | LinkedIn, Bluesky, Micro.blog | Thread of replies; cross-posts |
| Comment / reply | LinkedIn, YouTube | The post it answers, in place |
| Reaction | LinkedIn likes | Never a page of its own; grouped on its post |
| Message, invitation | LinkedIn | Conversation |
| Video | YouTube (71,673) | Player; transcript; how often you watched it |
| Book | Kobo, Audible, Jelu | Files; highlights, clips, notes, bookmarks as parts |
| Paper | arXiv | Authors; papers that cite or are cited |
| Chat | Claude, Gemini, Mistral, Claude Code | Turns, with who spoke |
| Notebook | NotebookLM (55) | Sources (`derived_from`); generated artifacts by type |
| Generated artifact | NotebookLM: slides 98, infographic 72, audio overview 32, explainer video 21, app 13 | Player or slides beside the text; link up to its notebook |
| Document | Google Drive (351), web pages, PDFs | File viewer |
| Note | Voice notes, typed notes | Recording; what it annotates |
| Email thread | Gmail | Messages in order |
| Stub | Something named but not held (1,149) | "Not in LeStash" and where it lives |

## R — Relationships

Read each row as "an [row] … [column]".

| | Item | Person | Activity | File | Topic | Collection |
|---|---|---|---|---|---|---|
| **Item** | has parts / part of (26,104); replies to (895); references (883); cross-post of (76); built from; same as; similar to (W4) | made by: author 27,667, creator 62,207, narrator 43, publisher 38; sent to 5; mentions 457 | was done to it (85,754) | has files (4,703) | is about | is in |
| **Person** | made, voiced, published, received, is named in | same person as (accounts) | did (you, and others' likes) | — | — | — |
| **Activity** | was done to one item; in the context of another (a Gemini prompt using a notebook) | done by | on the same day as | — | — | — |
| **File** | belongs to an item | — | — | versions of | — | — |
| **Topic** | tags items | — | — | — | — | — |
| **Collection** | holds items, in order, with notes | — | — | — | — | — |

What this means for screens:

- Every cell with a count needs a place on both objects' pages, labelled by its relationship.
- Inverse names follow the ontology: "referenced by", "replies", "source of", "original".
- Item ↔ Item is the richest cell, but today it shows only as "N children" and "Similar items".

## C — Calls to action

✓ exists today, ✗ missing.

| Object | Actions |
|---|---|
| Item | ✓ open; ✓ one main action by kind: a reply opens the post it answers, a video plays, else open original (#323); ✓ Add: note, new link (a page or video not yet in LeStash; a YouTube link becomes the video; a Drive document is imported under the link), images (each its own item, one caption for all, dated when taken), files (PDF, web page, text or Markdown, one or more, each its own item, saved in the order shown) — all under it and saved like a share (#357), link to item, tag, collection; ✓ Go: the post it answers or its parent, its day, the original; ✓ More: edit, history, copy text, copy link, share to Micro.blog (your own, not replies); ✗ play from a transcript time |
| Person | ✗ open; ✗ see their items by role; ✗ see your activity with them; ✗ name an unnamed account; ✗ merge two that are the same; ✓ open profile (only for you) |
| Activity | ✗ open the day; ✗ filter by verb; ✓ (indirect) open the item |
| File | ✓ play or open; ✗ download; ✗ jump to a slide; ✗ see which items share it |
| Topic | ✓ filter the feed; ✗ open a topic page; ✗ rename or merge |
| Collection | ✓ create, edit, add, remove; ✓ open; ✓ reorder (#317); ✓ show on Kobo (#315); ✗ remove from its page |

## A — Attributes

| Object | Core content | Metadata | Sort and filter by |
|---|---|---|---|
| Item | title, text, transcript | kind, source, date, held or stub, own or others' | kind, person, date, topic, collection, source, own |
| Person | name | kind, accounts, is you | kind, number of items, last seen |
| Activity | verb, item | time, source, context item | verb, date, item kind |
| File | the file | type, size, version, extracted-text tool | type |
| Topic | name | number of items | name, size |
| Collection | name, description, items in order | number of items, updated, on the Kobo or not, Kobo status, last written | updated, name |

## Navigation

Top level, by object, not by source:

| Place | Address | What it shows |
|---|---|---|
| Search | `/search?q=…&kind=…` | Results as kind cards, with facets: kind, person, date, topic, source |
| Timeline | `/day/<date>`, `/` | Your activities and new items, newest day first |
| Library | `/library?kind=book` | Items by kind: Books, Papers, Videos, Notebooks, Posts, Chats, Notes |
| People | `/people`, `/people/<id>` | People by kind and by how much they appear |
| Collections | `/collections/<id>` | As now |
| Item | `/items/<id>` | The item page below |
| Settings | `/settings/…` | Sources, Stats, Debug, connections |

- One router reads the address and shows exactly one page. This is what fixes #257.
- Every page has the top bar; Back is the browser's, plus "up" to the parent where there is one.
- On a phone: a bottom bar with Search, Timeline, Library, People; Collections and Settings under a menu.

## Wireframes

Illustrative: the layout is the proposal; titles, dates and counts are examples.

### Item page — a notebook

```
┌───────────────────────────────────────────────────────────────┐
│ LeStash   Search  Timeline  Library  People  Collections   ⚙ │
├───────────────────────────────────────────────────────────────┤
│ Library › Notebooks                                           │
│ ▣ Reliable Code Generation via Dual-State Neuro-Symbolic Arch.│
│   Notebook · NotebookLM · 21 Jan 2026 · by You                │
│   [Tag] [Collection] [Note] [Link] [Open in NotebookLM] [⋯]   │
├──────────────────────────────────────┬────────────────────────┤
│ Generated (10)                       │ Built from (9)         │
│ ▶ Audio overview   Fixes AI Code…  4m│  ▤ README.md  (web)    │
│ ▶ Audio overview   Bounding AI…    6m│  ▤ Masters report (pdf)│
│ ▶ Explainer video  A Perfect System  │  ▤ 3 images            │
│ ▦ Slides           …          12 pp  │  ◌ 2 not in LeStash    │
│ ▦ Infographic      Fiabilité… (fr)   │                        │
│ ◇ App              Flashcards        │ Your activity          │
│                                      │  prompted Gemini with  │
│ Chats (1) · Notes (0)                │  it · 3 Feb 2026       │
│                                      │                        │
│ Referenced by (4)                    │ Topics  atomicguard    │
│  ¶ Post  "Own your decisions…"       │ In  Formal Agents      │
└──────────────────────────────────────┴────────────────────────┘
```

### Item page — an audio overview

```
│ Library › Notebooks › Reliable Code Generation…   (up link)    │
│ ▶ AtomicGuard Fixes AI Code Hallucinations                     │
│   Audio overview · 4 min · English · Short · two hosts         │
│ ┌──────────────────────────────────────────────────────────┐   │
│ │ ▶ ━━━━━━━━━○──────────────  1:02 / 4:21   (stays on top)│   │
│ └──────────────────────────────────────────────────────────┘   │
│ Prompt: "Make a down to earth summary of how the framework…"  │
│                                                                │
│ Speaker 1  0:00  You know that feeling? …       (time = seek)  │
│ Speaker 2  0:03  code and it spits out …                       │
```

- Settings shown in words ("Short", "two hosts"), not `EPISODE_LENGTH_SHORT`.
- The title appears once.

### Item page — a post with its thread

```
│ ¶ Own your decisions. I don't mean accountability…            │
│   Post · LinkedIn · 20 Jan 2026 · by You                      │
│   ♥ 14 people reacted  ▸ (opens the list, each a person link) │
│                                                                │
│ Thread (9), oldest first                                       │
│  You           20 Jan  I'd like to invoke the wisdom of …      │
│    ↳ A contact 20 Jan  …you may be waiting some time …         │
│    ↳ You       21 Jan  that's a fire hose of insight …         │
│                                                                │
│ Mentions  4 people · Cross-posted to  Bluesky                  │
```

- Replies don't repeat the post's first line.
- Reactions are one line, not 14 cards; unnamed accounts read "a LinkedIn member", with a "name them" action.

### Person page

```
│ ● <Name>                                    Person · 3 accounts│
│   LinkedIn · YouTube · arXiv            [Merge…] [Rename]      │
├───────────────────────────────────────────────────────────────┤
│ Made        Papers 3 · Videos 12 · Posts 40                    │
│ With you    replied to your posts 9 · reacted 14 · mentioned 2 │
│ Your activity  watched 12 of their videos · last 4 Nov 2026    │
│                                                                │
│ [cards of their items, filtered by the chips above]            │
```

- The same page serves a channel (organisation) and an AI (software); sections hide when empty.
- Your own page is "You", reached from the top bar.

### Timeline — one day

```
│ ‹ Mon 10 Nov 2026 ›                         [verbs ▾] [kinds ▾]│
│ 09:12  watched   ▶ Video   Anthropic Replaced Git…             │
│ 09:40  prompted  ✦ Chat    Gemini · used notebook "Reliable…"  │
│ 11:05  new       ¶ Post    You on LinkedIn                      │
│ 14:30  liked     ▶ Video   …                                   │
│ … 74 watches folded: "watched 61 videos" ▸                     │
```

- Busy verbs fold into one line, so a day of watching doesn't bury the rest.

### Library — books

```
│ Library   Books (121) Papers Videos Notebooks Posts Chats Notes│
│ [person ▾] [topic ▾] [date ▾] [held ▾]          sort: recent ▾ │
│ ▤ Build a Large Language Model (From Scratch)                  │
│   Book · epub · by <author> · 11 Oct 2024 · 0 highlights       │
│ ▤ Neural Networks for Beginners                                │
│   Book · 75 highlights                                         │
```

- Filters are applied by the server before paging, so each page is full (the 3-of-20 bug).

## Card faces

Every card has the same frame: type icon, title, one line of who and when, one line of what's inside.

| Kind | Second line | Third line |
|---|---|---|
| Post | source · date · by | 9 replies · 14 reactions |
| Comment | "on" parent title · date · by | first line of the comment |
| Video | channel · date | watched 3 times · transcript |
| Book | author · format | 75 highlights · files |
| Notebook | date | 9 sources · 10 generated |
| Generated artifact | its notebook · type | length or pages |
| Chat | AI · date | 12 turns |
| Person | kind · accounts | 40 items · last seen |
| Stub | "not in LeStash" · where | what links to it |

Cards are links (`<a>`), so the keyboard reaches them.

## Walk-through findings this design covers

| Finding (11 Nov 2026) | Covered by |
|---|---|
| Pages stack; address and page disagree (#257) | One router, one page per address |
| No way out of an item but Back | Top bar on every page; "up" to parent |
| Filtered feed pages nearly empty | Server-side filters before paging |
| Children don't say what they are | Kind card faces |
| No link from an artifact up to its notebook | Breadcrumb and "up" |
| Player below the transcript; times don't seek | Sticky player; times are seek links |
| Raw enums | Settings shown in words |
| Comments read backwards, repeat the post | Thread view, oldest first |
| Reactions as cards; URNs as names | Grouped reactions; unnamed accounts worded |
| No person page | Person page |
| Sources tab is settings | Sources in Settings; Library by kind |
| Half a phone screen is chrome | Bottom bar, filters folded |
| Cards not reachable by keyboard | Cards as links |
| Searches not in the address | `/search?q=…` |

Left for separate work: search ranking of near-empty sessions; speaker splits in fast exchanges; contrast just under 4.5:1.

## Gaps behind the screens

- **Item kind:** a `kind` derived once in `core/enrichment.py`, shared by CLI and server.
- **API:** `GET /api/people`, `GET /api/people/{id}` (items by role, activity), `GET /api/activities?date=…` (timeline), facet counts for search and library.
- **Feed filters** applied in SQL before `LIMIT`.
- **Reactions** returned as counts with their parent, not as items in lists.
- **Unnamed accounts** need a display rule and a "name them" action.

## Decided (11 Nov 2026)

### Library shelves

- Books, Papers, Videos, Notebooks, Posts, Chats, Notes.
- Shelves sort by what a thing *is*. Each item sits on one shelf: an exact scheme, in Rosenfeld and Morville's terms.

### Themes are not a shelf

- A theme cuts across shelves: a paper, a video and a notebook can share one. That is an ambiguous, topic scheme, so it gets its own place beside the shelves.
- **Collections and themes** is that place:
  - your collections, made by hand, as now;
  - *suggested themes*, inferred from the item vectors, shown as suggestions you can keep as a collection or dismiss.
- Suggested themes build on W4 (#219, related items as `suggested` links), so they come after it.
- As built (#266, 17 Nov 2026):
  - A theme is a community (Louvain, fixed seed) in the related-items graph: every `related` link not rejected. It needs 4 or more items from 2 or more sources.
  - Its name is the three most distinctive words in its items' titles (an item without one uses its text's start), against the other themes' (TF-IDF). Words two or more items share come first; no LLM.
  - `themes` (migration 34) holds each theme's items, and its status: `suggested`, `kept` (with its collection) or `dismissed`.
  - `lestash db themes` runs after `lestash db relate`. Each run replaces the suggestions; a theme found again with the same items keeps its id. A group with half or more of its items in a kept or dismissed theme is left out.
  - Collections and themes lists your collections, then Suggested themes, each with its items, "Keep as a collection" and "Dismiss".
  - On a copy of the live database: 45 themes from 983 related items, in about 2 s. Among them "LLMs, reasoning, In-context" (95 items), "Zero-RL, Reinforcement, LUFFY" (51) and "Reliable, Dual, Dual-State" (41).
  - ~~A kept theme is a collection per question, step 2 of the reading loop (#338, #340).~~ Replaced on 27 Nov 2026: a kept theme is its own object, with your view, questions, positions and any number of collections. See "Themes, questions and positions" in [`content-and-activity-ontology-design.md`](content-and-activity-ontology-design.md).

### Channels

- A channel is its own object on screen: **Channel**, beside Person and AI.
- Underneath it stays a `people` row of kind `organization`; no new table.
- They share one page, **People**, with a switch: People · Channels · AI. Each has its own card and page sections, such as "videos" and "you watched" for a channel.

### A channel is anything that publishes a series

- Not only YouTube: a blog, a podcast, a newsletter or a mailing list is a channel too.
- A channel is two things at once:
  - an agent that publishes (`schema:Organization`, ActivityStreams `Service` or `Group`);
  - a series of works (`schema:CreativeWorkSeries`, with `Blog` and `PodcastSeries` under it).
- So a channel page shows who it is, and its works newest first.
- **Following** is a relationship from you to a channel, with a date: YouTube subscriptions today; blog, podcast or newsletter feeds later.
- Gaps:
  - subscriptions aren't stored as relationships yet; the YouTube plugin names them, but no `subscribed` activity or link exists;
  - blogs need a feed source (RSS or Atom) when you start following any.

### Home is the Timeline

- `/` opens today on the Timeline, with the search box at its top.

### The Feed goes

- Its job, "what's new", becomes the Timeline's "added" entries, so a new item shows on the day it arrived.
- Industry practice for activity streams, followed here:
  - **Aggregate** repeated activity by verb, object kind and time: "watched 61 videos" as one line that opens. Stream's aggregated feeds group by such a key, with a count and a few examples.
  - **Group by day**, with day and month steps. Lifelog studies find a yearly scale useless for minute-level data (Teraoka) and that people cope with about 10 landmarks at a glance (Chen and Jones).
  - **Pair the timeline with search** (LifeLens 2.0), so you can jump or narrow.
  - **Landmarks:** your own posts, notes and new notebooks stand out; watches and likes fold.
- Feed filters (source, own, subtypes) become Timeline filters: verb and kind.

### Order of work

Decided by engineering, since each step needs the one before:

1. Router and top bar; fixes #257. Server-side filters before paging.
2. Item kinds and card faces; the item page (related, who, when); threads; grouped reactions.
3. Timeline as home; the activities API; aggregation by day.
4. People · Channels · AI; their pages and API.
5. Library shelves with facets.
6. Phone layout: bottom bar.
7. Suggested themes, after W4 (#219).

Each step ships on its own and is walked through before the next.

## Look and feel (11 Nov 2026)

The layout held up in the walk-through; the look did not. These are the choices, each a setting where taste differs.

- **Themes:** chosen in Settings, kept on the device. Nord is the default. Also Automatic (Nord, light or dark as the system is), Catppuccin, Rosé Pine, Gruvbox, Tokyo Night, Solarized, and LeStash's earlier colours. Every theme sets the same tokens (`css/themes.css`), and `scripts/adhoc/theme-contrast.mjs` checks them: 4.5:1 for text, 3:1 for icons.
- **Density:** compact by default; comfortable is the option.
- **Type:** sans-serif by default; serif for reading, or monospace throughout.
- **Rows, not boxes:** a list row has a tile on its left: the cover or thumbnail where there is one, else the kind's icon on its colour. Each kind takes one of the theme's eight colours.
- **The item opens over its list:** a sheet sliding up on a phone, a panel on the right on a wider screen. The list keeps its place; Back, Escape, the backdrop or a swipe down closes it. An item opened from a link is a whole page.
- **Show what differs, fold what repeats:** a chat's prompts fold under one Timeline line that opens to what you asked; replies show each author's initial, their name once per run, and mark whom they answer; a part's row in its parent's page leaves the parent out.
- **You are named, not "You":** bylines say "by Matt", from your person's short name, which you set on your page. Sentences addressed to you keep "you" ("You watched 466 of their videos (502 times), since Jan 2022").

## ORCA round 2 (11 Nov 2026)

Round 1 found the objects and drew the screens; U1–U6 built them.
Round 2 does the ORCA steps round 1 skipped, using what the built app and its first walkthrough showed:

1. a second discovery of objects;
2. a relationship audit, both ends;
3. the actions matrix in full;
4. ranking per object;
5. an object guide;
6. your think-aloud walkthrough, which closes the round.

Everything below is **proposed** until the walkthrough confirms or changes it.
Counts are from the live DB on 11 Nov 2026.

### 1. Discovery, second pass

Nouns that came up since round 1, and what each should be:

| Noun | Evidence | Proposal |
|---|---|---|
| **Session** (a Claude Code or Gemini working session) | 201 Claude Code sessions; "by user" on their cards | A **Chat** kind, not a new object. A session is a chat with an AI that also touched files. |
| **Prompt** (what you asked, inside a chat) | 3,008 `prompted` activities on 527 chats; the Timeline repeated a chat's title 13 times on 1 Nov | A **part** of a chat (a turn by you). The Timeline shows the prompt's own text, folded under its chat. Not its own object. |
| **Highlight** | 185: Kobo highlights 62, markups 9, dog-ears 7, notes 1; Audible clips 47, notes 40, bookmarks 19 | A **part** of a book with its own card face: the quoted text first, the place in the book second. Bookmarks and dog-ears have no text, so they show as a place only. |
| **Topic** (a tag) | 23 tags on 50 items | An **object** with its own page: `/topics/<name>`, listing its items by kind. It's the hand-made side of Themes. |
| **File** | 622 files are shared by more than one item | An **object**, later: a page showing every item that holds a file, such as a PDF used by three notebooks. Low priority. |
| **Day** | The Timeline | Stays a **view** of Activities with an address (`/day/<date>`), as decided. |
| **Source** | Sources page in More | Stays **configuration**, as decided. |
| **Following** | Channels | A **relationship**, You → Channel, with a date (#267), as decided. |
| **Unnamed account** | 181 people named only by an address (`urn:…`, `did:…`) | A **Person** with no name yet; its page offers "name them". |

### 2. Relationship audit: both ends

Every relationship with a count must be visible on both objects' pages.

| Relationship | From the first object | From the second | Gap |
|---|---|---|---|
| Item has parts / part of | ✓ parts grouped by kind, largest group first; newest first, or oldest first kept per item on this device; chips show one kind; a group over 4 folds behind "show all" (#365); a chat item shows its turns as a thread, oldest first, and any other parts, such as your notes, below it (#367) | ✓ up link | — |
| Item replies to / replies | ✓ thread on a post | ✓ up link | Names in a thread open the reply, not the person |
| Item references / referenced by | ✓ Links section | ✓ Links section | Below the fold on every page |
| Item made by / Person made | ✓ People section | ✓ person page, by kind | Kobo and Audible authors are in the byline, not linked (the walkthrough's book had an empty People section) |
| Item mentions / Person mentioned in | ✗ | count only ("mentioned in 113") | Neither page lists the mentions |
| Activity on an Item | ✓ Activity section | ✓ Timeline | An activity can't be opened alone. The Timeline's line is the activity's page, so that's fine. |
| Person's activity with you | ✓ "With you" | — | Counts watches, not videos (502 vs 466) |
| Item in Collection | ✗ on the item page | ✓ collection page | The item page doesn't say which collections hold it |
| Item tagged Topic | ✓ tag chips | ✗ no Topic page | Topic page |
| Item holds File | ✓ media | ✗ no File page | File page, later |
| You follow a Channel | ✗ | ✗ | #267 |

### 3. Actions matrix

✓ built · ◐ partly · ✗ missing. "Where" is where it should be available.

| Object | Action | Where | Now |
|---|---|---|---|
| **Item** | Open | every card | ✓ |
| | Go up to its parent | item page | ✓ |
| | See it on its day | item page, from its date | ✗ |
| | Tag | item page | ✓ |
| | Add to a collection | item page; a card's menu | ◐ item page only |
| | See which collections hold it | item page | ✗ |
| | Add a note, a new link, images or files under it, link to an item | item page | ✓ |
| | Edit, see and restore history | item page | ✓ |
| | Play, seek from a transcript time | audio and video pages | ✓ |
| | Open the original | item page | ✓ |
| | Copy text, copy link, share to Micro.blog | item page | ✓ |
| | Hide or delete | item page | ✗ |
| **Person** | Open their page | every name | ✓ (item page People section) · ✗ (card bylines, thread names) |
| | See their items by kind | person page | ✓ |
| | Name an unnamed account | person page | ✗ (only the old LinkedIn "Set name" on a reaction) |
| | Merge two who are the same | person page | ✗ (two "Adrian Tchaikovsky" rows exist) |
| | Rename | person page | ✗ |
| | Follow a channel | channel page | ✗ (#267) |
| **Activity** | Filter by verb and kind | Timeline | ✓ |
| | Fold and open a busy verb | Timeline | ✓ · ✗ for repeats of one item (prompts) |
| **Topic** | Filter by it | Library filters, tag chip | ◐ |
| | Open its page | tag chip | ✗ |
| | Rename, merge | Topic page | ✗ |
| **Collection** | Create, add, remove, open | Collections | ✓ |
| | Reorder, describe each item | collection page | ✗ |
| **Library shelf** | Filter by person, topic, year; sort | shelf | ✓ |
| **Search** | Filter results by kind | search page | ✗ (`kind` exists in the API) |

### 4. Ranking per object

What leads each card and page: the attribute you look for first, and the action you take most. From the walkthrough:

| Object | Leads the card | Leads the page | Pushed down or out |
|---|---|---|---|
| Post | its first line, once | the text, then reactions, then replies | the cut-off title |
| Chat or session | your first message; "by You" | turns | "by user", "by human" |
| Notebook | title, then parts by kind | Generated and Sources, above tags and buttons | the importer's long "Sources (32): …" text |
| Audio overview | title, length | the player, then the transcript | the prompt, folded to two lines |
| Book | title, author, highlights count | highlights with their text | Kobo import dates; bookmarks without text |
| Video | title, channel, times watched | player link, transcript | — |
| Person | name, kind, item count | "With you", then what they made | the list of platforms (on their page only) |
| Channel | name, latest video | videos newest first | — |

### 5. Object guide

One line each; the words the screens use.

| Object | What it is | Say | Don't say |
|---|---|---|---|
| Item | anything you keep | its kind: Post, Book, Video, Chat, Notebook… | item, record, entry |
| Part | an item inside another | Reply, Highlight, Turn, Generated | child |
| Person | someone who makes or receives items | the name; **You** for you | user, human, author URN |
| Channel | anything that publishes a series | Channel | organisation, publisher |
| AI | Claude, Gemini, Mistral | the AI's name | assistant, model, software |
| Activity | something you did at a time | watched, liked, prompted, searched | event, log |
| Topic | a tag you give items | Topic | tag (in the app) |
| Collection | items you put together | Collection | list, folder |
| File | a recording, PDF or image an item holds | File | media, blob |
| Source | where items come from | Source | plugin, connector |

### 6. Your think-aloud walkthrough

How:

- Use the app on your phone, then on the desktop.
- Say aloud what you expect before each tap, and what surprised you after.
- Record yourself, or jot one line per surprise. 20–30 minutes.
- Don't explain the app to yourself: where you hesitate is the finding.

Tasks:

1. Find a paper you read last month, and open its PDF.
2. See what you watched on a Saturday in October, then open one video's channel.
3. Find what you asked Gemini about France on 1 Nov.
4. Open a NotebookLM notebook, play an audio overview, and jump to a point in its transcript.
5. Find who replied most to your LinkedIn posts, and what they said.
6. Find everything you've kept about AtomicGuard, across kinds.
7. Put three items about one theme into a new collection.
8. On the phone: go from the Timeline to a book's highlights and back, using Back only.

For each task, note:

- did you find it;
- how many taps or pages it took;
- where you expected something that wasn't there;
- any word that didn't mean what you expected.

Round 2 closes when the walkthrough has confirmed, changed or dropped each proposal above.
The confirmed changes then become the next waypoints in #268.

## References

- Sophia Prater, Object-Oriented UX and the ORCA process.
- Louis Rosenfeld and Peter Morville, *Information Architecture*: exact and ambiguous organisation schemes.
- Marti Hearst, *Search User Interfaces*: faceted navigation.
- Nielsen Norman Group, *Streams, Walls, and Feeds* (2010) and the 10 usability heuristics.
- Stream, aggregated feeds: <https://getstream.io/blog/scalable-activity-feed-architecture/>
- Chen and Jones, timeline landmarks for lifelogs: <https://doras.dcu.ie/15978>
- Teraoka, calendar and timeline views of personal logs: <https://link.springer.com/doi/10.1186/2192-1962-2-1>
- LifeLens 2.0, search with a timeline: <https://doras.dcu.ie/30674/1/3643489.3661119.pdf>

## Phone feedback (12 Nov 2026, #277)

- **Header:** the microphone opens Record a note. Debug mode is a switch on the Debug page.
- **Help** (`/help`, under More): each source, how to ask for its export, and how LeStash takes it in.
- **Where an item comes from:** the item page names the service; a file from a repository shows "GitHub · owner/repo · file", linked.
- **Timeline:** rows and folded groups name the service ("23 posts on YouTube"); busy verbs fold per service.
- **Front matter:** a Markdown file's header block folds under "File details" instead of opening the text.

## Timeline rows (12 Nov 2026, #277)

From the phone walkthrough: rows had four shapes, hid the verb on a phone, put the service last, showed a chat twice, and wrapped long titles.
Google My Activity bundles a day by product; activity-feed guidance keys groups on verb and day. The Timeline now follows both.

- **One row shape:** line 1 is the service with its kind icon, what you did, and the time at the right; line 2 is the title, cut to one line.
- **One entry per chat:** a chat's start and its prompts fold together ("new chat · 2 prompts"); it opens to what you asked.
- **Groups by service:** busy verbs, and more than three things you made of one kind, fold per service ("GitHub · AtomicGuard wrote 4 notes").
- **Day summary:** counts by kind under the date, each a filter; their dots carry the kind colours the landmark edges use.
- **Swipe:** left for the next day with activity, right for the one before. Swipes from the screen edge (system Back), mostly upright swipes and swipes over an open item are ignored.
- **Refresh:** pull down from the top of the list to fetch the day again. Coming back to the app after 30 seconds away, or saving a share, fetches it too (#357).

## Post icon (12 Nov 2026)

- ▭ read as a character that failed to load, so posts take ¶ in lists and on the Timeline.
- The item page title has no kind icon: the line under it names the kind ("Post · LinkedIn").

## Collections on the Kobo (14 Nov 2026, #315)

You manage collections in LeStash; the Kobo is a reader that shows the ones you mark.

- **No new object.** A Kobo collection is a Collection shown on the Kobo, not a "Kobo Shelf". It has no relationships, actions or attributes a Collection lacks; the Kobo's id and write time are bookkeeping, held in an internal table of where each collection is shown. This is DCAT's split of a Dataset from its Distributions.
- **Wording:** the Kobo's database says `Shelf`; screens say "collection", since Library shelves are the kind-based ones above.
- **Relationships:** Collection *holds* Item, as now. On the Kobo it shows each item's Kobo book, found through `alternate_of` when the collection holds another copy (arXiv, Drive).
- **Calls to action:** on a Collection, **Show on Kobo** and **see what's waiting for the next plug-in**; later, on an item, **Pin to the Kobo** (named Send until 7 Dec 2026).
- **Attributes:** on a Collection, on the Kobo or not; status ("19 on the Kobo · 2 to change on the Kobo's list · 3 to copy at the next plug-in"; the three stages of a PDF, #468); last written. Its card shows an "On Kobo" badge.
- **Direction:** LeStash writes collections at each plug-in, after the snapshot. Collections made on the Kobo are never read or changed. From the Kobo come highlights, typed notes, dog-ears and pen marks (as now), pen notes on PDFs (#200), notebooks (#202) and reading activity (#201).
- **Reading order (#317):** a Collection's items have a place in a reading order, shown on its page with a way to move each. The Kobo keeps no order inside a collection, so it shows only in LeStash; numbered names ("0 Introducing ontology") order the collections themselves on the Kobo.
- **Built (first version):** the switch, status line, badge and plug-in write. A PDF the plug-in copies is linked to its item at the plug-in after the Kobo imports it (#338); until then the status counts it as to copy or copied (#468). An item with no PDF, such as a video, is in no count.

## Import reminders (22 Nov 2026, #403)

- **Source stays configuration.** "Last import" is its attribute and **Import** its action, in Settings › Sources.
- **An import is an Activity:** the verb `imported`, shown on the Timeline on its day, with what it added.
- **One reminder at a time:** today's Timeline opens with the most overdue import, with **Import** and **Snooze a week**.
- **Manual imports only:** a Takeout, a Mistral export, a LinkedIn data export and the Claude export. An export LeStash can't read is listed but never due; the Claude export is read since #88.
- **A sync that keeps failing** shows in red under Sources, so one that stops is noticed.

## ORCA round 3: themes (26 Nov 2026)

Round 3 takes one object, the suggested theme (#266), through the ORCA steps.
In 9 days, none of the 47 suggested themes was kept or dismissed.
Everything below is **proposed** until your walkthrough confirms or changes it.
Counts are from the live DB on 26 Nov 2026, read-only.

**Changed on 27 Nov 2026 (#340):** a kept theme is its own object, not a Collection.
Keep approves the theme under your name; a theme then holds your view, questions, positions and any number of collections.
Wherever this round has Keep make a collection, or a theme become one, that model replaces it: in the findings, tables, object guide and walkthrough tasks alike.
The model: "Themes, questions and positions" in [`content-and-activity-ontology-design.md`](content-and-activity-ontology-design.md).
The build changes that follow this round are planned around it.

### What the walk found

A browser walk first, at desktop and phone width, before reading the code:

| # | Finding | Heuristic |
|---|---|---|
| T1 | Themes sit under More › Collections, below all 26 collections. Nothing on the Timeline, Library or an item page leads to them. | Visibility of system status; recognition over recall |
| T2 | A theme's items are bare links: 261 of the 746 have no title, so they read "Item 42 bluesky". | Match with the real world; the card faces decided in round 1 |
| T3 | A name is three words from titles, such as "Word, Word, Word". It doesn't say what joins the items. | Match with the real world |
| T4 | Sizes are uneven: 9 themes hold over 30 items each (the largest 107); 26 hold 4–6. A large theme is too broad to keep whole. | Aesthetic and minimalist design |
| T5 | Keep takes every item at once, under the theme's name. You can't rename, or drop an item, first. The API already takes a name; the app doesn't offer it. | User control and freedom |
| T6 | Nothing says why items belong together: no shared words, no links between them, no scores. | Help users recognise; visibility |
| T7 | An item page doesn't say which theme holds it; the relationship shows from one end only. | Round 2's both-ends rule |

Also seen: 44 themed items are already in 9 of your collections, and only 9 themed items have a topic.

### 1. Objects

- **Theme becomes an object**, with a card and a page, not a row under Collections.
  - It's a suggestion: made by LeStash, kept or dismissed by you.
  - Kept, it *becomes* a Collection; the theme is then only its origin.
- **Three ways to group items, one word each:**

| Object | Made by | Ordered | Holds |
|---|---|---|---|
| Topic | you, one tag at a time | no | any items, open-ended |
| Collection | you, choosing items | yes, a reading order | a reading list, for a theme or none |
| Theme | LeStash, from related items | no; grouped by kind on its page | a suggestion, until kept |

- **Address:** `/themes` lists them; `/themes/<id>` is one theme. A theme's id survives a rerun only if its items are the same, so an old address can find no theme; its page then says so and links to the list.

### 2. Relationships, both ends

| Relationship | From the theme | From the other end | Now |
|---|---|---|---|
| Theme holds Items | its page, items by kind, with card faces | item page: "In theme …" | one end, bare links |
| Theme became a Collection | "Kept as …" with a link | collection page: "From the suggested theme …", linked to the theme's page, which stays reachable once kept | collection end only, as plain text with no link |
| Theme overlaps a Collection | "12 of these are in *a collection*" | — | neither |
| Theme's items link each other | the related links inside it, as the reason | item page Links, as now | neither |
| Theme and People | the people behind its items, most first | — | neither |
| Theme and Topic | topics its items share, as a hint | — | neither |

### 3. Actions

| Action | Where | Now |
|---|---|---|
| Browse themes | Library, beside the shelves; a link from Collections | ◐ bottom of Collections |
| Open a theme | its card | ✗ |
| See why: shared words, links, sources | theme page | ✗ |
| Rename before keeping | theme page | ✗ (API ready) |
| Drop an item before keeping | theme page | ✗ |
| Keep as a collection | card and page | ◐ card only |
| Add to an existing collection | theme page | ✗ |
| Split a broad theme | theme page, over 30 items | ✗ |
| Dismiss | card and page | ◐ card only |
| Find a theme from an item | item page | ✗ |

### 4. Attributes and ranking

- **Card leads with:** the name; then "N items · kinds · sources"; then three item titles, untitled ones by their text's start.
- **Page leads with:** the reason (shared words; links between its items), then items grouped by kind, then Keep, Rename, Dismiss.
- **List order:** themes touching what you did lately first (activity on their items in the last 30 days), then by size. Largest-first puts the broad themes on top.
- **Names:**
  - Default: keep the TF-IDF words, but show them as "about *word, word, word*", with the item count, so they read as a hint, not a title.
  - Option: a one-line name from an LLM over the item titles. It costs a call per theme per run, and sends titles off the machine. Your call.
- **Sizes:** a theme over 30 items is offered as split, by running the same community step on its own links. The 4-item minimum stays.

### 5. Object guide

| Object | Say | Don't say |
|---|---|---|
| Theme | Suggested theme in lists and headings; Theme on its own page | cluster, community, group; "theme" alone in Settings, where it means the colour scheme |
| Keep | Keep as a collection | save, accept |
| Dismiss | Dismiss | reject, delete |

### 6. Your think-aloud walkthrough

Tasks, on the phone then the desktop:

1. Find the suggested themes, starting from the Timeline.
2. Pick a theme about something you're working on now. Say why you think its items belong together.
3. Keep it as a collection, named your own way, without its least relevant items.
4. From one item in that collection, find the theme it came from.
5. Find a theme too broad to keep, and say what you'd split it into.
6. Dismiss one theme, and say why.

Round 3 closes when the walkthrough has confirmed, changed or dropped each proposal above.
The confirmed changes become build issues, as the next waypoints in #268.

## ORCA round 4: intentions (29 Nov 2026)

Round 4 takes one new object, the Intention (#449), through the ORCA steps.
The model is "Intentions" in [`content-and-activity-ontology-design.md`](content-and-activity-ontology-design.md); its rules are fixed, and this round only decides how they show.
Everything below is **proposed** until your walkthrough confirms or changes it.
Counts are from the live database on 29 Nov 2026, read-only: 26 collections, 2,422 stub items, 66 arXiv papers.

### What the walk found

No screen shows an intention yet: #449 builds the tables, the API and `lestash intentions`, not the app.
So the walk was through the places an intention would have to appear:

| # | Finding | Heuristic |
|---|---|---|
| J1 | Nothing in the app shows an intention; only the CLI and the API reach one. | Visibility of system status |
| J2 | The bar has Timeline, Library, People, Search and More. Collections sit under More, so an intention put beside them would be two taps from anywhere. | Recognition over recall |
| J3 | An item or collection page has no place for what it serves, so a link would show from the intention's end only. | Round 2's both-ends rule |
| J4 | "Landmark" is a role on a link, not a kind of item. A screen that lists landmarks as their own shelf would teach the wrong model. | Match with the real world |
| J5 | History is the whole record before each change. Shown raw, a merge or a state move reads as a wall of links. | Aesthetic and minimalist design |
| J6 | A state move is one tap and can't be undone except by moving back. Nothing should ask "Are you sure?" for it, as nothing is lost: history keeps the old record. | User control and freedom; error prevention |

### 1. Objects

- **Intention becomes an object**, with a card and a page.
  - It is made by you, never suggested.
  - It is never deleted, so its page has no Delete; *discarded* is a state, not an end.
- **Landmark is not an object.** It is a badge on an item's link to one intention. The same item can be a landmark of one intention and plain on another.
- **How it differs from what groups items already:**

| Object | Made by | Says |
|---|---|---|
| Topic | you, a tag at a time | what an item is about |
| Collection | you, choosing items | what you gathered, in a reading order |
| Theme | LeStash, from related items | what seems to belong together |
| Intention | you, in your words | what the work is for |

- **Address:** `/intentions` lists them; `/intentions/<id>` is one intention. Its id never changes, as it is never deleted.

### 2. Relationships, both ends

| Relationship | From the intention | From the other end | Now |
|---|---|---|---|
| Item serves | its page: Landmarks first, then items by kind, with card faces | item page: "Serves *intention*", with a Landmark badge where it is one | neither |
| Collection serves | its page: Collections, each with its item count | collection page: "Serves *intention*" | neither |
| Stub serves | as an item, by what is known of it | the stub's page, as an item | neither |
| Intention's history | its page: a History section, newest first | — | API and CLI only |
| Merged item | links move to the kept item; history names the merge | — | built in #449 |

### 3. Actions

| Action | Where | Now |
|---|---|---|
| Browse intentions | More, then a place of its own if you use it often | ✗ |
| Create an intention | the list | CLI, API |
| Revise the statement | its page; a new version | CLI, API |
| Move state: active, faded, realised, discarded | its page, one control, any to any | CLI, API |
| Link an item | item page Add › "Serves an intention…", and the intention page's Add | CLI, API |
| Link a collection | collection page, and the intention page's Add | CLI, API |
| Mark or unmark a landmark | on the item's row in the intention page; on the item page's "Serves" line | CLI, API |
| Remove a link | the row's menu | CLI, API |
| See history | its page, collapsed | CLI, API |
| Delete | none: intentions are never deleted, and collections are not deleted | — |

### 4. Attributes and ranking

- **Card leads with:** the statement; then the state; then "N landmarks · N items · N collections".
- **Page leads with:** the statement and its version, the state control, then Landmarks, Items by kind, Collections, and History last.
- **List order:** active first, then faded, realised and discarded, each most recently changed first. Faded and discarded collapse under their names.
- **History rows:** one line each, read as a change, not a record: "Revised (version 2 → 3)", "Linked *Paper* as a landmark", "Faded", "Merge: item 12 into 40". The whole record opens on tap.
- **Stance:** not shown while "current" is the only one.

### 5. Object guide

| Object | Say | Don't say |
|---|---|---|
| Intention | Intention | objective (its first name, until 1 Dec 2026), goal, aim, theme, project |
| Landmark | Landmark, as a badge: "Landmark of *intention*" | key item, pin, favourite |
| Serves | Serves | belongs to, in, tagged |
| Faded | Faded | archived, paused, set aside |
| Realised | Realised | reached, done, completed |
| Discarded | Discarded | deleted, removed |

### 6. Your think-aloud walkthrough

Tasks, on the phone then the desktop:

1. Create an intention for something you're working on, in your own words.
2. From a paper's page, say that it serves the intention, as a landmark.
3. From a collection's page, say that it serves the intention.
4. Open the intention and find its landmarks, then its other items.
5. Revise the statement, then find the old wording.
6. Fade the intention, then bring it back.
7. From the paper's page, find every intention it serves.

### As built (#450)

The proposals above are built, for your walkthrough to try rather than to imagine:

- **More › Intentions** (`/intentions`): add one in your words; active first, then Faded, Realised and Discarded, collapsed. Each card shows its state and "N landmarks · N items · N collections".
- **An intention's page** (`/intentions/<id>`): the statement and version, with Revise; the four states as one control, changed at once; Landmarks, Items by kind, and Collections, each row with ☆/★ and ✕; Add an item (the share dialogs' picker), as a landmark or not; Add a collection; History, collapsed, one line per change.
- **Serves**, on an item's page and a collection's page: each intention it serves, a ★ Landmark badge where the item is one, "Make it a landmark" or "Not a landmark", Remove, and "+ Serve an intention…".
- No screen deletes an intention or a collection.

Round 4 closes when the walkthrough has confirmed, changed or dropped each proposal above.
The confirmed changes become build issues, as the next waypoints in #268.

## ORCA round 5: papers (6 Dec 2026)

Round 5 takes the paper through the ORCA steps: getting a paper in, its details extracted,
and the owner editing them. The behaviours are [Papers](behaviours/papers.md); this round
only decides how they show. Terms are in the [glossary](glossary.md).
Everything below is **proposed** until your walkthrough confirms or changes it.
Counts are from the live database on 6 Dec 2026, read-only: 67 arXiv papers, 61 of them
with authors as People.

### What the walk found

Read from the app's code and the live data, not yet walked on a phone:

| # | Finding | Heuristic |
|---|---|---|
| P1 | A PDF paper added from a folder or shared is a Document. Library › Papers lists arXiv items only. | Match with the real world |
| P2 | Nothing marks an item as a paper. | User control and freedom |
| P3 | The edit form changes the title and the text only: no authors, year, identifiers or links. | Flexibility |
| P4 | Sharing a PDF offers "save as new" or "put under an item": no way to say it's a paper. | Recognition over recall |
| P5 | A PDF item's page has no link to open its PDF (#469). | Visibility of system status |
| P6 | Gray's PDF calls itself "Microsoft Word - TheTransactionConcept.doc", by "gray", which is what the Kobo shows. The first iteration takes it as it is; you correct it. | Match with the real world |
| P7 | An arXiv paper's authors are People; a PDF paper has none, and an item's `author` text is empty. | Consistency |
| P8 | History versions the title, author, text and metadata, but not a change to the link alone, nor People links. | — |

### 1. Objects

- **No new object.** A paper is an Item of kind Paper, as a book or a video is. Marking it
  changes its kind, so its card face and its page's extra section.
- **External link is not an object:** it leads out of LeStash, so it is an attribute of
  the paper.
- **Identifier is not an object:** an attribute, shown with the external links.

### 2. Relationships, both ends

| Relationship | From the paper | From the other end | Now |
|---|---|---|---|
| Paper made by Person (author, in order) | "Authors": names in order, the first marked principal | person page: Papers, as author | arXiv only |
| Paper has File (PDF versions) | "PDF": open the current one; versions listed, the first "clean original" | — | file held, no link (#469) |
| Paper was annotated (Activity) | in its Activity section | Timeline: "annotated · *paper* · PDF version N" | on the Kobo book |
| Paper in Collection | "In collections" | collection page, as now | as now |
| Paper copied to the Kobo | "On the Kobo" line, from its copy record | — | collection status only |

### 3. Actions

| Action | Where | Now |
|---|---|---|
| Mark as a paper | item page, More; the share screen for a PDF or a link | ✗ |
| Unmark | parked: "We don't need that feature right now." | — |
| Edit details: title, authors in order, year, identifiers, external links | paper page, Edit; one form | title and text only |
| Add an external link, or a DOI | paper page, in the links list | ✗ |
| Extract details again | paper page, More; asks before replacing what you typed | ✗ |
| Open the current PDF | paper page, first action | ✗ (#469) |
| See PDF versions | paper page, PDF section | ✗ |
| See history of details | paper page, History, as for any item | ✓ |

### 4. Attributes and ranking

- **Card leads with:** the title; then "Principal author et al. · year"; then "Annotated"
  when the current PDF is annotated, and "On the Kobo" when a copy is there.
- **Page leads with:** title, authors, year; the Open PDF action; external links and
  identifiers; then PDF versions, collections, activity, and history last.
- **Library › Papers:** every paper, most recently annotated or added first.
- **A missing detail** shows as an empty field to fill, "Add authors", never as a blank.

### 5. Object guide

| Object | Say | Don't say |
|---|---|---|
| Paper | Paper | article, document, publication |
| Mark as a paper | Mark as a paper | convert, change type |
| External link | Link, under "Links" | source, published link |
| Principal author | first author, shown first | lead, main author |
| PDF version | Version N; "clean original" for the first | revision, copy |
| Annotated | Annotated | marked up, edited |

### 6. Your think-aloud walkthrough

Tasks, on the phone then the desktop:

1. Share a PDF of a paper from the phone and mark it as a paper as you save it.
2. Find "Sagas" and mark it as a paper.
3. Correct Gray's title and principal author, then find the old values.
4. Add a DOI to Sagas.
5. Open a paper's current PDF, then its clean original.
6. Find all your papers by one author.

### Decided

- **Mock-ups** (step 2) shown on a private review page, 6 Dec 2026. The owner on "Mark as
  a paper", first in an item's More menu: "I like where you put" it. Unmarking is parked.

- Authors are People, linked in order; a change to them is in the paper's history. The
  owner, 6 Dec 2026: "Authors let's create people." See
  [Papers mechanism, Details](behaviours/papers-mechanism.md#details).

## ORCA round 6: shared YouTube posts (11 Dec 2026)

Round 6 takes one changed screen, the item page of a shared YouTube post (#489), through
the ORCA steps. The behaviours are [YouTube post shares](behaviours/youtube-post-shares.md);
terms are in the [glossary](glossary.md).

- **Objects:** no new object. A shared post is an Item of kind Post, from YouTube. Its
  images are its Files. Its channel is a Person, as a video's channel is.
- **Relationships:** Post made by Person (the channel), shown as "by" and the channel's name and under
  People; Post has File (each image), shown in its gallery.
- **Calls to action:** open the original post; tap an image to open it full size; open
  "Text in the images". Nothing new to edit.
- **Attributes, in order:** title (the share's own); "Post · YouTube · Shared 11 Dec 2026 ·
  by Brevin & KD · open original"; the post's text; the images; "Text in the images
  (10 images, read 11 Dec 2026)", closed.
- **Image grid:** an item showing four or more images shows square previews, three across
  on a phone and up to six on a desktop. Fewer images stay as they were.
- **Decided:** mock-ups (step 2) shown on a private review page, 11 Dec 2026, with option
  A (the existing gallery) and option B (the grid). Recommended B, the text in the images,
  and fetching the three older shares once; the owner answered "I agree"
  ([#489](https://github.com/thompsonson/lestash/issues/489)).
