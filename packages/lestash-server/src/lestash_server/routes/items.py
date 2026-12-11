"""Item API endpoints."""

import json
import logging
import mimetypes
import re
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, UploadFile
from lestash.core.activities import record_saved
from lestash.core.agents import agents_for
from lestash.core.blobs import adopt_media
from lestash.core.database import (
    add_item_media,
    add_tag,
    dump_metadata,
    list_tags,
    mark_recent_history,
    max_history_id,
    remove_tag,
    save_media_file,
)
from lestash.core.embed_units import ROUND_PREFIX
from lestash.core.embeddings import re_embed_item
from lestash.core.enrichment import (
    subtype_excludes_sql,
)
from lestash.core.kinds import KINDS, kind_noun
from lestash.core.links import links_of, reject_link
from lestash.core.search import keyword_search
from lestash.models.item import Item

from lestash_server.deps import get_config, get_db
from lestash_server.enrich import enrich_item, stub_post
from lestash_server.models import (
    _UNSET,
    Activity,
    ActivityListResponse,
    AttachSuggestions,
    CopyCreateRequest,
    HistoryListResponse,
    HistoryVersion,
    HistoryVersionDetail,
    ItemAgent,
    ItemAgentListResponse,
    ItemCreateRequest,
    ItemKobo,
    ItemKoboSwitch,
    ItemLink,
    ItemLinkListResponse,
    ItemListResponse,
    ItemPatchRequest,
    ItemResponse,
    ItemVersion,
    ItemVersionLink,
    ItemVersionsResponse,
    KindFacet,
    RelatedDecision,
    RelatedSuggestion,
    RelatedSuggestionsResponse,
    TagAddRequest,
    TagListResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/items", tags=["items"])


@router.get("", response_model=ItemListResponse)
def list_items(
    source: str | None = Query(None, description="Filter by source type"),
    own: bool | None = Query(None, description="Filter own content"),
    exclude_subtype: str | None = Query(
        None, description="Comma-separated subtypes to exclude (e.g., reaction,invitation,message)"
    ),
    since: str | None = Query(None, description="Only items fetched since this ISO datetime"),
    tag: str | None = Query(None, description="Filter by tag name"),
    kind: str | None = Query(None, description="Comma-separated kinds to keep (book,paper)"),
    exclude_kind: str | None = Query(None, description="Comma-separated kinds to leave out"),
    person: int | None = Query(None, description="Items this person made, voiced or received"),
    role: str | None = Query(None, description="With person: only this role (author, creator...)"),
    intention: int | None = Query(None, description="Items that serve this intention"),
    landmark: bool | None = Query(None, description="With intention: only landmarks, or none"),
    year: str | None = Query(None, pattern=r"^\d{4}$", description="Made in this year"),
    top_level: bool = Query(False, description="Only items not part of another, whatever else"),
    sort: Literal["recent", "oldest", "title"] = Query("recent", description="Order of the list"),
    parent_id: int | None = Query(None, description="Filter to children of this parent item"),
    include_children: bool = Query(False, description="Include items that have a parent"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """List items with optional filters.

    Every filter runs in SQL before LIMIT, so each page is full and `total` is exact.
    """
    where: list[str] = []
    params: list = []
    joins = ""

    if parent_id is not None:
        where.append("items.parent_id = ?")
        params.append(parent_id)
    else:
        # A tag lists whatever carries it, a person whatever they made, and an intention
        # whatever serves it, children (a reply, a highlight) included
        if top_level or (not include_children and not tag and person is None and intention is None):
            where.append("items.parent_id IS NULL")
        # Stubs are known by their address only; their detail view shows them. One that
        # serves an intention is listed there, as you linked it
        if intention is None:
            where.append("items.held = 1")

    if tag:
        joins = (
            " JOIN item_tags ON items.id = item_tags.item_id"
            " JOIN tags ON item_tags.tag_id = tags.id"
        )
        where.append("tags.name = ?")
        params.append(tag.strip().lower())

    if source:
        where.append("items.source_type = ?")
        params.append(source)

    if own is not None:
        where.append("items.is_own_content = ?")
        params.append(own)

    if since:
        where.append("datetime(items.fetched_at) >= datetime(?)")
        params.append(since)

    if person is not None:
        agent = "SELECT 1 FROM item_agents ag WHERE ag.item_id = items.id AND ag.person_id = ?"
        params.append(person)
        if role:
            agent += " AND ag.role = ?"
            params.append(role)
        where.append(f"EXISTS ({agent})")

    if intention is not None:
        serves = (
            "SELECT 1 FROM intention_links ol WHERE ol.item_id = items.id AND ol.intention_id = ?"
        )
        params.append(intention)
        if landmark is not None:
            serves += " AND ol.landmark = ?"
            params.append(int(landmark))
        where.append(f"EXISTS ({serves})")

    if year:
        where.append("strftime('%Y', items.created_at) = ?")
        params.append(year)

    for column_values, op in ((kind, "IN"), (exclude_kind, "NOT IN")):
        values = sorted({v.strip() for v in (column_values or "").split(",") if v.strip()})
        if values:
            where.append(f"items.kind {op} ({', '.join('?' for _ in values)})")
            params.extend(values)

    excludes = sorted({s.strip() for s in (exclude_subtype or "").split(",") if s.strip()})
    if excludes:
        clause, clause_params = subtype_excludes_sql(excludes)
        where.append(clause)
        params.extend(clause_params)

    body = f"FROM items{joins}" + (" WHERE " + " AND ".join(where) if where else "")
    # Sort by fetched_at when filtering recent, otherwise by created_at
    sort_col = "fetched_at" if since else "created_at"
    order = {
        "recent": f"datetime(items.{sort_col}) DESC, items.id DESC",
        "oldest": f"datetime(items.{sort_col}) IS NULL, datetime(items.{sort_col}), items.id",
        "title": "lower(coalesce(nullif(items.title, ''), items.content)), items.id",
    }[sort]

    with get_db() as conn:
        total = conn.execute(f"SELECT COUNT(*) {body}", params).fetchone()[0]
        # Ties go to insertion order: a chat's reply, stored after its prompt with the
        # same time, sorts after it
        rows = conn.execute(
            f"SELECT items.* {body} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        items = [enrich_item(conn, Item.from_row(row)) for row in rows]

    return ItemListResponse(items=items, total=total, limit=limit, offset=offset)


FULL_TEXT = 150  # characters from which a hybrid search result counts in full


def _kinds(conn: sqlite3.Connection, ids: set[int]) -> dict[int, str]:
    """Each item's kind (core/kinds.py)."""
    found: dict[int, str] = {}
    listed = list(ids)
    for start in range(0, len(listed), 500):
        chunk = listed[start : start + 500]
        marks = ",".join("?" * len(chunk))
        found.update(
            (r[0], r[1])
            for r in conn.execute(f"SELECT id, kind FROM items WHERE id IN ({marks})", chunk)
        )
    return found


def _owners(conn: sqlite3.Connection, ids: list[int]) -> dict[int, int]:
    """For each id still held, the item it counts for: its parent if it is a part."""
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {
        r[0]: r[1] if r[1] is not None else r[0]
        for r in conn.execute(
            f"SELECT id, parent_id FROM items WHERE id IN ({marks}) AND held = 1", ids
        )
    }


# A list parameter's Query, made once (ruff B008)
_KIND_QUERY = Query(
    None, description="Only results of these kinds (core/kinds.py), such as chat or paper"
)


@router.get("/search", response_model=ItemListResponse)
def search_items(
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(20, ge=1, le=100),
    include_children: bool = Query(
        True, description="With group off: list child items as results of their own"
    ),
    group: bool = Query(
        True,
        description="One result per item: a part's match (a chat round, a comment, a "
        "highlight) counts for its item, at its best part's rank (#221)",
    ),
    mode: Literal["keyword", "semantic", "hybrid"] = Query("hybrid", description="Search mode"),
    kind: list[str] | None = _KIND_QUERY,
):
    """Search items using keyword (FTS5), semantic (vector), or hybrid mode.

    The response's facets count the kinds among everything the search found, before
    the kind filter; a kind's chip returns those same results, best first.

    Supports "phrase search", -"excluded phrase", prefix* and AND, OR, NOT; other
    punctuation is plain text
    (see lestash.core.search).
    """
    with get_db() as conn:
        fts_results: dict[int, dict] = {}
        vec_results: dict[int, float] = {}
        vec_parts: dict[int, int] = {}  # item id -> its best-matching part, by vector
        keyword_failed = False
        kinds = set(kind or [])

        # FTS5 keyword search
        if mode in ("keyword", "hybrid"):
            try:
                # Grouped, several parts of one item take one place: ask for more
                rows = keyword_search(
                    conn,
                    q,
                    limit * (4 if group else 2),
                    top_level_only=not group and not include_children,
                    snippets=True,
                )
                owner = _owners(conn, [row["id"] for row in rows]) if group else {}
                for row in rows:
                    key = owner.get(row["id"], row["id"])
                    if key in fts_results:
                        continue  # the item's better part came first
                    fts_results[key] = {
                        "row": row if key == row["id"] else None,
                        "rank": len(fts_results),
                        "snippet": row["search_snippet"],
                        "part": row["id"] if key != row["id"] else None,
                    }
            except sqlite3.Error:
                # keyword_search leaves no syntax errors, so this is the index or the
                # database (e.g. a damaged items_fts). Log it; hybrid still returns the
                # semantic results, keyword mode reports it.
                logger.warning("Keyword search failed for %r", q, exc_info=True)
                keyword_failed = True
                if mode == "keyword":
                    raise HTTPException(
                        status_code=500, detail="Keyword search failed; see the server log"
                    ) from None

        # Vector semantic search
        if mode in ("semantic", "hybrid"):
            try:
                from lestash.core.embeddings import (
                    embed_query,
                    ensure_vec_table,
                    load_vec_extension,
                    search_similar,
                )

                load_vec_extension(conn)
                ensure_vec_table(conn)
                query_emb = embed_query(conn, q)
                # Grouped, a part's hit (a round, a comment) counts for its item, at
                # the rank of its best part (#221). Ask for more, as several parts of
                # one item fill one place. Ungrouped without children, parts are dropped.
                want = limit * 2
                fetch = want if include_children and not group else want * 4
                similar = search_similar(conn, query_emb, limit=fetch)
                ids = [item_id for item_id, _distance in similar]
                owner = _owners(conn, ids)
                for item_id in ids:
                    if item_id not in owner:
                        continue  # gone since it was embedded
                    key = owner[item_id] if group else item_id
                    if key in vec_results:
                        continue
                    if not group and not include_children and key != owner[item_id]:
                        continue
                    if key != item_id:
                        vec_parts[key] = item_id
                    vec_results[key] = len(vec_results)
                    if len(vec_results) >= want:
                        break
            except Exception:
                logger.warning("Vector search failed for %r", q, exc_info=True)
                # Semantic mode has nothing else to show; hybrid with a failed keyword
                # half is caught by the check below
                if mode == "semantic":
                    raise HTTPException(
                        status_code=500, detail="Search unavailable; see the server log"
                    ) from None

        if keyword_failed and not vec_results:
            # Keyword search failed and semantic found nothing: an empty 200 would read as
            # "no results" when the search never ran properly
            raise HTTPException(status_code=500, detail="Search unavailable; see the server log")

        # A near-empty item (a session named "atomicguard" and nothing else) matches a
        # one-word query in both halves without being about it, and fusion adds the two.
        # In hybrid mode such an item's score counts by how much text it has, in full
        # from FULL_TEXT characters, never below a tenth. An item with parts (a chat, a
        # notebook) keeps its weight: its text is in them. Keyword and semantic modes
        # keep their own order. A turn that starts a round keeps its weight too: its
        # vector is of the whole round, prompt and replies. Any round recipe: the
        # old index's rounds count while a new one is built.
        weight: dict[int, float] = {}
        ids_found = list(set(fts_results) | set(vec_results))
        if ids_found and mode == "hybrid":
            marks = ",".join("?" * len(ids_found))
            for item_id, size, parts in conn.execute(
                f"SELECT id, length(content), EXISTS (SELECT 1 FROM items c"
                f" WHERE c.parent_id = items.id) OR EXISTS (SELECT 1 FROM embedding_meta m"
                f" WHERE m.item_id = items.id AND m.recipe LIKE '{ROUND_PREFIX}%')"
                f" FROM items WHERE id IN ({marks})",
                ids_found,
            ):
                if not parts:
                    weight[item_id] = max(0.1, min(1.0, (size or 0) / FULL_TEXT))

        # Merge results via RRF (Reciprocal Rank Fusion)
        k = 60  # RRF constant
        scores: dict[int, float] = {}
        all_ids = set(fts_results.keys()) | set(vec_results.keys())

        for item_id in all_ids:
            score = 0.0
            if item_id in fts_results:
                score += 1.0 / (k + fts_results[item_id]["rank"])
            if item_id in vec_results:
                score += 1.0 / (k + vec_results[item_id])
            scores[item_id] = score * weight.get(item_id, 1.0)

        # Every result found, best first; the facets count them by kind, and a kind
        # filter keeps that kind's, so a chip's count is what it returns (up to limit)
        ranked_all = sorted(scores, key=lambda x: scores[x], reverse=True)
        kind_of = _kinds(conn, set(ranked_all))
        counts = Counter(kind_of[i] for i in ranked_all if i in kind_of)
        if kinds:
            ranked_all = [i for i in ranked_all if kind_of.get(i) in kinds]
        ranked_ids = ranked_all[:limit]

        # Build response: each item, with the part that matched when it was a part,
        # and the matched words (keyword) or the part's opening (vector) as its preview
        items = []
        for item_id in ranked_ids:
            found = fts_results.get(item_id)
            hit = found["row"] if found else None
            if hit is None:
                # An owner reached through a held part may be a stub: a copy of its
                # post you keep under it is found as the stub (#322)
                hit = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            if not hit:
                continue
            enriched = enrich_item(conn, Item.from_row(hit))
            # The part that gave the preview: the keyword hit's, else the vector's. A
            # keyword hit on the item itself opens the item, with its own snippet
            part = found["part"] if found else vec_parts.get(item_id)
            if found and found["snippet"]:
                enriched.preview = found["snippet"]
            if part is not None:
                kind, text, meta = conn.execute(
                    "SELECT kind, substr(content, 1, 300), metadata FROM items WHERE id = ?",
                    (part,),
                ).fetchone() or (None, None, None)
                enriched.match_id = part
                # The artifact's type for a generated one, as in "Found in the slide deck"
                enriched.match_label = (
                    kind_noun(kind, _json_object(meta)) if isinstance(kind, str) else None
                )
                if not (found and found["snippet"]) and text:
                    enriched.preview = " ".join(text.split())[:200]
            items.append(enriched)

        facets = [
            KindFacet(kind=k, label=KINDS[k].plural if k in KINDS else k, count=n)
            for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    return ItemListResponse(items=items, total=len(items), limit=limit, offset=0, facets=facets)


# The identifier a shared link carries, matched against items' addresses and ids (#324):
# a LinkedIn post's activity id (in /posts/...-activity-<id>-... and feed URNs alike)
# and a YouTube video id
_LINKEDIN_ID = re.compile(r"(?:activity|ugcPost|share)(?::|-|%3A)(\d{15,20})", re.IGNORECASE)
_YOUTUBE_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})"
)
# What you add to an item yourself: a note, a voice note, a share, an image
_YOURS = ("note", "voice", "share", "image")
WORKED_ON_DAYS = 90


def _like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# Query parameters that track a share rather than name a page
_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|igshid|mc_\w+|si|ref|ref_src|feature|trk|rcm)$")


def _bare(url: str) -> str:
    """An address without scheme, www., fragment, tracking parameters or trailing slash,
    lowercased. Other parameters stay, sorted: on some sites they name the page."""
    rest = re.sub(r"^[a-z]+://", "", url.strip(), flags=re.IGNORECASE)
    rest = re.sub(r"^www\.", "", rest, flags=re.IGNORECASE).split("#", 1)[0]
    path, _, query = rest.partition("?")
    kept = sorted(
        part for part in query.split("&") if part and not _TRACKING.match(part.split("=", 1)[0])
    )
    path = path.rstrip("/")
    return (path + ("?" + "&".join(kept) if kept else "")).lower()


def link_match(url: str) -> tuple[str, str | None] | None:
    """A LIKE pattern (escape '\\') for items naming what the link names, and the bare
    address a match must equal, or None when the link's own id is enough."""
    url = url.strip()
    if not url:
        return None
    for found in (_LINKEDIN_ID.search(url), _YOUTUBE_ID.search(url)):
        if found:
            return f"%{found.group(1)}%", None
    bare = _bare(url)
    # Searched by its path; the parameters, which may come in another order, are
    # compared whole afterwards
    return (f"%{_like(bare.split('?', 1)[0])}%", bare) if bare else None


@router.get("/suggest", response_model=AttachSuggestions)
def suggest_items(
    url: str | None = Query(None, description="A shared link: items holding or naming it"),
    exclude: int | None = Query(None, description="An item not to offer (the one open)"),
    limit: int = Query(8, ge=1, le=30),
):
    """Items to attach to before you search (#324): those with the shared link, then
    those you added notes, shares, images or edits to, or put in a collection, lately.
    Stubs count: what is attached to one moves to the item when it is imported."""
    skip = exclude if exclude is not None else -1
    with get_db() as conn:
        same: list[sqlite3.Row] = []
        match = link_match(url or "")
        if match:
            pattern, bare = match
            order = "ORDER BY parent_id IS NOT NULL, held DESC, id DESC"
            if bare is None:
                # An id: in addresses and source ids
                same = conn.execute(
                    f"""SELECT * FROM items
                    WHERE (url LIKE ? ESCAPE '\\' OR source_id LIKE ? ESCAPE '\\')
                      AND id != ? AND kind != 'reaction' {order} LIMIT ?""",
                    [pattern, pattern, skip, limit],
                ).fetchall()
            else:
                # An address: every address containing it is checked whole, so neither a
                # site's front page matching its pages nor a crowd of them hides the one
                ids = [
                    item_id
                    for item_id, item_url in conn.execute(
                        """SELECT id, url FROM items WHERE url LIKE ? ESCAPE '\\'
                        AND id != ? AND kind != 'reaction'""",
                        [pattern, skip],
                    )
                    if _bare(item_url or "") == bare
                ]
                if ids:
                    marks = ",".join("?" * len(ids))
                    same = conn.execute(
                        f"SELECT * FROM items WHERE id IN ({marks}) {order} LIMIT ?",
                        [*ids, limit],
                    ).fetchall()
        seen = {r["id"] for r in same}
        marks = ",".join("?" * len(_YOURS))
        recent = conn.execute(
            # Your own work first (tier 0): notes, shares, images, edits; then what you
            # put in a collection (tier 1), which a script can do in bulk
            f"""SELECT i.* FROM (
                SELECT coalesce(parent_id, id) AS item_id,
                       datetime(coalesce(fetched_at, created_at)) AS at, 0 AS tier
                FROM items WHERE source_type IN ({marks})
                UNION ALL
                SELECT item_id, datetime(changed_at), 0 FROM item_history
                WHERE change_reason = 'user-edit'
                UNION ALL
                SELECT item_id, datetime(added_at), 1 FROM collection_items
            ) w JOIN items i ON i.id = w.item_id
            WHERE w.at >= datetime('now', ?) AND i.id != ?
            GROUP BY i.id ORDER BY min(w.tier), max(w.at) DESC, i.id DESC LIMIT ?""",
            [*_YOURS, f"-{WORKED_ON_DAYS} days", skip, limit + len(seen)],
        ).fetchall()
        recent = [r for r in recent if r["id"] not in seen][:limit]
        same_link = [enrich_item(conn, Item.from_row(r)) for r in same]
        worked_on = [enrich_item(conn, Item.from_row(r)) for r in recent]
    return AttachSuggestions(same_link=same_link, worked_on=worked_on)


# What the app's share and capture dialogs create: something you saved (#357)
SAVED_SOURCES = ("share", "image")


def _youtube_post_of(url: str | None) -> str | None:
    """The YouTube community post a shared link is to, if lestash-youtube is installed."""
    try:
        from lestash_youtube.posts import post_id_from_url
    except ImportError:
        return None
    return post_id_from_url(url)


def _fetch_youtube_post(item_id: int) -> None:
    """Turn a share of a YouTube post's link into the post (#489). After the answer, as
    it fetches a page and images; a failure leaves the share as it is, and is logged."""
    from lestash_youtube.posts import enrich_share

    try:
        outcome = enrich_share(item_id, config=get_config())
        logger.info("Share %d of a YouTube post: %s", item_id, outcome)
    except Exception:
        logger.exception("Could not fetch the YouTube post of share %d", item_id)


@router.post("", response_model=ItemResponse, status_code=201)
def create_item(body: ItemCreateRequest, background: BackgroundTasks):
    """Create a single item. A share of a YouTube post's link becomes the post, after
    the answer (#489)."""
    metadata_json = dump_metadata(body.metadata) if body.metadata else None
    source_id = body.source_id or body.url
    created_at = body.created_at or datetime.now(UTC)

    with get_db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO items (
                source_type, source_id, url, title, content,
                author, created_at, is_own_content, metadata, parent_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_type, source_id) DO UPDATE SET
                content = excluded.content,
                title = excluded.title,
                author = excluded.author,
                metadata = excluded.metadata,
                parent_id = excluded.parent_id
            """,
            (
                body.source_type,
                source_id,
                body.url,
                body.title,
                body.content,
                body.author,
                created_at,
                body.is_own_content,
                metadata_json,
                body.parent_id,
            ),
        )
        conn.commit()

        item_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            # Fetch by source_type + source_id if lastrowid didn't work (upsert case)
            row = conn.execute(
                "SELECT * FROM items WHERE source_type = ? AND source_id = ?",
                (body.source_type, source_id),
            ).fetchone()
        if body.source_type in SAVED_SOURCES:
            # Shared into LeStash, or an image captured: on the Timeline when saved (#357)
            record_saved(conn, row["id"])
            conn.commit()
        if body.source_type == "share" and _youtube_post_of(body.url):
            background.add_task(_fetch_youtube_post, row["id"])
        return enrich_item(conn, Item.from_row(row))


@router.get("/tags", response_model=TagListResponse)
def get_all_tags():
    """List all tags with item counts."""
    from lestash_server.models import TagInfo

    with get_db() as conn:
        return TagListResponse(
            tags=[TagInfo(**t) for t in list_tags(conn)],
        )


@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(item_id: int, body: ItemPatchRequest):
    """Partially update an item."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        if not row["held"]:
            # The stub is merged into the thing itself once imported; an edit would be lost
            raise HTTPException(status_code=409, detail=f"Item {item_id} is a stub")

        updates: list[str] = []
        params: list = []

        if body.content is not None:
            updates.append("content = ?")
            params.append(body.content)

        if body.title is not _UNSET:
            updates.append("title = ?")
            params.append(body.title)

        if body.parent_id is not _UNSET:
            new_parent = body.parent_id
            if new_parent is not None:
                if new_parent == item_id:
                    raise HTTPException(status_code=400, detail="Item cannot be its own parent")
                # Check parent exists
                if not conn.execute("SELECT 1 FROM items WHERE id = ?", (new_parent,)).fetchone():
                    raise HTTPException(
                        status_code=400, detail=f"Parent item {new_parent} not found"
                    )
                # Check for circular reference
                ancestor = new_parent
                while ancestor is not None:
                    parent_row = conn.execute(
                        "SELECT parent_id FROM items WHERE id = ?", (ancestor,)
                    ).fetchone()
                    if parent_row is None:
                        break
                    ancestor = parent_row[0]
                    if ancestor == item_id:
                        raise HTTPException(
                            status_code=400,
                            detail="Circular parent reference detected",
                        )
            updates.append("parent_id = ?")
            params.append(new_parent)

        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")

        # Only re-embed when title or content actually differ from current row,
        # not just because the client sent the field with the same value.
        text_changed = (body.content is not None and body.content != row["content"]) or (
            body.title is not _UNSET and body.title != row["title"]
        )
        pre_max = max_history_id(conn)

        params.append(item_id)
        conn.execute(
            f"UPDATE items SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        mark_recent_history(conn, pre_max, "user-edit", item_ids=[item_id])
        conn.commit()

        if text_changed:
            re_embed_item(conn, item_id)

        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return enrich_item(conn, Item.from_row(row))


def _content_preview(content: str | None, max_length: int = 200) -> str | None:
    if content is None:
        return None
    for line in content.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:max_length] + ("…" if len(stripped) > max_length else "")
    return None


def _json_object(text: str | None) -> dict | None:
    """A stored JSON object, or None when the text is empty or not an object."""
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


@router.get("/{item_id}/history", response_model=HistoryListResponse)
def list_item_history(item_id: int):
    """List all history versions for an item, newest first."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

        rows = conn.execute(
            """SELECT id, changed_at, change_reason, change_type,
                      title_old, content_old, parent_id_old
               FROM item_history WHERE item_id = ? ORDER BY id DESC""",
            (item_id,),
        ).fetchall()

        versions = [
            HistoryVersion(
                id=r["id"],
                changed_at=r["changed_at"],
                change_reason=r["change_reason"],
                change_type=r["change_type"],
                title_old=r["title_old"],
                content_preview=_content_preview(r["content_old"]),
                parent_id_old=r["parent_id_old"],
            )
            for r in rows
        ]
        return HistoryListResponse(versions=versions)


@router.get("/{item_id}/activities", response_model=ActivityListResponse)
def list_item_activities(
    item_id: int,
    limit: int = Query(100, ge=1, le=1000, description="Most activities to return"),
):
    """An item's activities (watches, searches, prompts), newest first."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        total = conn.execute(
            "SELECT COUNT(*) FROM activities WHERE item_id = ?", (item_id,)
        ).fetchone()[0]
        rows = conn.execute(
            """SELECT a.id, a.verb, a.occurred_at, a.source, a.context_id, a.details,
                   a.actor_id, p.name AS actor
               FROM activities a LEFT JOIN people p ON p.id = a.actor_id
               WHERE a.item_id = ? ORDER BY a.occurred_at DESC, a.id DESC LIMIT ?""",
            (item_id, limit),
        ).fetchall()
        return ActivityListResponse(
            activities=[
                Activity(
                    id=r["id"],
                    verb=r["verb"],
                    occurred_at=r["occurred_at"],
                    source=r["source"],
                    context_id=r["context_id"],
                    details=_json_object(r["details"]),
                    actor_id=r["actor_id"],
                    actor=r["actor"],
                )
                for r in rows
            ],
            total=total,
        )


