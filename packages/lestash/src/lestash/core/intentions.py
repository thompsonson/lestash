"""Intentions: what you aim at, and the items and collections that serve it.

See docs/content-and-activity-ontology-design.md, "Intentions". The behaviour is
modelled in atomicguard, ``docs/design/models/lestash/objectives/`` at ``e592dfa``,
written when intentions were called objectives; the rule names below are that model's.

- An intention has a statement, versioned, with a stance (only "current" for now), and
  a state: active, faded, realised or discarded. Any state can move to any other.
- It is never deleted (``NeverDeleted``): the database refuses.
- Items and collections serve it, one link each (G8). An item's link can be a
  landmark: a role the item plays for that intention. A collection's cannot
  (``LandmarkOnItems``).
- Links change in every state.
- Before each change, the whole old record is saved in ``intention_history``:
  statement, stance, state and links (``EveryChangeRecorded``). History only grows
  (``HistoryAppendOnly``): the database refuses updates and deletes.
- A merge moves the merged item's links to the kept item; where both serve the same
  intention, the kept link is a landmark if either was (``MergeMovesLinks``,
  ``MergeKeepsLandmark``). See ``move_links``, called by ``core.stubs.merge_item``.

Every function leaves the commit to its caller.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

State = Literal["active", "faded", "realised", "discarded"]
STATES: tuple[State, ...] = ("active", "faded", "realised", "discarded")
Stance = Literal["current"]
STANCES: tuple[Stance, ...] = ("current",)


class IntentionError(ValueError):
    """A change the rules don't allow, or to something that isn't there."""


@dataclass(frozen=True)
class Thing:
    """What serves an intention: exactly one of an item or a collection."""

    item_id: int | None = None
    collection_id: int | None = None

    def __post_init__(self) -> None:
        if (self.item_id is None) == (self.collection_id is None):
            raise IntentionError("give exactly one of an item or a collection")

    @property
    def column(self) -> str:
        return "item_id" if self.item_id is not None else "collection_id"

    @property
    def id(self) -> int:
        return self.item_id if self.item_id is not None else self.collection_id  # type: ignore[return-value]


def _links(conn: sqlite3.Connection, intention_id: int) -> list[dict[str, int]]:
    """The intention's links, in a fixed order, as history saves them."""
    rows = conn.execute(
        "SELECT item_id, collection_id, landmark FROM intention_links WHERE intention_id = ? "
        "ORDER BY item_id IS NULL, item_id, collection_id",
        (intention_id,),
    ).fetchall()
    links = []
    for item_id, collection_id, landmark in rows:
        link = {"item_id": item_id} if item_id is not None else {"collection_id": collection_id}
        link["landmark"] = landmark
        links.append(link)
    return links


def _row(conn: sqlite3.Connection, intention_id: int) -> sqlite3.Row | tuple:
    row = conn.execute(
        "SELECT statement, version, stance, state FROM intentions WHERE id = ?",
        (intention_id,),
    ).fetchone()
    if row is None:
        raise IntentionError(f"intention {intention_id} not found")
    return row


def _save(conn: sqlite3.Connection, intention_id: int, reason: str) -> None:
    """Save the intention's whole record as it is now, before a change."""
    statement, version, stance, state = tuple(_row(conn, intention_id))
    conn.execute(
        "INSERT INTO intention_history (intention_id, statement_old, version_old, stance_old, "
        "state_old, links_old, change_reason) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            intention_id,
            statement,
            version,
            stance,
            state,
            json.dumps(_links(conn, intention_id), sort_keys=True),
            reason,
        ),
    )


def _touch(conn: sqlite3.Connection, intention_id: int) -> None:
    conn.execute(
        "UPDATE intentions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (intention_id,)
    )


