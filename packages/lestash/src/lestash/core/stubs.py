"""Stub items: things LeStash knows of by their address, but does not hold.

See docs/content-and-activity-ontology-design.md, "Stub items for things not held".
A link or an activity needs an item at each end. When LeStash holds only one end, such
as your comment on a LinkedIn post it never imported, the other end is a stub:

- ``held = 0``, empty ``content``, and the address and identifier it is known by.
- Its ``source_id`` starts with ``stub:``, so no import ever writes over it.
- Default listings, search and embeddings skip it.
- When the thing itself is imported later, ``merge_stub`` moves the stub's links and
  activities onto the imported item and deletes the stub.
"""

from __future__ import annotations

import sqlite3
from contextlib import suppress
from datetime import datetime
from typing import Any

from lestash.core.database import dump_metadata
from lestash.core.intentions import move_links

STUB_PREFIX = "stub:"


def make_stub(
    conn: sqlite3.Connection,
    source_type: str,
    identifier: str,
    *,
    url: str | None = None,
    created_at: datetime | None = None,
    metadata: dict[str, Any] | None = None,
) -> int:
    """The id of the stub for ``identifier``, made if there is none yet. The caller
    commits."""
    source_id = STUB_PREFIX + identifier
    conn.execute(
        "INSERT OR IGNORE INTO items (source_type, source_id, url, content, created_at, "
        "is_own_content, metadata, held) VALUES (?, ?, ?, '', ?, 0, ?, 0)",
        (
            source_type,
            source_id,
            url,
            created_at.isoformat() if created_at else None,
            dump_metadata(metadata) if metadata else None,
        ),
    )
    row = conn.execute(
        "SELECT id FROM items WHERE source_type = ? AND source_id = ?", (source_type, source_id)
    ).fetchone()
    return int(row[0])


def merge_stub(conn: sqlite3.Connection, stub_id: int, item_id: int) -> list[int]:
    """Move a stub's links, activities, children, tags, collections and media onto the
    item it stood for, then delete it. See merge_item. The caller commits."""
    return merge_item(conn, stub_id, item_id, stub_only=True)


def merge_item(
    conn: sqlite3.Connection, from_id: int, item_id: int, *, stub_only: bool = False
) -> list[int]:
    """Move an item's links, activities, children, tags, collections, people, mentions and
    media onto another that stands for the same thing, then delete it and its embedding.

    A link, activity, tag, collection entry or person the item already has stays as it is; the
    merged copy's goes with it. A link between the two becomes a link to itself, and
    is dropped. Media move only to an item with none, so a copy's media are not added
    twice. Intention links move too, keeping a landmark if either link was one
    (core/intentions.py). With stub_only, a held item is left as it is: nothing moves
    and nothing is deleted, so a merge always removes the merged item (#448). Returns
    the ids of the children moved, whose history the caller tags. The caller commits.
    """
    if stub_only:
        row = conn.execute("SELECT held FROM items WHERE id = ?", (from_id,)).fetchone()
        if row is None or row[0]:
            return []
    for column in ("from_id", "to_id"):
        conn.execute(
            f"UPDATE OR IGNORE item_links SET {column} = ? WHERE {column} = ?",
            (item_id, from_id),
        )
    conn.execute("DELETE FROM item_links WHERE from_id = to_id AND from_id = ?", (item_id,))
    conn.execute(
        "UPDATE OR IGNORE activities SET item_id = ? WHERE item_id = ?", (item_id, from_id)
    )
    conn.execute("UPDATE activities SET context_id = ? WHERE context_id = ?", (item_id, from_id))
    # Whatever was attached: notes and other children, tags, collections, media
    moved = [
        row[0]
        for row in conn.execute(
            "UPDATE items SET parent_id = ? WHERE parent_id = ? RETURNING id", (item_id, from_id)
        ).fetchall()
    ]
    # A mention both have keeps a status you decided on the copy, if the item's is only
    # suggested; then the copy's row is dropped with it below
    conn.execute(
        "UPDATE item_mentions AS kept SET status = copy.status FROM item_mentions AS copy "
        "WHERE kept.item_id = :to AND copy.item_id = :from AND kept.status = 'suggested' "
        "AND copy.status != 'suggested' AND (kept.person_id = copy.person_id "
        "OR kept.tag_id = copy.tag_id)",
        {"to": item_id, "from": from_id},
    )
    for table in ("item_tags", "collection_items", "item_agents", "item_mentions"):
        conn.execute(
            f"UPDATE OR IGNORE {table} SET item_id = ? WHERE item_id = ?", (item_id, from_id)
        )
    conn.execute(
        "UPDATE item_media SET item_id = :to WHERE item_id = :from "
        "AND NOT EXISTS (SELECT 1 FROM item_media WHERE item_id = :to)",
        {"to": item_id, "from": from_id},
    )
    move_links(conn, from_id, item_id)
    deleted = conn.execute("DELETE FROM items WHERE id = ?", (from_id,)).rowcount
    if deleted:
        # Its embedding goes too, or semantic search would return it. The vector
        # tables need sqlite-vec, which get_connection doesn't load. No table:
        # nothing to remove
        with suppress(sqlite3.OperationalError, ImportError, AttributeError):
            from lestash.core.embeddings import delete_embedding, load_vec_extension

            try:
                delete_embedding(conn, from_id)
            except sqlite3.OperationalError:
                load_vec_extension(conn)  # once per connection: loading again fails
                delete_embedding(conn, from_id)
    return moved