@router.get("/{item_id}/links", response_model=ItemLinkListResponse)
def list_item_links(item_id: int):
    """An item's confirmed links to and from other items, such as a post it links."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return ItemLinkListResponse(links=[ItemLink(**link) for link in links_of(conn, item_id)])


@router.get("/{item_id}/related", response_model=RelatedSuggestionsResponse)
def list_related_suggestions(item_id: int, limit: int = Query(5, ge=1, le=50)):
    """Items from other sources suggested as related, by their vectors (#219), and
    the items you confirmed as related (#424)."""
    from lestash.core.related import confirmed_for, suggestions_for

    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return RelatedSuggestionsResponse(
            suggestions=[
                RelatedSuggestion(item=enrich_item(conn, Item.from_row(row)), score=score)
                for row, score in suggestions_for(conn, item_id, limit)
            ],
            confirmed=[
                enrich_item(conn, Item.from_row(row)) for row in confirmed_for(conn, item_id)
            ],
        )


@router.put("/{item_id}/related/{other_id}", response_model=RelatedDecision)
def decide_related(item_id: int, other_id: int, body: RelatedDecision):
    """Confirm or reject that two items are related, suggested or not. A rejected
    pair is never suggested again, nor listed as similar."""
    from lestash.core.related import decide

    if item_id == other_id:
        raise HTTPException(status_code=400, detail="An item can't be related to itself")
    with get_db() as conn:
        found = conn.execute(
            "SELECT COUNT(*) FROM items WHERE id IN (?, ?)", (item_id, other_id)
        ).fetchone()[0]
        if found < 2:
            raise HTTPException(status_code=404, detail="Item not found")
        decide(conn, item_id, other_id, body.status)
        conn.commit()
    return body


def _versions(conn, item_id: int) -> ItemVersionsResponse:
    from lestash.core.pdfs import versions

    ids = versions(conn, item_id)
    rows = {
        r["id"]: r
        for r in conn.execute(
            f"SELECT id, source_type, title, created_at FROM items "
            f"WHERE id IN ({','.join('?' * len(ids))})",
            ids,
        )
    }
    return ItemVersionsResponse(
        versions=[
            ItemVersion(
                id=i,
                source_type=rows[i]["source_type"],
                title=rows[i]["title"],
                created_at=str(rows[i]["created_at"]) if rows[i]["created_at"] else None,
            )
            for i in ids
        ]
    )


@router.get("/{item_id}/versions", response_model=ItemVersionsResponse)
def list_item_versions(item_id: int):
    """Every version of the item's document, newest first, linked by ``revision_of``."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return _versions(conn, item_id)


@router.post("/{item_id}/versions", response_model=ItemVersionsResponse)
def add_item_version(item_id: int, body: ItemVersionLink):
    """Make this item the next version of another (#338)."""
    from lestash.core.pdfs import VersionError, link_revision

    with get_db() as conn:
        try:
            link_revision(conn, item_id, body.older_id)
        except VersionError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        conn.commit()
        return _versions(conn, item_id)


def _kobo(conn, item_id: int) -> ItemKobo:
    from lestash.core.item_places import item_place

    place = item_place(conn, item_id)
    return ItemKobo(
        wanted=place.wanted,
        marked=place.marked,
        collections=place.collections,
        newest_id=place.newest_id,
        on=place.on,
        path=place.path,
        copied_at=str(place.copied_at) if place.copied_at else None,
        error=place.error,
        notes=place.notes,
        text=place.text(),
    )


@router.get("/{item_id}/kobo", response_model=ItemKobo)
def get_item_kobo(item_id: int):
    """Where an item stands on the Kobo: asked for, copied, on it (#338)."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return _kobo(conn, item_id)


@router.put("/{item_id}/kobo", response_model=ItemKobo)
def set_item_kobo(item_id: int, body: ItemKoboSwitch):
    """Ask for an item on the Kobo on its own, or stop asking. The newest version is
    copied at the next plug-in; not asking any more never takes a copy off the Kobo."""
    from lestash.core.collections import KOBO
    from lestash.core.item_places import set_wanted

    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        set_wanted(conn, item_id, KOBO, body.wanted)
        conn.commit()
        return _kobo(conn, item_id)


@router.get("/{item_id}/agents", response_model=ItemAgentListResponse)
def list_item_agents(item_id: int):
    """Who made, voiced, published or received an item, with each one's accounts."""
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return ItemAgentListResponse(agents=[ItemAgent(**a) for a in agents_for(conn, item_id)])


@router.delete("/{item_id}/links")
def remove_item_link(
    item_id: int,
    other_id: int = Query(..., description="The item at the link's other end"),
    kind: str = Query(..., description="The link's kind, such as references"),
    direction: Literal["outgoing", "incoming"] = Query("outgoing"),
):
    """Remove a link: it is marked rejected, so the linker never adds it again."""
    from_id, to_id = (item_id, other_id) if direction == "outgoing" else (other_id, item_id)
    with get_db() as conn:
        if not reject_link(conn, from_id, to_id, kind):
            raise HTTPException(status_code=404, detail="No such link")
        conn.commit()
    return {"status": "rejected"}


@router.get("/{item_id}/history/{version_id}", response_model=HistoryVersionDetail)
def get_item_history_version(item_id: int, version_id: int):
    """Get the full snapshot for one history version."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM item_history WHERE id = ? AND item_id = ?",
            (version_id, item_id),
        ).fetchone()
        if not row:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version_id} not found for item {item_id}",
            )
        return HistoryVersionDetail(
            id=row["id"],
            item_id=row["item_id"],
            changed_at=row["changed_at"],
            change_reason=row["change_reason"],
            change_type=row["change_type"],
            title_old=row["title_old"],
            content_old=row["content_old"],
            author_old=row["author_old"],
            url_old=row["url_old"],
            metadata_old=_json_object(row["metadata_old"]),
            is_own_content_old=bool(row["is_own_content_old"])
            if row["is_own_content_old"] is not None
            else None,
            parent_id_old=row["parent_id_old"],
        )


@router.post("/{item_id}/history/{version_id}/restore", response_model=ItemResponse)
def restore_item_history_version(
    item_id: int,
    version_id: int,
    restore_parent: bool = Query(
        True,
        description=(
            "If False, leave the item's current parent_id alone instead of "
            "writing the snapshot's parent_id_old. Use this for history rows "
            "captured before Migration 9, where parent_id_old is always NULL "
            "but the item may currently have a real parent."
        ),
    ),
):
    """Restore an item to a previous version.

    Writes the snapshot fields back to items; the resulting UPDATE captures
    the pre-restore state as a new history row tagged 'restore'. NULL values
    in the snapshot are written through verbatim — note that history rows
    captured before Migration 9 always have parent_id_old=NULL, so callers
    should pass `restore_parent=false` for those rows to avoid silently
    detaching a still-parented item.
    """
    with get_db() as conn:
        snapshot = conn.execute(
            "SELECT * FROM item_history WHERE id = ? AND item_id = ?",
            (version_id, item_id),
        ).fetchone()
        if not snapshot:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version_id} not found for item {item_id}",
            )

        # content has NOT NULL on items, so refuse if snapshot's content_old is NULL
        # (would be a pathological pre-trigger row).
        if snapshot["content_old"] is None:
            raise HTTPException(
                status_code=400,
                detail="Snapshot is missing content; cannot restore",
            )

        pre_max = max_history_id(conn)
        if restore_parent:
            conn.execute(
                """UPDATE items SET
                       title = ?,
                       content = ?,
                       author = ?,
                       url = ?,
                       metadata = ?,
                       is_own_content = ?,
                       parent_id = ?
                   WHERE id = ?""",
                (
                    snapshot["title_old"],
                    snapshot["content_old"],
                    snapshot["author_old"],
                    snapshot["url_old"],
                    _sorted_metadata(snapshot["metadata_old"]),
                    snapshot["is_own_content_old"],
                    snapshot["parent_id_old"],
                    item_id,
                ),
            )
        else:
            conn.execute(
                """UPDATE items SET
                       title = ?,
                       content = ?,
                       author = ?,
                       url = ?,
                       metadata = ?,
                       is_own_content = ?
                   WHERE id = ?""",
                (
                    snapshot["title_old"],
                    snapshot["content_old"],
                    snapshot["author_old"],
                    snapshot["url_old"],
                    _sorted_metadata(snapshot["metadata_old"]),
                    snapshot["is_own_content_old"],
                    item_id,
                ),
            )
        mark_recent_history(conn, pre_max, "restore", item_ids=[item_id])
        conn.commit()

        re_embed_item(conn, item_id)

        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return enrich_item(conn, Item.from_row(row))


def _stub(conn: sqlite3.Connection, item_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    if row["held"]:
        raise HTTPException(status_code=409, detail="LeStash holds this item already")
    return row


def _insert_copy(
    conn: sqlite3.Connection, stub: sqlite3.Row, source_type: str, content: str
) -> int:
    """A copy of a stub's post as its child: by the post's author when known, not
    your own content. Not committed."""
    _title, post_author = stub_post(conn, Item.from_row(stub))
    metadata = {"copy_of": stub["id"], "copied_at": datetime.now(UTC).isoformat()}
    return conn.execute(
        """INSERT INTO items (source_type, content, title, author, created_at,
                              is_own_content, metadata, parent_id)
        VALUES (?, ?, ?, ?, ?, 0, ?, ?) RETURNING id""",
        (
            source_type,
            content,
            "Screenshot" if source_type == "image" else None,
            post_author,
            datetime.now(UTC),
            dump_metadata(metadata),
            stub["id"],
        ),
    ).fetchone()[0]


@router.post("/{item_id}/copies", response_model=ItemResponse, status_code=201)
def add_copy(item_id: int, body: CopyCreateRequest):
    """Keep the pasted text of a stub's post under it (#322).

    A child, so it moves to the post when the post is imported (merge_item). It is a
    copy, not your writing: not your own content, by the post's author when known."""
    if not body.content.strip():
        raise HTTPException(status_code=422, detail="Nothing to keep: the text is empty")
    with get_db() as conn:
        new_id = _insert_copy(conn, _stub(conn, item_id), "note", body.content.strip())
        conn.commit()
        row = conn.execute("SELECT * FROM items WHERE id = ?", (new_id,)).fetchone()
        return enrich_item(conn, Item.from_row(row))


@router.post("/{item_id}/copies/screenshot", response_model=ItemResponse, status_code=201)
def add_screenshot(item_id: int, file: UploadFile):
    """Keep a screenshot of a stub's post under it (#322): an image copy and its file,
    stored together, so a failed upload leaves no empty copy."""
    mime = file.content_type or mimetypes.guess_type(file.filename or "")[0] or ""
    if not mime.startswith("image/"):
        raise HTTPException(status_code=422, detail="A screenshot must be an image")
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=422, detail="The image is empty")
    with get_db() as conn:
        new_id = _insert_copy(conn, _stub(conn, item_id), "image", "")
        rel_path = save_media_file(new_id, data, file.filename or "screenshot.png", get_config())
        media_id = add_item_media(
            conn,
            new_id,
            media_type="image",
            local_path=rel_path,
            mime_type=mime,
            source_origin="upload",
            _commit=False,
        )
        conn.commit()  # the copy and its file's row together
        try:
            adopt_media(conn, get_config(), ids=[media_id])  # into the file store
        except sqlite3.Error as e:
            logger.warning("Screenshot %s not yet in the file store: %s", media_id, e)
        row = conn.execute("SELECT * FROM items WHERE id = ?", (new_id,)).fetchone()
        return enrich_item(conn, Item.from_row(row))


@router.post("/{item_id}/preview", response_model=ItemResponse)
def fetch_stub_preview(item_id: int):
    """Fetch a LinkedIn stub's public post preview now, as the sync does in bulk, so
    the stub shows its post's text and author (#322)."""
    with get_db() as conn:
        stub = _stub(conn, item_id)
        meta = Item.from_row(stub).metadata or {}
        urn = meta.get("post_urn")
        if stub["source_type"] != "linkedin" or not isinstance(urn, str):
            raise HTTPException(status_code=422, detail="Only a LinkedIn post has a preview")
        from lestash_linkedin.feed_preview import cache_preview

        outcome, detail = cache_preview(conn, urn)
        conn.commit()
        if outcome == "429":
            raise HTTPException(status_code=429, detail="LinkedIn is limiting requests")
        if outcome == "err":
            raise HTTPException(status_code=502, detail=f"LinkedIn didn't answer: {detail}")
        if outcome == "unfetchable":
            raise HTTPException(status_code=422, detail="This post has no public preview")
        # "miss": deleted or private; the page keeps its address
        return enrich_item(conn, Item.from_row(stub))


@router.get("/{item_id}", response_model=ItemResponse)
def get_item(item_id: int):
    """Get a single item by ID."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return enrich_item(conn, Item.from_row(row))


@router.post("/{item_id}/tags", response_model=ItemResponse, status_code=201)
def add_item_tag(item_id: int, body: TagAddRequest):
    """Add a tag to an item."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        add_tag(conn, item_id, body.name)
        return enrich_item(conn, Item.from_row(row))


@router.delete("/{item_id}/tags/{tag_name}", response_model=ItemResponse)
def remove_item_tag(item_id: int, tag_name: str):
    """Remove a tag from an item."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        remove_tag(conn, item_id, tag_name)
        return enrich_item(conn, Item.from_row(row))


def _sorted_metadata(text: str | None) -> str | None:
    """A restored version's metadata, with its keys sorted as every write stores it (#441)."""
    try:
        return dump_metadata(json.loads(text)) if text else text
    except ValueError:
        return text  # not JSON: restored as it was