def create(conn: sqlite3.Connection, statement: str) -> int:
    """A new intention, active, at version 1 of its statement, with nothing serving it."""
    statement = statement.strip()
    if not statement:
        raise IntentionError("an intention needs a statement")
    return int(
        conn.execute(
            "INSERT INTO intentions (statement) VALUES (?) RETURNING id", (statement,)
        ).fetchone()[0]
    )


def revise(
    conn: sqlite3.Connection, intention_id: int, statement: str, reason: str | None = None
) -> bool:
    """A new version of the statement. False if it is the same text: nothing changes."""
    statement = statement.strip()
    if not statement:
        raise IntentionError("an intention needs a statement")
    if _row(conn, intention_id)[0] == statement:
        return False
    _save(conn, intention_id, reason or "revised")
    conn.execute(
        "UPDATE intentions SET statement = ?, version = version + 1 WHERE id = ?",
        (statement, intention_id),
    )
    _touch(conn, intention_id)
    return True


def set_state(
    conn: sqlite3.Connection, intention_id: int, state: str, reason: str | None = None
) -> bool:
    """Move to any state (G9). False if it is already there: nothing changes."""
    if state not in STATES:
        raise IntentionError(f"state must be one of {', '.join(STATES)}")
    if _row(conn, intention_id)[3] == state:
        return False
    _save(conn, intention_id, reason or f"state: {state}")
    conn.execute("UPDATE intentions SET state = ? WHERE id = ?", (state, intention_id))
    _touch(conn, intention_id)
    return True


def _link(conn: sqlite3.Connection, intention_id: int, thing: Thing) -> tuple[int, int] | None:
    row = conn.execute(
        f"SELECT id, landmark FROM intention_links WHERE intention_id = ? AND {thing.column} = ?",
        (intention_id, thing.id),
    ).fetchone()
    return (row[0], row[1]) if row else None


def set_link(
    conn: sqlite3.Connection,
    intention_id: int,
    thing: Thing,
    *,
    landmark: bool | None = None,
    reason: str | None = None,
) -> bool:
    """Link a thing to the intention, or change whether it is a landmark, in any state.

    One link per thing and intention (G8): linking again updates it. ``landmark`` None
    keeps an existing link's role, and makes a new link a plain one. False if nothing
    changes.
    """
    _row(conn, intention_id)
    if landmark and thing.item_id is None:
        raise IntentionError("only an item can be a landmark")
    table = "items" if thing.item_id is not None else "collections"
    if conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (thing.id,)).fetchone() is None:
        raise IntentionError(f"{table[:-1]} {thing.id} not found")
    current = _link(conn, intention_id, thing)
    if landmark is None:
        landmark = bool(current[1]) if current is not None else False
    if current is not None and current[1] == int(landmark):
        return False
    if current is None:
        default = "linked as a landmark" if landmark else "linked"
    else:
        default = "made a landmark" if landmark else "landmark removed"
    _save(conn, intention_id, reason or default)
    if current is None:
        conn.execute(
            f"INSERT INTO intention_links (intention_id, {thing.column}, landmark) "
            "VALUES (?, ?, ?)",
            (intention_id, thing.id, int(landmark)),
        )
    else:
        conn.execute(
            "UPDATE intention_links SET landmark = ? WHERE id = ?", (int(landmark), current[0])
        )
    _touch(conn, intention_id)
    return True


def remove_link(
    conn: sqlite3.Connection, intention_id: int, thing: Thing, reason: str | None = None
) -> bool:
    """Remove a thing's link to the intention, in any state. False if there was none."""
    _row(conn, intention_id)
    current = _link(conn, intention_id, thing)
    if current is None:
        return False
    _save(conn, intention_id, reason or "unlinked")
    conn.execute("DELETE FROM intention_links WHERE id = ?", (current[0],))
    _touch(conn, intention_id)
    return True


