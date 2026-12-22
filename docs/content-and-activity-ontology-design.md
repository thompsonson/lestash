# Content and Activity Ontology Design

*Proposed 2026-11-07. Waypoint 1 was built by 9 Nov 2026 ("W1 as built" below); the rest is planned in #222.*

## Overview

LeStash stores things and the events around them in one shape: the item.
This proposal separates them into vocabularies that meet at the item.

- **Content** says what exists and how pieces relate: a post cites a paper, a notebook is built from a PDF.
- **Activity** says what you did and when: watched a video, prompted Gemini, edited a Doc.
- **People** says who made, voiced or received each item: a channel, an author, Gemini.
- All three reuse published terms, so LeStash composes an ontology rather than inventing one.
- **Topics** (`tags`) already exist. They are SKOS concepts, one concept scheme per tag kind.
- **Themes** are subjects you work through, with your views, questions and positions over time (#340).
- Every term maps to a published one: see "Canonical sources" below.

## Why now

The 6 November Takeout export and the Drive API hold data that fits neither shape well.

| Data | Volume | Shape |
|---|---|---|
| YouTube activity (`My Activity/YouTube`) | 76,328 watches, Jun 2020 – Nov 2026 | events |
| Gemini activity (`My Activity/Gemini Apps`) | 3,082 prompts in ~670 chats, Oct 2024 – Nov 2026 | events that produce content |
| YouTube comments (`comments.csv`) | 79 comments, 41 of them replies | content replying to content |
| Drive files (Drive API) | 71,102 files, 69,517 with a last edit by you | content, plus events via the Drive Activity API |

LeStash holds 10,463 YouTube watches and 19 full Gemini chats today.

Items also link across sources, but nothing records it.

| Link found in the live database | Count |
|---|---|
| Content holds the web address of an item from another source | 587 |
| Bluesky post is a cross-post of a Micro.blog post | 86 |
| Gemini prompt names the NotebookLM notebook it used | 164 |
| NotebookLM source is a PDF already imported from Drive | 14 |
| NotebookLM source names an arXiv paper | 33 (2 in LeStash) |

People are plain text spread across sources.

| Source | Where the name lives | Distinct |
|---|---|---|
| YouTube | `items.author` (the channel) | 4,786 |
| LinkedIn | `items.author` URNs, plus `person_profiles` names | 246 URNs, 56 named |
| arXiv | `metadata.authors` | 188 |
| Audible | authors and narrators | 30 and 35 |

`docs/search-and-collections-research.md` named this gap in March: related items across sources are "isolated islands".
Collections and vector "similar items" help, but neither says *how* two items relate.

## Current state

- `items.parent_id` — one parent per item: conversation → turns, notebook → notes, post → comments.
- `items.author` — display text: a channel name, a LinkedIn URN, a chat role.
- `collections`, `collection_items` — manual groups (13 collections, 203 entries).
- `tags`, `item_tags` — topics, kinds `ad-hoc` and `category` (23 tags).
- `person_profiles` — people, mostly LinkedIn (56 rows).
- `syndications` — audit of your own cross-posts sent from LeStash (2 rows).
- Events live inside item metadata as timestamp lists, such as `watched_times` and `searched_times`.
- `items.created_at` mixes meanings: when a post was written, a video first watched, a search first run.

## Prior art

No single standard covers links in a personal archive.
Established vocabularies each cover one concern, and they share a split between things and events.

- **W3C PROV-O** separates *Entity* (a thing) from *Activity* (what happened), with *Agent* for who.
  *SoftwareAgent* covers programs such as Gemini.
- **ActivityStreams 2.0** separates *Object* from *Activity*, with *Actor*.
  Its actor types include *Person*, *Organization*, *Group* and *Service*.
- **schema.org** has `CreativeWork` properties for content, and `Action` types for events.
  `creator`, `author` and `mentions` take a `Person` or `Organization`.
- **Dublin Core terms** cover general relations between documents.
- **FOAF** `OnlineAccount` models one person's account on one platform.
- **IndieWeb microformats** (`h-entry`) cover cross-posting and replies.
  The Micro.blog plugin already stores its `syndication` web addresses (156 posts).

## Canonical sources (23 Nov 2026, #410)

LeStash takes its terms from published vocabularies wherever one fits.
Each concern has one leading vocabulary. Others are listed only where the leader has no term.

### Which vocabulary leads

| Concern | Leads | Also used |
|---|---|---|
| What an item is | schema.org (`CreativeWork` and its types) | Web Annotation (`oa:`) for highlights |
| What you did | schema.org (`Action` types) | ActivityStreams 2.0 for verbs schema.org lacks |
| How documents relate | Dublin Core terms (`dcterms:`) | microformats for cross-posting |
| Where a thing came from: versions, derivations, copies | PROV-O (`prov:`) | — |
| Topics, labels and vocabularies | SKOS (`skos:`) | schema.org `DefinedTerm` says the same |
| Who: people, organisations, software | PROV-O for the kind, schema.org for the role | ActivityStreams, FOAF `OnlineAccount` for accounts |
| Collections and their order | PROV-O `Collection` | Collections Ontology (`co:`), schema.org `ItemList` |

schema.org and SKOS cover different things, so they combine without conflict.

- schema.org describes things and events: a book, a comment, a watch.
- SKOS describes vocabularies: concepts, their labels and how concepts relate.
- They meet in one place: schema.org's `DefinedTerm` and `DefinedTermSet` play the roles of `skos:Concept` and `skos:ConceptScheme`. LeStash uses the SKOS terms.

### How well a term matches

The crosswalk below uses SKOS's mapping words for how close each LeStash term is to its published term:

- **exact**: the same meaning (`skos:exactMatch`);
- **close**: near enough to use in most cases (`skos:closeMatch`);
- **broad**: the published term is wider than LeStash's (`skos:broadMatch`);
- **none**: no published term fits.

SKOS defines these words between concepts. Here they document match strength.
A machine-readable version would use `owl:equivalentClass`, `rdfs:subClassOf` and `rdfs:subPropertyOf` for classes and properties.

### Crosswalk

#### Objects

| LeStash term | Published term | Match | Note |
|---|---|---|---|
| Item | `prov:Entity`; `schema:CreativeWork` | broad | an item is any thing LeStash holds or points to |
| Activity | `prov:Activity`; `schema:Action` | exact; close | |
| Person (the `people` table) | `prov:Agent` | exact | its kind says which agent |
| Account | `foaf:OnlineAccount` | exact | |
| Topic (`tags`) | `skos:Concept` | exact | its name is `skos:prefLabel` |
| Topic kind (`tags.kind`: `ad-hoc`, `category`) | `skos:ConceptScheme` | exact | one scheme per kind; a topic is `skos:inScheme` its kind's scheme |
| Theme (suggested, `themes`) | `prov:Collection` | broad | a proposed collection, not yet confirmed |
| Collection | `prov:Collection`; ordered: `co:List`, `schema:ItemList` | exact | |
| Membership place | `co:ListItem` with `co:index`; `schema:ListItem` with `schema:position` | exact | |
| Membership note | — | none | neither vocabulary gives a list entry a note; `schema:ListItem` has only `description` |
| Section | DoCO `doco:Section` | close | a part of an item that isn't an item |
| File (by SHA-256) | `schema:MediaObject` | close | |
| Vector | — | none | an index, not an object |

#### Item kinds

| Kind | Published term | Match | Note |
|---|---|---|---|
| `video` | `schema:VideoObject` | exact | |
| `turn` | `schema:Message` | close | one turn of a chat |
| `post` | `schema:SocialMediaPosting` | exact | |
| `comment` | `schema:Comment` | exact | |
| `search` | `schema:SearchAction` | close | an event stored as an item; its query is `schema:query` |
| `stub` | `schema:CreativeWork` | broad | a thing LeStash points to but doesn't hold |
| `chat` | `schema:Conversation` | exact | |
| `reaction` | `schema:ReactAction` | close | an event stored as an item; its record is the activity |
| `message` | `schema:Message` | exact | |
| `document` | `schema:DigitalDocument` | exact | |
| `note` | `schema:NoteDigitalDocument` | exact | |
| `artifact` | `schema:CreativeWork` | broad | made by software: `prov:wasGeneratedBy` |
| `highlight` | `oa:Annotation` | exact | |
| `book` | `schema:Book` | exact | |
| `paper` | `schema:ScholarlyArticle` | exact | |
| `notebook` | `schema:CreativeWork` | broad | |
| `project` | `schema:CreativeWork` | broad | not `schema:Project`, which is an organisation |
| `image` | `schema:ImageObject` | exact | |
| `other` | `schema:CreativeWork` | broad | |
| `email` | `schema:Conversation` of `schema:EmailMessage`s | close | a thread; each message in it is a `message` |
| `transcript` | `schema:DigitalDocument` | broad | schema.org has `transcript` only as a property of media |

#### Links between items

| Link kind | Published term | Match | Note |
|---|---|---|---|
| `parent_id` (containment) | `dcterms:isPartOf`; `schema:isPartOf` | exact | |
| `references` | `dcterms:references` | exact | |
| `syndication` | microformats `u-syndication` | exact | |
| `derived_from` | `prov:wasDerivedFrom` | exact | |
| `in_reply_to` | ActivityStreams `inReplyTo` | exact | |
| `alternate_of` | `prov:alternateOf` | exact | |
| `revision_of` | `prov:wasRevisionOf` | exact | |
| `related` (vector suggestions, #219) | `dcterms:relation` | close | a suggested likeness, not a stated relation; not `skos:related`, which joins concepts |

#### Activity verbs

| Verb | Published term | Match | Note |
|---|---|---|---|
| `watched` | `schema:WatchAction` | exact | |
| `searched` | `schema:SearchAction` | exact | |
| `viewed` | `schema:ViewAction` | exact | |
| `liked` | `schema:LikeAction` | exact | |
| `reacted` | `schema:ReactAction` | exact | |
| `shared` | `schema:ShareAction` | exact | |
| `commented` | `schema:CommentAction` | exact | |
| `prompted` | `schema:AskAction` | close | |
| `created` | `schema:CreateAction` | exact | |
| `edited` | `schema:UpdateAction` | exact | |
| `annotated` | ActivityStreams `Create` of an `oa:Annotation` | close | schema.org has no annotating action |
| `listened` | `schema:ListenAction` | exact | |
| `disliked` | `schema:DislikeAction` | exact | |
| `read` | `schema:ReadAction` | exact | |
| `saved` | ActivityStreams `Add` | close | schema.org has no saving action |
| `imported` (#403) | ActivityStreams `Add` | broad | items brought in by a manual import |

#### People

| LeStash term | Published term | Match |
|---|---|---|
| kind `person` | `prov:Person`; `schema:Person` | exact |
| kind `organization` | `prov:Organization`; `schema:Organization` | exact |
| kind `group` | ActivityStreams `Group` | exact |
| kind `software` | `prov:SoftwareAgent`; `schema:SoftwareApplication` | exact |
| role `author` | `schema:author`; `dcterms:creator` | exact |
| role `creator` | `schema:creator` | exact |
| role `narrator` | `schema:readBy` | exact |
| role `publisher` | `schema:publisher` | exact |
| role `recipient` | `schema:recipient` | exact |
| mention | `schema:mentions` | exact |
| an item's subject | `schema:about`; `dcterms:subject` | exact |

### Naming rule

- **A new term takes the published term's local name**, such as `references`, `alternate_of` or `creator`, in LeStash's own casing.
- **Stored names stay as they are.** Renaming a kind, link kind or verb needs a migration; the crosswalk maps the stored name instead.
- **A term without an exact match says how close it is** in the crosswalk (close, broad or none), with a note on why.
- **Before adding a term, check the leading vocabulary for its concern**, then the others in the table above.
- **The same word is never used for two meanings.** For example, `related` is the vector-suggestion link, so a field stating "this points to that" is `references`.

## The content ontology

Items stay as they are. Relations between items gain types.

### Item kinds (15 Nov 2026)

An item's kind says what it is: a post, a video, a book.

- **Where it's stored:** `items.kind`, a generated column (migration 24). Listings filter and count by it with an index.
- **How it's worked out:** from the item's source, a few metadata keys, whether it has a parent, and whether LeStash holds it.
  - The rule is `KIND_SQL` in `core/kinds.py`.
  - `item_kind` there is the same rule in Python, and tests keep the two equal.
- **The rule is fixed:** changing it needs a migration that drops and re-adds the column.

The 21 kinds, with counts in the live database on 15 Nov 2026:

| Kind | Label | From | Items (top-level) | Published term |
|---|---|---|---|---|
| `video` | Video | YouTube, by default | 67,326 (66,537) | `schema:VideoObject` |
| `turn` | Turn | Claude, Gemini or Mistral item with a parent | 24,591 (0) | `schema:Message` |
| `post` | Post | LinkedIn `ugcPosts`, `instantReposts`, `article`, `originalArticles`; top-level Bluesky and Micro.blog; YouTube `source_subtype` post | 3,672 (3,672) | `schema:SocialMediaPosting` |
| `comment` | Reply | LinkedIn `socialActions/comments`; Bluesky and Micro.blog with a parent; YouTube `source_subtype` comment (#478, migration 45) | 3,081 (2,661) | `schema:Comment` |
| `search` | Search | YouTube `source_subtype` search | 2,495 (2,495) | — |
| `stub` | Not held | any item with `held = 0` | 2,414 (2,414) | — |
| `chat` | Chat | Claude, Gemini or Mistral item without a parent; NotebookLM `type` chat | 1,970 (1,944) | `schema:Conversation` |
| `reaction` | Reaction | LinkedIn `socialActions/likes` | 1,265 (1,146) | — |
| `message` | Message | LinkedIn messages and invitations; an email with a parent | 811 (798) | `schema:Message` |
| `document` | Document | Gemini canvas, NotebookLM sources, a Claude project's files, and any source not named here | 566 (522) | `schema:DigitalDocument` |
| `note` | Note | `note`, `voice`, `atomicguard`, `claude-memory`; NotebookLM `type` note | 217 (116) | `schema:NoteDigitalDocument` |
| `artifact` | Generated | NotebookLM `type` artifact or report | 209 (0) | — |
| `highlight` | Highlight | Kobo highlight, markup, dog-ear or note; an Audible clip | 185 (0) | `oa:Annotation` |
| `book` | Book | Kobo, Audible `type` book, Jelu | 146 (146) | `schema:Book` |
| `paper` | Paper | arXiv | 56 (56) | `schema:ScholarlyArticle` |
| `notebook` | Notebook | NotebookLM `type` notebook | 42 (42) | — |
| `project` | Project | a Claude project without a parent | 42 (42) | — |
| `image` | Image | `image` | 29 (11) | `schema:ImageObject` |
| `other` | Other | LinkedIn items of another resource | 12 (12) | — |
| `email` | Email thread | Gmail; an email without a parent | 10 (10) | `schema:EmailMessage` |
| `transcript` | Transcript | YouTube `type` transcript | 9 (0) | — |

- A stub's kind says only that LeStash doesn't hold it (review issue 2). What it stands for comes from its metadata: `post_urn` for a post, `comment_urn` for a comment. A YouTube stub has `post_id` or `comment_id` (#478). The Timeline and the stub page read those (#320, #322).
- A copy of a stub's post you keep is a `note` or an `image` with `metadata.copy_of` (#322).
- **Containment** (`parent_id`, `part_of`) joins these kinds today. Parent → child, with counts:
  - chat → turn (24,591), note (1);
  - video → video (789), document (7), transcript (6), note (1);
  - post → comment (419), reaction (119), note (3);
  - notebook → artifact (209), note (66), chat (26);
  - book → highlight (185);
  - project → document (35);
  - note → note (22), image (17), document (2);
  - email → message (13);
  - document → note (8), transcript (3);
  - stub → image (1); image → comment (1).

### Containment stays as `parent_id`

`parent_id` keeps its role as `part_of` (`dcterms:isPartOf`, `schema:isPartOf`).
An item has one container, and listings hide children by default.

### Stub items for things not held

A link needs both ends to be items, even when LeStash holds only one.

- A thing LeStash knows of but does not hold becomes a stub item.
- A stub holds the web address and identifier, such as `urn:li:ugcPost:7419141931718467584`.
- `items.held` marks it: `0` for a stub, `1` for content LeStash holds.
- Default listings hide stubs, as they hide children.
- A later import of the same identifier fills the stub in, and its links stay.
- Five replies to one post link to one stub, not to five bare addresses.

```sql
ALTER TABLE items ADD COLUMN held INTEGER NOT NULL DEFAULT 1;
```

`items.content` is NOT NULL, so a stub stores an empty string.

### Typed links

| Kind | Meaning | Published term | Inverse shown as |
|---|---|---|---|
| `references` | A's content links to or names B | `dcterms:references`, `schema:mentions` | referenced by |
| `syndication` | B is a cross-posted copy of A | microformats `u-syndication` | original |
| `derived_from` | A was built from B, as a notebook from its sources | `prov:wasDerivedFrom`, `dcterms:source` | source of |
| `in_reply_to` | A is a reply or comment on B | ActivityStreams `inReplyTo`, `u-in-reply-to` | replies |
| `alternate_of` | A and B are the same thing in two places | `prov:alternateOf` | (symmetric) |
| `revision_of` | A is the next version of B, as a revised PDF of its earlier draft (#338) | `prov:wasRevisionOf` | next version |

- `in_reply_to` overlaps `part_of` for comments.
  A comment's `parent_id` stays its video; `in_reply_to` records which comment it answers.
- `alternate_of` is deliberately weaker than `owl:sameAs`.
  A Drive PDF and the same PDF inside a NotebookLM notebook are linked, not merged.
- `revision_of` is a narrower `derived_from`: B is an earlier version of the same document, not a source.
  Each version is its own item, so notes made on a version stay with it.
  Versions form one line: at most one version before and one after.
- An annotated state from the Kobo is not a `revision_of` item: it is a version of the
  item's own file, kept in `item_media` beside the clean original (#473). Notes drawn on
  the Kobo are part of the PDF, not items of their own.

### Which kinds each link joins (15 Nov 2026)

Each link kind's allowed ends (its domain and range), with the pairs in the live database on 15 Nov 2026.

| Link | From | To | In use (from → to: count) |
|---|---|---|---|
| `in_reply_to` | a reply: `comment`, or a comment's `stub` | the post or comment it answers: `post`, `comment`, or their `stub` | comment → stub 2,655; stub → stub 183; stub → post 17; comment → comment 6 |
| `references` | any item with text: `post`, `comment`, `turn`, `chat`, `document`, `note`, `message`, `video`, `search` | any item: `post`, `video`, `document`, `paper`, or a `stub` | turn → post 450; post → video 69; turn → video 61; post → post 49; turn → document 43; video → video 38; 18 rarer pairs |
| `syndication` | `post` | `post` | post → post 76 |
| `derived_from` | `notebook`, `artifact`, `note` | the source it was built from: any held item, or a `stub` | none yet |
| `alternate_of` | any item | an item of the same kind; a Kobo `book` and the `document` or `paper` it is a copy of (by the copy record, or by bytes for a file LeStash didn't copy, #473); a `paper` and a `stub` holding one of its external links (planned, Papers below) | none yet |
| `revision_of` | a `document` or `note` | the earlier version of that `document` or `note` | none yet |
| `related` | a whole held item | a whole held item from another source; symmetric, stored with the lower id first (#219) | none yet |

- All 3,878 link rows are `confirmed`.
- `in_reply_to` overlaps containment for comments, so a reply has three forms (review issue 3):
  - a LinkedIn comment with a parent has `parent_id` only;
  - one without a parent has `in_reply_to` only;
  - a YouTube comment has both (#478).

### Related items (#219, 16 Nov 2026)

Items from different sources whose vectors are close are suggested as `related`.
Confirming or rejecting one is a judgement you record about two items (#340).

- `core/related.py` compares each whole item's vector with every other's: top-level, held, with 60 characters or more of title and text.
- It keeps up to 5 from other sources at cosine similarity 0.65 or more, skipping pairs any other link joins.
  Same-source neighbours are left out: on the live scores, 98% of pairs above any cut-off were one channel's videos or one account's posts.
- Each pair is one `item_links` row, kind `related`, origin `linker:vectors`, status `suggested`, lower id first.
  Its evidence is JSON: `score`, `model`, and `found_by`, the items whose scans found it.
- Confirming sets `confirmed`; rejecting sets `rejected`. Both stamp `decided_at` (migration 33), and neither is touched by a scan.
  A pair you find yourself, such as two items from one source, is stored the same way with origin `manual`.
- `related_scans` (migration 33) keeps the vector each item's scan used, as `embedded_at` and model.
  An item is scanned again when its vector changes. A rescan takes the item out of `found_by`; a pair no scan finds any more is dropped.
  An item no longer compared (deleted, stubbed, emptied, moved under another) loses every suggestion naming it.
- `lestash db relate` runs after each embeddings refresh (`lestash-embed.service`); `--all` rescans every item.
  Nothing runs while a new model's index is built.
- The item page lists suggestions with "Related" and "Not related", then "Also similar": the nearest items from any source, as before, without those listed or rejected.
  A confirmed pair shows with the item's links, as "Related to", with the usual remove action.
- On a copy of the live database (16 Nov 2026): 17,380 whole items compared, 1,406 suggested pairs, in 43 s.

### NotebookLM sources become items

- Each source in a notebook becomes an item, linked from the notebook as `derived_from`.
- A source LeStash already holds is not copied: the existing item is the link target.
  14 sources are Drive PDFs already imported, and 2 are arXiv papers in LeStash.
- A web page or pasted text whose text LeStash lacks becomes a stub.

### Proposed table

```sql
CREATE TABLE item_links (
    from_id    INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    to_id      INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,   -- one of the kinds above
    evidence   TEXT,            -- what matched: a URL, an arXiv id, a file name
    origin     TEXT NOT NULL,   -- 'linker:url', 'import:takeout', 'manual'
    status     TEXT NOT NULL,   -- suggested, confirmed, rejected
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (from_id, to_id, kind)
);
CREATE INDEX idx_item_links_to ON item_links(to_id, kind);
```

### How links get made

- **Importers** write links they know for certain, such as a comment's video.
- **A linker pass** runs after each sync, beside `resolve_parent_source_ids`, and matches:
  - web addresses in content against item URLs (`references`);
  - Micro.blog `syndication` addresses against Bluesky and LinkedIn items (`syndication`);
  - NotebookLM source names against arXiv ids and Drive titles (`derived_from`, `alternate_of`).
- Every link carries its evidence, so a wrong match can be traced and removed.
- The primary key makes reruns add nothing new.

### Which links count at once

| Match | Count today | Status on creation |
|---|---|---|
| Importer knows it, such as a comment's video | — | `confirmed` |
| Exact web address in content | 587 | `confirmed` |
| Micro.blog `syndication` address | 86 | `confirmed` |
| arXiv id in a NotebookLM source | 2 | `confirmed` |
| File name or title, such as a NotebookLM source and a Drive PDF | 14 | `suggested` |

- An exact identifier rarely points at the wrong item, so it counts at once.
- A name or title match waits for you to confirm it.
- Every counted link shows a remove action; removing sets `status = 'rejected'`.
- A rejected link keeps its row, so the linker never adds it again.
- Listings and related-item views show `confirmed` links only.

### As built (#216, step 3)

- Migration 17 creates `item_links` as proposed.
- The linker (`core/links.py`) runs after each sync that writes items, after an upload, and as `lestash db link`.
- It matches web addresses in content against item addresses, after dropping the scheme, `www.`, a trailing slash and the fragment.
  A YouTube address in any form (watch, `youtu.be`, shorts) matches by video id, preferring the `history:` item.
- A Bluesky or LinkedIn post holding the address of a Micro.blog post that lists that service in its `syndication` is a `syndication` link; any other match is `references`.
- All are `confirmed`. The detail view lists them both ways, and its remove action sets `rejected`.
- On a copy of the live database: 959 links, 878 `references` and 81 `syndication`, in 0.7 s.
- Not yet: NotebookLM source links, which wait for sources to become items.
- A link stays when its address is later edited out of the content.

### As built (#216, step 3b)

- Migration 18 adds `items.held`, default `1`; a stub has `0` and empty `content`.
- `core/stubs.py` makes a stub once per identifier, with `source_id` `stub:<identifier>`, so no import writes over it.
- When the thing itself is imported, its stub is merged into it.
  Links, activities, notes, tags, collections and media move to the imported item, and the stub is deleted.
- Listings, keyword search, embeddings and `/api/stats` skip stubs.
  The detail view shows a stub's address, links and activity. Since #322 it also takes notes, tags, collections and copies, which move to the post when it is imported; it still has no edit.
  `PATCH /api/items/{id}` refuses a stub with 409, since a merge would lose the edit.
- The first importer to make stubs is LinkedIn, after `resolve_linkedin_parents`:
  - A post named by a URN made within 2 s of a held post's URN (a share and its activity) is that post, and becomes the parent.
    The resolver now matches exact URNs only: its 5 s time bucket also matched distinct posts, and a merge deletes the stub.
  - Otherwise the post gets a stub. A comment that is replied to or reacted to gets its own stub, which replies to its post.
  - A comment without a parent links to its target as `in_reply_to`, and stays top-level, so listings still show it.
    A comment with a parent has no such link, whichever was imported first.
  - Your own reaction is a `liked` activity on its target, with the reaction type in `details`.
    Since #320 only a Like is `liked`; any other reaction is `reacted` (migration 29).
    Its time is LinkedIn's UTC time, never the local `created_at`, so a run in another time zone adds no second like.
  - Only the event that made a reaction counts; a change or a delete adds no like.
  - Someone else's reaction waits for the people tables, since an activity without an actor is yours.
- On a copy of the live database: 1,218 stubs (941 posts, 277 comments), 985 `in_reply_to` links and 887 `liked` activities.
  35 comments and reactions on your posts gain their parent; the 168 parents already set stay.
  The pass takes 0.1 s.

## The people ontology

A person is an agent: whoever made, voiced, published or received an item.
`people` replaces `person_profiles` as the hub, and accounts hang off it.

### Kinds

| Kind | Example | PROV-O | ActivityStreams | schema.org |
|---|---|---|---|---|
| `person` | an arXiv author, a LinkedIn contact, you | `Person` | `Person` | `Person` |
| `organization` | a YouTube channel, a publisher | `Organization` | `Organization` | `Organization` |
| `group` | a LinkedIn group, a mailing list | `Agent` | `Group` | `Organization` |
| `software` | Gemini, Claude, Mistral | `SoftwareAgent` | `Service` | `SoftwareApplication` |

- A person known only by a name is a `people` row with no accounts.
- Exactly one row has `is_self = 1`: you.

### YouTube channels

- Each channel is an `organization` row of its own, with the channel address as its account.
- A video links to its channel with role `creator`, as Google's `VideoObject` markup does.
- A channel run by one person stays separate from that person until you link them.
- All 4,786 channels become rows, so no watch loses its channel.
- Listings show channels with five or more watches by default.

| Channels with | Watches | Distinct videos |
|---|---|---|
| any | 4,786 | 4,786 |
| more than 1 | 1,312 | 1,208 |
| 5 or more | 352 | 330 |
| 10 or more | 137 | 125 |

These counts cover the 10,463 watches held today, and rise with the Takeout import.

### AI chat turns

- A chat turn's author is a `software` agent, derived from the source and the turn's role.
- A Gemini `model` turn is authored by Gemini; a Claude `assistant` turn by Claude.
- A `user` turn is authored by you.
- A specific model version can be its own agent when the source names it.
- The role word stays in metadata, and `items.author` stays as display text.
- Until the people tables land, a Gemini turn's `items.author` stays `user` or `model`.
- The app's chat view reads that word and shows "You" or "Gemini".
- Whether an item is shown as a chat follows its kind: a `chat` shows its `turn` parts as a thread (#367).
  A role word never makes another item a chat, and a note you add carries none.

### Roles

An item links to its agents through `item_agents`.

| Role | Meaning | Published term |
|---|---|---|
| `author` | wrote the text | `schema:author`, `dcterms:creator` |
| `creator` | made the work, such as a channel's video | `schema:creator` |
| `narrator` | voiced an audiobook | `schema:readBy` |
| `publisher` | issued the work | `schema:publisher` |
| `recipient` | the item was sent to them | `schema:recipient`, AS `to` |

### Mentions

A mention is not a role: the item is about or names someone, without them taking part.

- `item_mentions` records an item naming a person or a topic (`schema:mentions`).
- An item naming another item stays an `item_links` row of kind `references`.

### Same person across sources

- Nothing links automatically: the linker only suggests.
- You confirm or reject each suggestion.
- Every account link and mention records its evidence and origin.
- A rejection is kept, so the same suggestion does not return.
- A name-only sighting in a new source is a suggestion against existing people.

### Proposed tables

```sql
CREATE TABLE people (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL,              -- person, organization, group, software
    is_self    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX idx_people_self ON people(is_self) WHERE is_self = 1;

CREATE TABLE person_identities (       -- foaf:OnlineAccount
    id           INTEGER PRIMARY KEY,
    person_id    INTEGER REFERENCES people(id) ON DELETE SET NULL,  -- null until linked
    platform     TEXT NOT NULL,        -- 'youtube', 'linkedin', 'arxiv', ...
    identifier   TEXT NOT NULL,        -- channel id, member URN, author name
    display_name TEXT,
    url          TEXT,
    status       TEXT NOT NULL DEFAULT 'suggested',  -- suggested, confirmed, rejected
    evidence     TEXT,                 -- why it was linked: same URL, same name
    origin       TEXT NOT NULL,        -- 'import:youtube', 'linker:name', 'manual'
    UNIQUE (platform, identifier)
);

CREATE TABLE item_agents (
    item_id   INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    role      TEXT NOT NULL,           -- author, creator, narrator, publisher, recipient
    position  INTEGER,                 -- author order, where it matters
    evidence  TEXT,
    origin    TEXT NOT NULL,
    PRIMARY KEY (item_id, person_id, role)
);
CREATE INDEX idx_item_agents_person ON item_agents(person_id, role);

CREATE TABLE item_mentions (            -- schema:mentions
    item_id   INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    tag_id    INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    status    TEXT NOT NULL DEFAULT 'suggested',  -- suggested, confirmed, rejected
    evidence  TEXT,
    origin    TEXT NOT NULL,
    CHECK ((person_id IS NULL) <> (tag_id IS NULL))
);
CREATE UNIQUE INDEX idx_item_mentions_person ON item_mentions(item_id, person_id) WHERE person_id IS NOT NULL;
CREATE UNIQUE INDEX idx_item_mentions_tag ON item_mentions(item_id, tag_id) WHERE tag_id IS NOT NULL;
```

- An importer that knows an account for certain links it as `confirmed`.
- A rejected identity keeps its row with `status = 'rejected'`, which blocks the suggestion.

### As built (#216, step 4a)

- Migration 19 creates the four tables as proposed, and adds `activities.actor_id` (null is you).
- The agents pass (`core/agents.py`) runs after each sync that writes items, after an upload, and as `lestash db agents`.
  It reads identifiers importers already store, and gives each new account one person:

  | Source | Account | Kind | Role |
  |---|---|---|---|
  | YouTube | channel id | `organization` | `creator` |
  | LinkedIn | member or company URN | `person`, `organization` | `author` |
  | Bluesky | DID | `person` | `author` |
  | arXiv | none: a name, in order | `person` | `author` |
  | Audible | none: author, narrator and publisher names | `person`, `organization` | `author`, `narrator`, `publisher` |
  | Email | address | `person` | `author`, `recipient` |
  | Email | mailing list (`List-Id`) | `group` | `publisher` |
  | Gemini, Mistral, Claude, Claude Code | the turn's role word | `software`, or you | `author` |

- An agent known only by name is a person with no account, one per item, as a name can be several people.
  The name linker will suggest which are the same. Deleting one makes it again on the next pass.
- Deleting a person with an account keeps the account, belonging to no one, so the pass doesn't make them again.
- The pass only adds: an agent whose item later names someone else stays, until a later step re-derives them.
- `activities.actor_id` has no delete action: null means you, so a deleted person's activities must not become yours.
  Deleting a person whom activities name is refused until those activities are moved or deleted.
- An account the source marks as yours belongs to the one `is_self` person: your LinkedIn owner URN, your own Bluesky DID, the address on emails marked yours and sent under your name, and `user` turns.
  Gmail marks no message yours: a Gmail sender is you only when the address is already yours.
  Your accounts are recorded first, so an address of yours first seen on an email you received is still yours.
  When the pass first makes you, you are named from your LinkedIn profile, then your Bluesky posts; else by the first account of yours that gives a name; else "You".
  An account of yours an earlier pass gave someone else, such as your address on an email you received, moves to you when an import made it and it was that person's only account.
- Each account is `confirmed`, with its evidence (`channel id`, `member URN`) and origin (`import:<source>`).
  Nothing joins two other accounts into one person; suggestions arrive with the linker for names.
- A YouTube video with a channel name but no channel id gets no creator: the name alone could be several channels.
- A message a mailing list relays ("'Ann' via UAI Mailing List") comes from the list's address, so the list is its publisher and the poster is unnamed.
- A person named by an account's identifier, such as a URN, takes the first real name a later sighting gives.
- Free-text authors (Kobo, web pages, notes) wait, since splitting a line of names would be a guess.
- LinkedIn gives no names for members: a member not in `person_profiles` is named by their URN, 219 of 257 today.
- The detail view lists an item's people by role, each linked to their channel, profile or address.
- On a copy of the live database: 18,179 organizations, 535 people, 1 group, 3 software agents and you; 90,044 item agents.
  The pass takes 1.5 s, and 1.0 s when nothing is new.
- Not yet: `item_mentions` (filled by a name linker), retiring `person_profiles`, and `actor_id` for others' LinkedIn reactions.

### As built (#216, step 4b)

- The agents pass also fills `item_mentions` from LinkedIn tags: a post, comment or message's text attributes name a member or company URN, and where its name sits.
- Each is `confirmed`, with evidence `tagged` and origin `import:linkedin`, as a URN names one member for certain.
- Offsets count UTF-16 code units, so an emoji before a name counts two.
- A tag writes the member's name, so it also names people known only by URN.
  The longest way a name is written wins ("Matthew Thompson" over "Matthew"); a `person_profiles` name wins over both.
  A profile cut from a mention does not: an older script cut by code points, which garbled names after an emoji ("Max Langley 🤣⚖︎💩 s"). The script now cuts by UTF-16 units too.
- A LinkedIn person still named as the pass named them follows the best name the current sources give, so a longer one found later replaces it; a name you set is kept.
- The detail view lists mentions after the item's agents, as "Mentions".
- On a copy of the live database: 462 mentions of 125 people, 9 companies and you (115).
  People named by URN fall from 219 to 174.
- Not yet:
  - Hashtags, which wait for a decision on how topic tags sit beside your tags.
  - Bluesky mentions, as the importer keeps only link facets.
  - The name linker, which suggests that two people are the same.

### As built (#216, step 4c)

- Migration 20 moves each `person_profiles` row onto its LinkedIn account and person, then drops the table.
  - A name you set (source `manual` or `web`) becomes the person's name.
  - A name a script cut from a mention only names a person still named by their URN.
  - A profile URL moves to the account.
- `people.name_origin` says who set a person's name: null when the agents pass did, else `manual` or `web`.
  The pass never renames a person whose name you set.
- `lestash profiles` and `/api/profiles` keep their shape, over the people tables.
  `lestash profiles remove` stops keeping the name you set.
- List views name a LinkedIn member from their person, so 45 more members show a name than before.
- On a copy of the live database: 7 names kept as yours (you and 6 set in the app), no URL lost, and the agents pass adds nothing after.
- Not yet: `actor_id` for others' LinkedIn reactions, Bluesky mentions, hashtags and the name linker.

### As built (#216, step 4d)

- Someone else's LinkedIn reaction is a `liked` activity with their person as `actor_id`; null is still you.
  - Their account and person are made if not yet seen, named by URN until a source names them.
  - An account not confirmed gives no activity, since one without an actor would read as yours.
- Migration 21 rebuilds `activities` so its key includes the actor (`ifnull(actor_id, 0)`): two people liking one item at one time are two likes. Every row, id and index is kept.
- A comment URN names a held comment by its comment id (the changelog's `resourceId`), so a reaction or reply on your comment lands on it, not on a stub. A comment stub is merged into the comment once it is held.
- When the agents pass moves an account to you, an activity it and you both did at one time is kept once, as yours.
- `/api/items/{id}/activities` gives `actor_id` and `actor`; the detail view reads "Ann Lee liked".
- On a copy of the live database: 346 likes by 196 people; 77 comment stubs merged into your comments; your 1,586 likes unchanged; the pass adds nothing when run again.

### As built (#216, step 4e)

- The agents pass also records Bluesky mentions: the importer keeps each mention facet's DID in `metadata.facets.mentions`.
- Each is `confirmed`, with evidence `tagged` and origin `import:bluesky`, as a DID names one account for certain.
- An account not yet seen is named by its DID until a post of theirs names it.
- On a copy of the live database: 4 mentions of 2 accounts.

### Names and addresses for accounts first seen without them (#379, #380)

- A Bluesky account first seen by a mention has its DID's profile address.
  A post of theirs gives their handle, whose address then replaces it; an address set otherwise stays.
- LinkedIn's changelog gives others only by member URN, and no LinkedIn data links a URN to a name, except:
  - a mention's text, as in step 4b;
  - the export's `messages.csv`, which names each message's sender and their profile address.
- `lestash linkedin import <zip>` names each sender of a held message from `messages.csv`.
  A row in the same conversation within 2 s names them; when two rows are that close, the one with the same text.
  It names only a person still named by their URN, fills a blank address, and leaves out a sender given two names.
- People who only reacted or commented stay named by their URN: `Reactions.csv` and `Comments.csv` hold only yours, and `Invitations.csv` gives no URN.
- The app shows such a person in words, as bylines do: "A LinkedIn member", "A LinkedIn page", "A Bluesky account".
  Their page still lists the account's URN or DID.
- On a copy of the live database: 41 of 182 people named by URN are named; 141 remain, 133 members and 8 pages.
  The 2 Bluesky accounts with a DID address have no post of theirs held, so they keep it.

### LinkedIn items held twice (#244)

- Before #84 a changelog item's source id ended with the event's processedAt; now it ends with the resource id. Events imported under both made two items.
- `lestash linkedin dedupe` lists the pairs that are the very same event (same changelog event id); `--apply` merges the old copy into the current one with `merge_item`, the general form of `merge_stub`.
- Copies of different events for one resource, such as profile edits or a changed reaction, are kept.
- On a copy of the live database: 105 pairs merged (39 likes, 33 messages, 21 comments, 6 invitations, 6 posts); 48 pairs of different events kept.

### NotebookLM notebooks held twice

- A notebook's items are keyed by its Takeout folder, the one key every part of a multi-part export shares.
- Exports before November 2026 cut folder names to 50 characters and file names to 51, extension included; later ones give them in full. A rename also changes the folder.
- The importer now keeps the notebook's stable id (`metadata.notebook_id`) and its export's view time (`metadata.last_viewed`).
- Two notebook items are one notebook when they share that id; or the same creation time (to the microsecond) and title; or one's folder is among the other's earlier folders (`metadata.folders`, recorded by a merge).
- One copy is current only on evidence: a later view time, or the other's folder is its cut form, or the other's folder is among its earlier ones. Otherwise both are left alone and logged.
- The older copy is merged into the current one with `merge_item`, and its folder is added to the current copy's `metadata.folders`.
- Children match by kind and name; a cut name also matches a current name it begins. A name matching two is left alone.
- This runs after every import that stores NotebookLM notebooks. `lestash takeout dedupe-notebooks` lists the pairs; `--apply` merges them.
- Each artifact and source has no id of its own, so children are still keyed by folder and file name.
- On a copy of the live database: 16 notebooks merged; 84 of their 87 children merged into their copies; 3 notes only the old export held moved over; a second run finds none.

### One item per thing (#368)

- **The rule:** one thing is one item, however it reached LeStash.
  - How it arrived (a watch, a like, a share, a sync) is an activity of that item, never a second item.
  - A writer that can meet a thing already held finds that item by its identifier and adds to it.
  - A `source_id` names the thing, not the route it came by.
- **YouTube, before #368:** the API sync's likes made a `liked:{video_id}` item, and Takeout's `history:{video_id}` item nested under it. A share from the app made a `shared:{video_id}` item.
- **YouTube, as built:**
  - Every writer uses `history:{video_id}`: Takeout, the API sync and the share path.
  - A like from the API sync is a `liked` activity (source `youtube`) at its `liked_at`. A like both Takeout and the sync know of is kept once.
  - A share records `saved`, as before (#357).
  - Transcripts and comments name `history:` as their parent.
- **Migration 36** folds the existing copies, with `fold_video_copies` in `core/youtube_videos.py`:
  - The `history:` item is kept; else the oldest copy becomes it.
  - A copy's children, links, activities, tags, collections, people and media move with `merge_item`, which now moves people too.
  - The API description goes into `metadata.description` and the content; the copy's other metadata fills keys the item lacks.
  - History rows are tagged `migration 36`.
- On a copy of the live database (18 Nov 2026): 792 copies folded in about 3 s; 789 `liked:` items with a nested `history:` item, 2 `shared:` items with a separate one, and 1 `liked:` beside a `shared:` item. 46 lone `liked:` items became `history:` items; 163 likes became activities.

## The activity ontology

An activity is something someone did, at a time, usually to an item.

### Verbs

| Verb | Example | schema.org | ActivityStreams |
|---|---|---|---|
| `watched` | a YouTube video | `WatchAction` | `View` |
| `searched` | a YouTube query | `SearchAction` | — |
| `viewed` | a community post | `ViewAction` | `View` |
| `liked` | a video | `LikeAction` | `Like` |
| `reacted` | a LinkedIn post, other than with a Like (#320) | `ReactAction` | — |
| `shared` | a video | `ShareAction` | `Announce` |
| `commented` | on a video | `CommentAction` | `Create` |
| `prompted` | a Gemini chat | `AskAction` | `Create` |
| `created` | a Gemini Canvas, a Drive file | `CreateAction` | `Create` |
| `edited` | a Drive Doc | `UpdateAction` | `Update` |
| `annotated` | a PDF on the Kobo, drawn on with the pen; one per new PDF version an annotated state gives its paper (#473) | — (Web Annotation `oa:Annotation`) | `Create` |
| `listened` | an Audible book | `ListenAction` | `Listen` |
| `disliked` | a video | `DislikeAction` | `Dislike` |
| `read` | a Kobo book (planned, #201) | `ReadAction` | `Read` |
| `saved` | anything you shared into LeStash or captured in the app, at the time you did (#357); source `app:share`. Not `shared`, which is sharing a video with others | — | `Add` |

### Proposed table

```sql
CREATE TABLE activities (
    id          INTEGER PRIMARY KEY,
    verb        TEXT NOT NULL,
    actor_id    INTEGER REFERENCES people(id),                    -- null means you
    item_id     INTEGER REFERENCES items(id) ON DELETE CASCADE,  -- the object, if known
    occurred_at TEXT NOT NULL,                                    -- UTC
    source      TEXT NOT NULL,     -- 'takeout:youtube', 'drive-activity', ...
    context_id  INTEGER REFERENCES items(id),  -- e.g. the notebook a prompt used
    details     TEXT,              -- JSON: query text, product, client
    UNIQUE (verb, item_id, occurred_at, source)
);
CREATE INDEX idx_activities_time ON activities(occurred_at);
CREATE INDEX idx_activities_item ON activities(item_id);
```

- Replaced: migration 21 keys `activities` on `(verb, item_id, occurred_at, source, ifnull(actor_id, 0))`, so two people's likes at one time are two rows (step 4d).

- `actor_id` is null for your own activity, which is nearly all of it.
  It is set for others, such as a contact who reacted to your post.
- `item_id` is the object: the video watched, the file edited.
- A watch of a video LeStash does not hold points at a stub item for that video.
- `context_id` follows ActivityStreams `context`: the Gemini prompt that used a notebook is `prompted`, object the chat, context the notebook.
  So "used notebook" is an activity's context, not a content link kind.
- A search has no object item, so its text goes in `details`.
- Activities that make content point at it: a prompt's reply is a turn item, linked as PROV `wasGeneratedBy`.

### As built (#216, step 1)

- Migration 14 creates the table and fills it from the times lists already in item metadata; 15 indexes `context_id`.
- Two triggers on `items` recorded each new time a later import added; migration 16 removed them (step 1b).
- `occurred_at` is UTC, as `2026-11-08T17:35:03.123Z`, so different exports' precisions match.
- `actor_id` arrives with the `people` table, since SQLite refuses a foreign key to a table that doesn't exist.
- `context_id` is set to null when its item is deleted, instead of blocking the delete.
- A search points at its stored `search:` item, which holds the query; `details` repeats the query.
- The item detail view lists the item's activities.

### What moves from metadata

- `watched_times`, `searched_times` and `viewed_times` become rows.
- The item keeps a summary (`first_at`, `last_at`, counts) for listings.

### As built (#216, step 1b)

- Migration 16 removes `watched_times`, `viewed_times`, `searched_times` and `prompted_times` from item metadata.
  It first records any listed time not yet an activity.
  `item_history` keeps each item's old metadata, tagged `migration 16: times lists moved to activities`.
- The YouTube history and Gemini activity importers attach their times to each item as `ItemCreate.activities`.
- The writers that store Takeout items call `record_activities()` once the item has an id.
- A re-import reads the stored times from `activities`, then updates the count, `first_at`, `last_at` and the content summary.
- Times are no longer capped at 200 per item.
  A count can exceed the stored times for an item whose list was capped before.

### As built (#216, step 2)

- The YouTube history importer also reads `My Activity/YouTube/My Activity.json`; importer version 4.
- Watches, searches and community post views merge into the same items as the history files, by video id, query or post id.
- Likes, dislikes and shares of a video are `liked`, `disliked` and `shared` activities of its `history:` item.
  A video only liked, disliked or shared still gets that item, without a watch count.
- Subscriptions, saved playlists, poll votes and dismissed suggestions are skipped; YouTube Music and ads are skipped as before.
- Comments (`comments.csv`) are not in this export part, so they wait for a later step.
- `created_at` can then mean one thing: when the content was made, where known.

### What it enables

- "What was I working on when" becomes one query across YouTube, Gemini, Drive and Audible.
- Drive activity lands as `created` and `edited` rows against file items, without file content.

## How they meet

```mermaid
flowchart LR
  A["Activity: prompted, 5 Nov 2026"] -->|object| C["Item: Gemini chat"]
  A -->|context| N["Item: NotebookLM notebook"]
  N -->|derived_from| P["Item: arXiv paper"]
  T["Item: chat turn"] -->|part_of| C
  T -->|author| G["Person: Gemini (software)"]
  T -->|references| M["Item: Micro.blog post"]
  M -->|syndication| B["Item: Bluesky post"]
  P -->|author| R["Person: paper author"]
  V["Item: YouTube video"] -->|creator| Y["Person: channel (organization)"]
  W["Item: LinkedIn reply"] -->|in_reply_to| S["Stub item: LinkedIn post"]
  W -->|mentions| R
```

- Content links answer "what is related to this".
- Agent links answer "who made this, and what else did they make".
- Activities answer "when did I touch this, and what else then".

## Sections and representations (12 Nov 2026, #221)

- **Section:** a part of an item that isn't an item: a heading, chapter, page range or slide.
  - Its own table, tied to the item, with heading path, pages and offsets.
  - Highlights point to their section.
- **Rounds:** a chat's prompt-and-reply pairs, grouped from its turns. Not a new object.
- **Files** (by SHA-256) can carry an image vector.
- **Vectors are an index, not an object.** Each records what it represents (item, section, round or file), its model, its text recipe and a hash of the text.
- Details and the experiments that choose models and sizes: [`embeddings-design.md`](embeddings-design.md).

## Topics

`tags` maps to SKOS concepts and stays as it is. An item's subject is `schema:about`.
Each tag kind (`ad-hoc`, `category`) is a `skos:ConceptScheme`, and each tag is `skos:inScheme` its kind's scheme (#410).

## Collections (14 Nov 2026, #315, #317)

A **Collection** is a set of items you put together for a purpose: a reading list or a queue. A theme to study is a Theme, which can have several collections (27 Nov 2026, below).

- **Not a Topic.** A Topic says what an item is about (`schema:about`, a SKOS concept). A Collection says what you gathered it for.
  - Nor is it a `skos:Collection`, which groups concepts, not items.
  - The ontology papers' themes ("0 Introducing ontology"…) are Collections: each has a purpose, a reading order and a place on the Kobo.
  - A Topic has none of these.
- **Members:** a Collection *holds* items. Published terms: `prov:Collection` with `prov:hadMember`.
- **Order and notes belong to the membership, not to the item.**
  - One paper can be 2nd in "0 Introducing ontology" and 1st in "1 Ontology foundations".
  - So the place and the note sit on the membership row, as `item_agents.position` does for author order.
  - Published terms: the Collections Ontology's `co:List` of `co:ListItem`s, each with `co:index` and `co:itemContent`; schema.org's `ItemList`, `ListItem` and `position` say the same.
  - Members without a place (from before #317) come after the placed ones, newest first.
- **Where a collection is shown is bookkeeping, not a screen object.**
  - It has no card or page of its own; DCAT would still model it as a class.
  - A Collection shown on the Kobo is the same Collection.
  - Its copy there is like a DCAT Distribution of a Dataset: the same thing, made available in one place.
  - Each place records the Kobo's id for the collection (`external_id`), what was written, when, and any error.
  - Collections made on the Kobo are not LeStash's and are never read or changed.
- **Which copy a place shows:** the Kobo shows each member's Kobo book. That is the member itself, or an item linked to it by a confirmed `alternate_of` link, either way round.
- **A book that left the Kobo** (`removed_from_device`, #314) stays a member, but isn't written there.

### As built (#318)

```sql
-- collection_items: the membership (co:ListItem)
--   collection_id, item_id, added_at, note,
--   position INTEGER              -- co:index; null: no place yet (migration 28)

CREATE TABLE collection_places (    -- where a collection is shown: bookkeeping
    id INTEGER PRIMARY KEY,
    collection_id INTEGER REFERENCES collections(id) ON DELETE SET NULL,
    place TEXT NOT NULL,            -- 'kobo'
    shown INTEGER NOT NULL DEFAULT 1,
    external_id TEXT,               -- the Kobo's Shelf.Id
    external_name TEXT,
    written TEXT,                   -- JSON: the ContentIDs last written
    last_written DATETIME,
    last_error TEXT,
    UNIQUE (collection_id, place)
);
```

- A collection deleted in LeStash keeps its place row, with `collection_id` null, until the next write takes it off the Kobo. No route deletes a collection now (29 Nov 2026, Intentions).
- The write at each plug-in: `packages/lestash-kobo/README.md`, "Collections on the Kobo".

## Themes, questions and positions (27 Nov 2026, #340)

A **Theme** is a subject you are working through. It is an object in its own right, not a Collection and not a Topic.

- **What each object is for:**
  - A Topic is a label you put on items, one at a time.
  - A Collection is a reading list: what you gathered, in what order, for which device.
  - A Theme is what you are trying to understand. It holds questions, collections and your views, and they change as you learn.
- **Suggested and kept themes:**
  - Suggested themes come from the related-items graph (#266). Each is a candidate concept, as ISO 25964 calls a concept not yet approved.
  - Keep approves it, under the name you give. It creates nothing else, and never a Collection.
  - Dismiss rejects it, as now.
- **Ways back:** no decision on a theme is final.
  - **Reconsider** returns a dismissed theme to suggested, marked as reconsidered. It stays until you decide again: a rerun neither deletes nor renames it.
    - It removes any other suggestion that overlaps it by half or more, so two suggestions never cover the same items.
    - It waits while another reconsidered theme overlaps it.
  - **Set aside** archives a kept theme. It keeps its name, items, view, questions, positions and collections, and leaves the main list.
  - **Resume** returns an archived theme to kept.
  - **Drop** dismisses a kept theme, only while nothing of yours hangs off it: no view, question, position or collection, current or not. Otherwise the app offers Set aside, so your thinking is never lost.
  - An archived theme is read-only until you resume it.
  - A kept theme keeps at least one item; dropping the last is refused.
  - A kept, archived, dismissed or reconsidered theme still holds its items, so a rerun doesn't suggest them again as a new theme.
- **A theme has:**
  - a name (`skos:prefLabel`); the words it was suggested under stay as `skos:altLabel`;
  - what it covers (`skos:scopeNote`);
  - its items, the pool it was suggested from, which you can add to or drop from, down to one;
  - your view of it, kept over time;
  - any number of questions;
  - any number of collections; one collection can belong to several themes.
- **Your view of a theme:** what you think about it as a whole, in your words, with a stance.
  - Each version has two fields: its **stance** (below) and its **state**: current, superseded or withdrawn. Ending a version never changes its stance, so old versions still say what you held.
  - **Refine** moves the current version's stance up a step; **doubt** moves it back a step, from any stance above hunch.
  - **Revise** changes the answer: the old version becomes superseded, and the new one starts at the old one's stance.
  - **Withdraw** ends the current version. You can write a new view afterwards; it starts at hunch, as a first view does.
  - A version records the one it replaces in its own row, not as an item link: `revision_of` joins items, and a view is not one.
- **Questions:** narrower things you want answered within a theme. Published term: an IBIS Issue.
  - A question can be narrower than another (IBIS "specializes").
  - Each question has your positions, kept over time: an IBIS Position, versioned like a view.
  - A question is never deleted. You can withdraw it, and it stays with its positions.
- **Views and positions are not kept in step.**
  - A theme's view and its questions' positions can disagree.
  - At one time, a difference shows where more thinking is needed.
  - Over time, it shows what you learned.
  - The theme's page shows them side by side, with their dates.
- **Evidence:** a view or a position points to the items it rests on, with a CiTO property for why:
  - for: `cito:supports`, `cito:confirms`, `cito:agreesWith`, `cito:extends`;
  - background: `cito:citesAsEvidence`, `cito:discusses`, `cito:usesMethodIn`, `cito:obtainsBackgroundFrom`;
  - against: `cito:disputes`, `cito:refutes`, `cito:disagreesWith`, `cito:critiques`.
  - IBIS Arguments, a separate node for or against a position, are left out: the CiTO property on each evidence link does that job.
  - CiTO's citing end is a document; here it is a view or a position, as in micropublications.
- **Statuses (proposed):** each is a small SKOS concept scheme of LeStash's own, as `note_class` is.
  - View and position stance: hunch, to verify, held, decided, formally stated.
  - View and position state: current, superseded, withdrawn.
  - Collection: current, reference, archived. Published term: `schema:creativeWorkStatus`.
- **Not in this layer:** an agent's statements are never recorded as your view or position (#340).

```
Theme (skos:Concept)
 ├── items ─────────── the pool it was suggested from, edited by you
 ├── view ──────────── yours, over time ── evidence (CiTO) ──▶ items
 ├── questions ─────── IBIS Issues (many)
 │     └── positions ── yours, over time ── evidence (CiTO) ──▶ items
 └── collections ───── reading lists for it (many)
```

### What changes

- `themes` stays the store. Its statuses become `suggested`, `kept` (approved), `archived` and `dismissed`. A kept theme's single `collection_id` gives way to links to any number of collections.
- A kept theme stores your name apart from the words it was suggested under, so a rerun never renames it.
- Items you add to or drop from a kept theme are kept, and a rerun of `lestash db themes` never changes them.
- A rerun skips reconsidered themes: today it deletes every suggestion it doesn't find again.
- Overlap is measured both ways: a group is left out when half or more of it, or of a decided or reconsidered theme, is in the other. Today only the share of the new group counts.
- Views, questions, positions and evidence need tables; none is built yet.
- [`models/themes/`](models/themes/README.md) holds the atomicguard session's TLA+ model of this design at `1545b88`, exactly as it ran it. Its findings led to the rules above, so it models the design before them.
  - A model of the rules as they now read is pending (thompsonson/atomicguard#657).
  - It is kept unchanged. Faults found in it are filed for the next model, not fixed here: its "Drop then Reconsider" check doesn't require a Drop (thompsonson/atomicguard#659).
- The rule "a kept theme is a collection per question" in [`ux-object-model-design.md`](ux-object-model-design.md) is replaced.
- Keep in the app (#422) still asks for a name, but will approve the theme instead of making a collection.

## Intentions (29 Nov 2026)

An **Intention** is what you aim at: a statement in your words, and the items and collections that serve it. It is an object in its own right, not a kind of Theme: a theme is a subject you work through, an intention is what the work is for.

- **Named intentions on 1 Dec 2026.** They were first called objectives. An intention stays open: you follow where it leads, rather than meet a fixed point. So the state `reached` became `realised` too (migration 43).
- **Its statement is versioned.** Each version has a stance; for now the only stance is `current`. Revising it makes a new version.
- **Its state:** `active`, `faded`, `realised` or `discarded`. You choose it at any time: any state can move to any other, and none is final.
- **It is never deleted.** The database refuses.
- **What serves it:** items, stubs among them, and collections. One link per thing and intention. Links can change in every state.
- **A landmark is a role an item plays for an intention,** such as a key paper or idea that helps you find your way. It sits on the item's link, so an item can be a landmark of several intentions. Only an item can be one, not a collection. A landmark has no statement and no lifecycle of its own.
- **History, as items have it:** before each change, the whole old record is saved: statement, version, stance, state and links, with a reason. History only grows.
- **A merge keeps what served.** An item leaves LeStash only by a merge (`merge_item`), and a merge always removes the merged item. Its links move to the kept item. Where both served the same intention, one link stays, a landmark if either was. Each intention changed saves its old record.
- **Collections are not deleted.** No route deletes one, and the database refuses to delete one that serves an intention.
- **Out of scope for now:** intentions serving intentions, links between landmarks, suggested intentions, and other stances.

The behaviour is modelled in atomicguard, `docs/design/models/lestash/objectives/` at `e592dfa`, written when intentions were called objectives. Each rule of its conformance list has a test in `packages/lestash/tests/test_intentions.py`.

### As built (migrations 42 and 43)

```sql
CREATE TABLE intentions (
    id INTEGER PRIMARY KEY,
    statement TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    stance TEXT NOT NULL DEFAULT 'current',     -- only 'current' for now
    state TEXT NOT NULL DEFAULT 'active',       -- active, faded, realised, discarded
    created_at, updated_at
);                                              -- a trigger refuses DELETE

CREATE TABLE intention_links (                  -- what serves an intention
    id INTEGER PRIMARY KEY,
    intention_id INTEGER NOT NULL REFERENCES intentions(id),
    item_id INTEGER REFERENCES items(id) ON DELETE RESTRICT,
    collection_id INTEGER REFERENCES collections(id) ON DELETE RESTRICT,
    landmark INTEGER NOT NULL DEFAULT 0,        -- an item's role; never a collection's
    added_at,
    CHECK ((item_id IS NULL) != (collection_id IS NULL))
);                                              -- unique per (intention, item), (intention, collection)

CREATE TABLE intention_history (                -- the whole record before each change
    id INTEGER PRIMARY KEY,
    intention_id, statement_old, version_old, stance_old, state_old,
    links_old TEXT NOT NULL,                    -- JSON: [{item_id | collection_id, landmark}]
    changed_at, change_reason
);                                              -- triggers refuse UPDATE and DELETE
```

- Every change goes through `core/intentions.py`; the API is under `/api/intentions` and the CLI is `lestash intentions`.
- `RESTRICT` on both links: an item that serves can leave only by a merge, which moves its links first.

## Papers (7 Dec 2026, planned)

A paper is an item the owner reads as a paper: see [papers](behaviours/papers.md) and
its [mechanism](behaviours/papers-mechanism.md). Modelled before it is built; the model
lives in `docs/models/papers/`.

- **Kind:** `paper` comes from arXiv, as now, or from a flag the owner sets on the item.
  `KIND_SQL` reads the flag first; the rule changes, so a migration drops and re-adds the
  column.
- **External links are stubs.** Each external link of a paper, such as its arXiv page or
  its DOI, is a stub holding the address and identifier, linked to the paper
  `alternate_of`: the same paper in another place. A preprint and its published version
  are one paper with two such links. A stub is not a source: a paper keeps one source.
  A paper's own address stays its `url`; only its other links are stubs. No import fills
  in an external-link stub, unlike other stubs (#476; the owner, 13 Dec 2026: "This seems
  good, let's try this out and see if it works",
  [on #476](https://github.com/thompsonson/lestash/issues/476#issuecomment-7679688860)).
- **Authors are People,** in `item_agents` with role `author` and a position, as arXiv
  papers are now.
- **History covers authors and links.** `item_history` saves an item's title, author,
  content and metadata, from a trigger on `items`. Authors and links are rows in other
  tables, so changing them saves nothing today. Each history row will also save the
  item's authors, in order, and its external links, as JSON, as `intention_history` saves
  an intention's links.

```sql
ALTER TABLE item_history ADD COLUMN agents_old TEXT;  -- JSON: [{person_id, role, position}]
ALTER TABLE item_history ADD COLUMN links_old TEXT;   -- JSON: [{kind, item_id}], the far end, external links
```

- **PDF versions:** a paper's PDF versions, from the clean original to the latest
  annotated one, are versions of its file in `item_media`, as above.

## Plan

The roadmap is tracked in #222, one issue per waypoint.

**Done:** the Gemini activity importer (#214): chats with prompt and reply turns, matched to the 19 existing chats by id.

0. **Fix-ups (#215):** #208, #209 and #210, plus about 20 search queries recorded as a baseline.
1. **Ontology (#216), done 9 Nov 2026:**
   1. `activities` table, then moving timestamp lists into it.
   2. YouTube activity importer: the 76,328 watches, merged into history items by video id, plus comments.
   3. `items.held`, the `item_links` table and the linker pass.
   4. `people`, `person_identities`, `item_agents` and `item_mentions`, filled from `items.author`, then `person_profiles` retired.
   W1 closed with hashtags, the name linker and YouTube comments moved to #248.
   See "W1 as built" below.
2. **Blob store (#217):** one SHA-256 file store in `~/.local/share/lestash/`, versioned `item_media`,
   and NotebookLM generated artifacts as child items with their files, slide images included.
3. **Text extraction (#218):** Docling, OCR and faster-whisper write a file's text into its item's `content`,
   with `## Slide 7` or `## 12:34` style headings.
4. **Related items (#219):** nearest neighbours in `vec_items` become `item_links` rows with status `suggested`.
5. **Drive Activity (#220):** needs the `drive.activity.readonly` scope and a new sign-in.
   Google's reference does not say how far back activity goes, so the first query records the oldest date found.

**Later (#221):** review whether semantic search needs to cover whole items, by rerunning the waypoint 0 baseline.

The `activities` table comes first in waypoint 1, so the YouTube import writes its watches there from the start.
Each waypoint ends when its result shows in the item detail view, not only in the database.

## W1 as built

Deployed in 1.71.0 to 1.81.0, 8–9 Nov 2026. Each step's "As built" section above has the detail.

| Step | What | Release |
|---|---|---|
| 1, 1b | `activities`; times lists moved out of metadata | 1.71.0, 1.72.0 |
| 2 | YouTube watches, likes, dislikes, shares | 1.73.0 |
| 3 | `item_links` and the linker | 1.74.0 |
| 3b | `items.held` stubs; LinkedIn replies and likes | 1.75.0 |
| 4a | People, accounts, item agents | 1.76.0 |
| 4b | LinkedIn mentions | 1.77.0 |
| 4c | `person_profiles` retired; every child shown | 1.78.0 |
| 4d | Others' LinkedIn likes, with their actor | 1.79.0 |
| 4e | Bluesky mentions | 1.80.0 |
| — | LinkedIn items held twice merged (#244) | 1.81.0 |

The item detail view shows each: People, Links and Activity sections, and every child.

Moved to #248: hashtags as topic mentions, the name linker, YouTube comments.
Open from the data: #245, rows that point at deleted items.

## Decided

- A YouTube watch without a known video item points at a stub item.
- NotebookLM sources become items, reusing items LeStash already holds.
- Every YouTube channel becomes an entity; listings filter by watch count.
- A LinkedIn reaction's record is its activity: `liked` for a Like, `reacted` (`schema:ReactAction`) for any other, the reaction in `details` (#320). The `reaction` item is its source, kept out of listings.
- A stub is shown by what is known of it: its post's cached preview and author, else its kind and time, with a link to it where it lives (#320).
- A copy of a stub's post you keep (pasted text, a screenshot) is a child of the stub, marked `metadata.copy_of`, by the post's author when known and not your own content (#322). It is a part only as your notes are: a child moves with the stub into the post when that is imported. Search finds it as its stub.
- Nothing links people automatically; every match is a suggestion you confirm.
- Item links from exact identifiers count at once and can be removed; name matches wait for you.
- Gemini turns keep `user` and `model` as their author until the people tables exist.
- Imports never guess which item something belongs to; unmatched data stays separate.
- ~~No chunking for now: keyword search covers full text, and semantic search keeps one vector per item (#221).~~ Replaced on 12 Nov 2026: embed the ontology's own parts (rounds, highlights, artifacts, sections, files), not fixed-size chunks. See [`embeddings-design.md`](embeddings-design.md).
- Extracted text goes into item `content`; `item_history` keeps the text a re-extraction replaces.
- NotebookLM slide decks keep the PDF, the PPTX and every per-slide image.
- A collection shown on another device, such as the Kobo, is the same Collection, not a new object; where it is shown is bookkeeping (14 Nov 2026, #315). The Kobo's copy of a book held elsewhere is linked by `alternate_of`, not merged.
- Data from the Kobo is read, never written back, except the collections you mark in LeStash. Highlights, notes, pen notes on PDFs and notebooks become items; opening, reading and finishing books become activities (`read`, #201).
- A book that leaves the Kobo stays an item, marked `removed_from_device` with when it was first seen gone (#314). Its highlights stay with it.
- A Collection's order and notes belong to the membership, not the item, so one item has a different place in each collection (14 Nov 2026, #317). Collections map to `prov:Collection` and the Collections Ontology's `co:List`; Topics stay SKOS concepts.
- A Theme is its own object, not a Collection: kept themes are approved SKOS concepts with your view, questions (IBIS Issues), positions and collections. Views and positions cite items with CiTO, and are versioned, never kept in step. No decision on a theme is final: a dismissed one can be reconsidered, and a kept one set aside or, while it holds nothing of yours, dropped (27 Nov 2026, #340).
- A paper's external links are stub items linked `alternate_of`, never a list in its metadata; its history saves its authors and external links with each change, as an intention's does (7 Dec 2026, Papers; the owner, on the proposal: "that's really clear… we now need to update the ontology first").
- An Intention is its own object, never deleted, with a versioned statement and a state you move freely. Items and collections serve it; a landmark is a role an item plays on its link. A merge always removes the merged item and keeps a landmark if either link was one. Collections are not deleted (29 Nov 2026, Intentions).

## References

- [W3C PROV-O](https://www.w3.org/TR/prov-o/)
- [ActivityStreams 2.0 Vocabulary](https://www.w3.org/TR/activitystreams-vocabulary/)
- [schema.org CreativeWork](https://schema.org/CreativeWork), [Action](https://schema.org/Action) and [VideoObject](https://schema.org/VideoObject)
- [Google video structured data](https://developers.google.com/search/docs/appearance/structured-data/video)
- [DCMI Metadata Terms](https://www.dublincore.org/specifications/dublin-core/dcmi-terms/)
- [FOAF OnlineAccount](http://xmlns.com/foaf/spec/#term_OnlineAccount)
- [microformats h-entry](https://microformats.org/wiki/h-entry)
- [SKOS](https://www.w3.org/TR/skos-reference/)
- ISO 25964-1:2011, thesauri for information retrieval: candidate concepts
- Kunz and Rittel, *Issues as Elements of Information Systems* (1970): IBIS Issues, Positions and Arguments
- [CiTO, the Citation Typing Ontology](http://purl.org/spar/cito) (`cito:`; Peroni and Shotton, Journal of Web Semantics 17, 2012)
- Clark, Ciccarese and Goble, *Micropublications* (Journal of Biomedical Semantics 5, 2014)
- [DoCO, the Document Components Ontology](http://purl.org/spar/doco) (`doco:`)
- [Collections Ontology](http://purl.org/co/) (`co:`; Ciccarese & Peroni, Semantic Web 5(6), 2014), [schema.org ItemList](https://schema.org/ItemList)
- [DCAT 3](https://www.w3.org/TR/vocab-dcat-3/): Dataset and Distribution
- [Drive Activity API](https://developers.google.com/workspace/drive/activity/v2/reference/rest)
