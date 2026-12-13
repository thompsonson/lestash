# Embeddings: what to embed, and how to decide

Status: proposal for #221, written 12 Nov 2026, before W4 (#219, related items). The units below were agreed with Matthew on 12 Nov 2026; models, sizes and scoring are for the experiments to decide.
The evidence, with sources, is in [`embedding-research.md`](embedding-research.md).

## Why now

- W4 suggests related items from vectors, so the vectors must be right first.
- Semantic search found the expected item for 4 of the 20 baseline queries (#229), and 0 of the 10 paraphrase and "deep" ones.
- The decision should come from an experiment on LeStash's own data, not from a default.

## Where we are

- **Model:** `all-MiniLM-L6-v2`, 384 dimensions, 256 tokens (`core/embeddings.py`).
- **Text embedded:** title plus the first 500 characters, written out in three places.
- **Coverage:** 6,057 of 80,127 top-level items have a vector (7.6%).
  - Nothing has been embedded since August. Sync never embeds; only `lestash embeddings rebuild` does, and it only fills gaps.
  - Children are never embedded, so a chat is searched by its title: its 24,470 turns hold 45M characters.
- **Text past character 500:** 52% of top-level text, and 82% of children's.
- **Search:** FTS5 keyword plus vectors, fused with RRF (k = 60); near-empty items weighed down.

## What the evidence says

Measured results unless marked; details and links in the research doc.

- **The model matters more than the chunker.**
  - On real documents, fixed-size chunks did as well as or better than "semantic" chunking.
  - The best-measured gains come from a better embedder, hybrid keyword + vector search, and a reranker.
- **Search engines index whole documents but score passages.** Google's passage ranking keeps pages as the unit and adds a passage signal.
  - In research, scoring a document by its best passage (MaxP) beat its first passage on one test collection, and lost on another.
- **What others write about an item is a strong field.** Anchor text is the classic case.
  - LeStash's equivalents: comments, highlights, link text and NotebookLM summaries.
- **Chats are best searched by round,** one prompt plus its reply, for answering.
  - Whole sessions find more of the right sessions, though.
  - Adding extracted facts to the search key helped both.
- **Context helps a passage.** Prefixing each passage with where it sits cut failed retrievals in Anthropic's tests (vendor-measured).
  - The free version of this is the title and heading. The LLM version is slow on a CPU.
- **Better small models exist.**
  - `bge-small-en-v1.5` is a drop-in for MiniLM, about 10 retrieval points better and the same size of vector.
  - `granite-embedding-small-english-r2` reads 8k tokens.
  - EmbeddingGemma-300m and Qwen3-Embedding-0.6B are multilingual, which matters for the French content.
- **Related items work best from several signals,** each shown with its reason:
  - content similarity;
  - shared rare words ("more like this");
  - the graph: links, the same person or channel, the same collection, the same session.

## The ontology already carves things up

Fixed-size chunking cuts text where a counter says. LeStash's ontology already splits most content where its meaning splits, so the rule, agreed on 12 Nov 2026, is: **embed the ontology's own parts, not fixed-size chunks.**

| Object (ontology) | Unit to embed | Context to prefix | Notes |
|---|---|---|---|
| Post, comment, message | The whole item | Author; for a comment, the post it is on | A reply alone often makes no sense |
| Chat | Each round: a prompt and its reply | Chat title | A round is a pair of turns, not a new object. For Claude Code, the reply's text without tool output, or logs and diffs swamp it |
| Long document, note, paper | Its sections: headings and pages (W3 gives both) | Title and heading path | |
| Blog post, article | Whole when short; else its sections | Title and heading path | Micro.blog posts, LinkedIn articles, saved web pages |
| Book (novel) | Its highlights and notes | Book title, chapter | LeStash holds no book text, only highlights |
| Educational book | Its chapters' introductions; else its highlights | Book title, chapter | Needs the book file (EPUB, PDF) in the file store and W3 to read its chapters. Kobo highlights already record their chapter (`chapter_content_id`) |
| Notebook (NotebookLM) | Its artifacts, each split like a document | Notebook title | |
| Transcript (video, audio overview) | Speaker turns and minute headings | Title, channel | W3 already writes both |
| Slides | One per slide | Deck title | |
| Email thread | One per message | Subject | |
| Image (a file) | The image itself, with a CLIP-style model (#118) | | A separate vector space; its OCR text (W3) goes into text search too |
| Video | Title and description | Channel | 66k watch-history titles: see below |
| Search | The query | Engine | A link to what was read next, more than a target |
| Reaction | Nothing | | An activity on a post, not text of its own |
| Person, channel, collection, topic | The average of their items' vectors | | "Who writes about X"; seeds suggested themes (U7) |
| Activity, link | Not embedded | | Signals for related items, and test pairs for W4 |

- **Only long items get split,** along their own structure. Fixed size is the fallback inside a section too long for the model.
- **Search scores an item by its best part,** and the app opens it at that turn, highlight, section or slide.
- **Related items compare whole items:** an item's vector is the average of its parts'.
- **Image vectors live apart.** A text query reaches them through the image model's own text encoder; they are never averaged with text vectors.

### What the ontology gains

1. **Section:** a part of an item that isn't an item itself, such as a heading, chapter, page range or slide.
   - It has a heading path, page range and character offsets.
   - It lives in its own table, tied to its item, so thousands of them don't crowd the Timeline and Library.
   - Highlights point to their section, such as the chapter they're in.
2. **Files can be embedded:** an image's vector belongs to the file (its SHA-256), so one photo in two posts has one vector.
3. **Each vector records its provenance:**
   - what it represents: an item, a section, a round or a file;
   - the model and the text recipe;
   - a hash of the text.
   - It is an index, not something shown. A change of model or text re-embeds only what it touches.

## Machines

- **pop-mini** serves LeStash on a CPU: Ryzen 7 7735HS, 16 threads, 29 GB. It suits small models: about 130 short texts a second with MiniLM.
- **computer, a Strix Halo machine,** already transcribes for LeStash through a job folder (W3, `transcribe_worker.py`). It has an integrated GPU, an NPU and large shared memory, so the same pattern can take the heavy work:
  - the first full embedding of every part;
  - larger models in E3: Qwen3-Embedding 4B or 8B, bge-m3;
  - image vectors, and a reranker;
  - a local LLM for E8: context prefixes, generated questions and image captions, without anything leaving the house.
- **Queries embed on pop-mini,** so the query model must run there quickly. A model too big for pop-mini can only be used if queries are sent to computer, and it is often off.
- GPU support for this chip in PyTorch (ROCm) and llama.cpp (Vulkan) needs checking on the machine before relying on it.

## Experiments

Run on a copy of the database in a test environment, on a frozen test set, reporting results per kind of item.

1. **Test set.**
   - About 150 hand-written queries: known-item, paraphrase, deep, inside a chat, and French.
   - Add LLM-written queries from whole items, filtered by hand, for breadth only.
   - About 30 seed items with their related items judged. Your confirmed links are ready-made pairs.
2. **E1, baseline:** keyword alone; today's vectors alone; both fused.
3. **E2, coverage:** today's model and recipe, with every item and part embedded. This separates the coverage gap from the model gap.
4. **E3, model:** `bge-small-en-v1.5`, `granite-embedding-small-english-r2`, EmbeddingGemma (256 and 768 dimensions), Qwen3-Embedding-0.6B; on computer also Qwen3-Embedding-4B and bge-m3. Time each per 1,000 items on both machines, and per query on pop-mini.
5. **E4, units:** a check on the agreed rule. Ontology units against fixed 200- and 400-token passages and the first 512 tokens, for the fallback size inside long sections; and best part vs mean vs first part, for scoring. If fixed passages clearly win for a kind, that kind's rule is revisited.
6. **E5, chats:** round vs session vs both fused, with and without the chat title.
7. **E6, ranking:** RRF vs a tuned weighted sum; with and without a small reranker (`ms-marco-MiniLM-L6-v2`) on the top 30, timing each.
8. **E7, related items:** content alone vs adding keyword vs adding the graph, on the 30 seeds.
9. **E8, LLM context (on computer):** a short LLM-written note on where each section sits, or generated questions, against the free title-and-heading prefix.
10. **E9, images:** a CLIP model, English and multilingual, against OCR-and-caption text in the text index, on about 30 image queries.

**How to decide:**

- Use paired comparisons per kind of item, not the overall average.
- Pick the smallest model within noise of the best, because re-embedding and search time recur.

## Targets

What others reach is in [`embedding-research.md`](embedding-research.md), "Reference scores". The nearest, LongMemEval, finds the right part of a chat history in the top 10 for 69–86% of questions. Past that, gains come at a cost others have already paid for: a reranker, an LLM pass, or a much larger model.

**E1, the baseline (13 Nov 2026, live 1.101.1, draft test set of 150 queries).** Queries whose item ranked in the top 10:

| Query kind | Keyword | Semantic | Hybrid |
|---|---|---|---|
| known-item (35) | 15 | 31 | 29 |
| paraphrase (30) | 0 | 11 | 12 |
| deep (30) | 14 | 1 | 14 |
| chat (30) | 9 | 13 | 14 |
| French (25) | 9 | 10 | 12 |
| all (150), MRR@10 | 47, 0.27 | 66, 0.30 | 81, 0.39 |

- Hybrid is best overall; semantic alone is slightly ahead on known items.
- A chat query counts as found when either turn of its round is; each round is embedded once, on its prompt turn.

**Targets (agreed 13 Nov 2026), for hybrid, top 10:**

| Query kind | E1 | Target |
|---|---|---|
| known-item | 83%, MRR 0.63 | 90%+, MRR 0.8+ |
| deep | 47% | 70%+, once whole items are embedded (E2) |
| paraphrase | 40% | 60–70% |
| chat | 47% | 70%, about LongMemEval's round level |
| French | 48% | 60%+ |
| all | 54% | 75%+ |

- These are judgements against the reference scores, not a standard.
- The test set is harder than most benchmarks by design: paraphrase, deep and cross-language queries.
- Noise: with 30 queries a single score has a 95% margin of about ±18 points; across 150, about ±8. Paired, query-by-query comparison narrows it.
- When a kind reaches its target, stop tuning it; past the reference scores, extra effort rarely pays.

Results of the experiments so far: [`search-experiments.md`](search-experiments.md).

## Decisions for Matthew

- **Watch-history videos:** 66k items that are just titles.
  - Proposal: embed them, but leave them out of semantic search and related items by default.
- **LLM enrichment** (contextual prefixes, generated questions): computer can run a local LLM, so it stays local.
  - Proposal: test it as E8, and keep it only if it beats the free prefixes by enough to pay for the run.
- **Freshness, whatever the results:**
  - embed after every sync;
  - re-embed when text changes;
  - one shared recipe instead of three.
  - Proposal: build this first, with today's model, as it's needed by every option.
  - Built: `lestash embeddings refresh`, run by `lestash-embed.service` after each sync's text from files. Each vector's model, recipe and text hash are in `embedding_meta`.
- **Step 2, children (13 Nov 2026):** `core/embed_units.py` says what gets a vector and its text.
  - Chats by round: your prompt and the replies to it, after the chat title. Rounds are derived from the turns' order and roles (Gemini replies name their prompt); the vector sits on the round's first turn. Not stored, so no ontology change.
  - Comments after the start of their post; highlights after their book's title.
  - Other children (artifacts, transcripts, documents, email messages) like a top-level item, until sections split them.
  - No vector for reactions, or for a YouTube watch under the same video's like.
  - Search returns the round's first turn, as keyword search returns turns.

## The switch to EmbeddingGemma (#305)

Decided 13 Nov 2026 from the experiments (`search-experiments.md`, #303).

- **Model:** `google/embeddinggemma-300m`, 768 dimensions, cut at 512 tokens.
  - Queries use its query prompt and units its document prompt (`encode_query`, `encode_document`).
  - It is gated on Hugging Face under Google's Gemma terms; the machine's token must have accepted them.
- **Rounds** drop the chat title: `round:prompt400+replies600`.
- **Videos with only their title** (watch history, about 61k) get no vector. Keyword search still finds them.
- **The new index is built beside the old one.**
  - `vec_items` stays the index search reads. Its width tells which model made it.
  - While it is narrower than today's model, new vectors go into `vec_items_next`, and queries use the old model.
  - A whole refresh or rebuild that finishes copies `vec_items_next` into a new `vec_items` in one transaction.
  - `lestash embeddings status` says when a build is under way.
- **A full rebuild can run on another machine:** `lestash embeddings rebuild --host computer`, or `[embeddings] host` in the config.
  - Like transcripts: units go over ssh in batches of 4,000, `embed_worker.py` embeds them there at low priority, and the vectors come back.
  - Only the units' text is sent. The host keeps the worker, its environment and a copy of the model, which needs no Hugging Face account there.
  - If the host can't be reached, or a batch on it fails, the rebuild stops with an error (#309). It doesn't go on here, because pop-mini can get overloaded. `--host local` runs here on purpose.
  - Batches already stored are kept, so the next rebuild goes on from them.
  - Each rebuild is logged with the syncs, under `embeddings`. Settings → Sources shows how it ended, in the web UI and the app.
- **Routine syncs** embed here, after each sync, as before. The refresh's line in the log gives the model, time and rate.

## Supersedes

- `docs/content-and-activity-ontology-design.md`, "Decided": "No chunking for now… one vector per item (#221)". Replaced on 12 Nov 2026 by the unit rule above; the experiments choose models, sizes and scoring, not whether to split.
- `docs/vector-search-design.md`: title plus 500 characters, and embed-on-insert, which was never built.