def move_links(conn: sqlite3.Connection, from_id: int, to_id: int) -> int:
    """For a merge of item ``from_id`` into ``to_id``: move its links to the kept item.

    Where both serve the same intention, one link stays, a landmark if either was (A1).
    Each intention changed saves its old record first. Returns how many intentions
    changed. Called by ``merge_item``, in the merge's transaction.
    """
    rows = conn.execute(
        "SELECT id, intention_id, landmark FROM intention_links WHERE item_id = ?", (from_id,)
    ).fetchall()
    reason = f"merge: item {from_id} into {to_id}"
    for link_id, intention_id, landmark in rows:
        _save(conn, intention_id, reason)
        kept = _link(conn, intention_id, Thing(item_id=to_id))
        if kept is None:
            conn.execute("UPDATE intention_links SET item_id = ? WHERE id = ?", (to_id, link_id))
        else:
            if landmark and not kept[1]:
                conn.execute("UPDATE intention_links SET landmark = 1 WHERE id = ?", (kept[0],))
            conn.execute("DELETE FROM intention_links WHERE id = ?", (link_id,))
        _touch(conn, intention_id)
    return len(rows)


@dataclass(frozen=True)
class Link:
    item_id: int | None
    collection_id: int | None
    landmark: bool
    added_at: str


@dataclass(frozen=True)
class Intention:
    id: int
    statement: str
    version: int
    stance: str
    state: str
    created_at: str
    updated_at: str
    links: tuple[Link, ...]


def get(conn: sqlite3.Connection, intention_id: int) -> Intention:
    row = conn.execute(
        "SELECT id, statement, version, stance, state, created_at, updated_at "
        "FROM intentions WHERE id = ?",
        (intention_id,),
    ).fetchone()
    if row is None:
        raise IntentionError(f"intention {intention_id} not found")
    links = tuple(
        Link(r[0], r[1], bool(r[2]), r[3])
        for r in conn.execute(
            "SELECT item_id, collection_id, landmark, added_at FROM intention_links "
            "WHERE intention_id = ? ORDER BY landmark DESC, added_at, id",
            (intention_id,),
        )
    )
    return Intention(
        id=row[0],
        statement=row[1],
        version=row[2],
        stance=row[3],
        state=row[4],
        created_at=row[5],
        updated_at=row[6],
        links=links,
    )


def list_intentions(conn: sqlite3.Connection, state: str | None = None) -> list[Intention]:
    """Every intention, or those in one state; most recently changed first."""
    sql = "SELECT id FROM intentions"
    args: tuple[str, ...] = ()
    if state is not None:
        if state not in STATES:
            raise IntentionError(f"state must be one of {', '.join(STATES)}")
        sql += " WHERE state = ?"
        args = (state,)
    ids = [r[0] for r in conn.execute(sql + " ORDER BY updated_at DESC, id DESC", args)]
    return [get(conn, i) for i in ids]


@dataclass(frozen=True)
class HistoryEntry:
    id: int
    statement: str
    version: int
    stance: str
    state: str
    links: list[dict[str, int]]
    changed_at: str
    reason: str | None


def history(conn: sqlite3.Connection, intention_id: int) -> list[HistoryEntry]:
    """The intention's saved records, newest first."""
    _row(conn, intention_id)
    return [
        HistoryEntry(r[0], r[1], r[2], r[3], r[4], json.loads(r[5]), r[6], r[7])
        for r in conn.execute(
            "SELECT id, statement_old, version_old, stance_old, state_old, links_old, "
            "changed_at, change_reason FROM intention_history WHERE intention_id = ? "
            "ORDER BY id DESC",
            (intention_id,),
        )
    ]


def serving(conn: sqlite3.Connection, thing: Thing) -> list[tuple[int, bool]]:
    """The intentions a thing serves, with whether it is a landmark of each."""
    return [
        (r[0], bool(r[1]))
        for r in conn.execute(
            f"SELECT intention_id, landmark FROM intention_links WHERE {thing.column} = ? "
            "ORDER BY intention_id",
            (thing.id,),
        )
    ]
