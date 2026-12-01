"""Intentions: one test per rule of the conformance list.

The model is atomicguard's docs/design/models/lestash/objectives/ at e592dfa, written when
intentions were called objectives; each test names the rule it checks, and the page ids
it cites.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from itertools import permutations

import pytest
from lestash.core import intentions as core
from lestash.core.database import get_connection
from lestash.core.intentions import STATES, IntentionError, Thing
from lestash.core.stubs import make_stub, merge_item, merge_stub


@pytest.fixture
def conn(test_db) -> Iterator[sqlite3.Connection]:
    with get_connection(test_db) as c:
        yield c


def _item(conn: sqlite3.Connection, source_id: str) -> int:
    return conn.execute(
        "INSERT INTO items (source_type, source_id, content) VALUES ('test', ?, 'text') "
        "RETURNING id",
        (source_id,),
    ).fetchone()[0]


def _collection(conn: sqlite3.Connection, name: str = "c") -> int:
    return conn.execute(
        "INSERT INTO collections (name) VALUES (?) RETURNING id", (name,)
    ).fetchone()[0]


def _links(conn: sqlite3.Connection, intention_id: int) -> dict[tuple[str, int], int]:
    return {
        (("item", r[0]) if r[0] is not None else ("collection", r[1])): r[2]
        for r in conn.execute(
            "SELECT item_id, collection_id, landmark FROM intention_links WHERE intention_id = ?",
            (intention_id,),
        )
    }


def _history_count(conn: sqlite3.Connection, intention_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM intention_history WHERE intention_id = ?", (intention_id,)
    ).fetchone()[0]


def _record(conn: sqlite3.Connection, intention_id: int) -> dict:
    o = core.get(conn, intention_id)
    links = list(
        (
            {"item_id": link.item_id, "landmark": int(link.landmark)}
            if link.item_id is not None
            else {"collection_id": link.collection_id, "landmark": int(link.landmark)}
        )
        for link in o.links
    )
    links = sorted(links, key=lambda x: json.dumps(x, sort_keys=True))
    return {
        "statement": o.statement,
        "version": o.version,
        "stance": o.stance,
        "state": o.state,
        "links": links,
    }


def _last_saved(conn: sqlite3.Connection, intention_id: int) -> dict:
    h = core.history(conn, intention_id)[0]
    return {
        "statement": h.statement,
        "version": h.version,
        "stance": h.stance,
        "state": h.state,
        "links": sorted(h.links, key=lambda x: json.dumps(x, sort_keys=True)),
    }


# LandmarkOnItems (G4g, G4h): only an item's link can be a landmark


def test_landmark_on_items_only(conn) -> None:
    o, c = core.create(conn, "o"), _collection(conn)
    with pytest.raises(IntentionError, match="only an item"):
        core.set_link(conn, o, Thing(collection_id=c), landmark=True)
    with pytest.raises(sqlite3.IntegrityError):  # and the database holds the rule too
        conn.execute(
            "INSERT INTO intention_links (intention_id, collection_id, landmark) VALUES (?, ?, 1)",
            (o, c),
        )
    i = _item(conn, "a")
    assert core.set_link(conn, o, Thing(item_id=i), landmark=True)
    assert _links(conn, o) == {("item", i): 1}


# LinksToLiveThings (G6a, G7a): no intention links to an item merged away


def test_links_to_live_things(conn) -> None:
    o = core.create(conn, "o")
    copy, kept = _item(conn, "copy"), _item(conn, "kept")
    core.set_link(conn, o, Thing(item_id=copy))
    merge_item(conn, copy, kept)
    gone = conn.execute(
        "SELECT COUNT(*) FROM intention_links l LEFT JOIN items i ON i.id = l.item_id "
        "WHERE l.item_id IS NOT NULL AND i.id IS NULL"
    ).fetchone()[0]
    assert gone == 0
    # Outside a merge, the database refuses to delete an item that serves
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM items WHERE id = ?", (kept,))


# NeverDeleted (G10): intentions are never deleted


def test_never_deleted(conn) -> None:
    o = core.create(conn, "o")
    for state in STATES:
        core.set_state(conn, o, state)
        with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
            conn.execute("DELETE FROM intentions WHERE id = ?", (o,))
    assert core.get(conn, o).id == o


# HistoryAppendOnly (G2b): history only grows


def test_history_append_only(conn) -> None:
    o = core.create(conn, "o")
    core.revise(conn, o, "o, revised")
    with pytest.raises(sqlite3.IntegrityError, match="only grows"):
        conn.execute("UPDATE intention_history SET statement_old = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="only grows"):
        conn.execute("DELETE FROM intention_history")
    assert _history_count(conn, o) == 1


# EveryChangeRecorded (A2): every change to statement, state or links saves the old
# record first


def test_every_change_recorded(conn) -> None:
    o = core.create(conn, "first")
    i, c = _item(conn, "a"), _collection(conn)
    changes = [
        lambda: core.revise(conn, o, "second"),
        lambda: core.set_state(conn, o, "faded"),
        lambda: core.set_link(conn, o, Thing(item_id=i)),
        lambda: core.set_link(conn, o, Thing(item_id=i), landmark=True),
        lambda: core.set_link(conn, o, Thing(collection_id=c)),
        lambda: core.set_link(conn, o, Thing(item_id=i), landmark=False),
        lambda: core.remove_link(conn, o, Thing(collection_id=c)),
        lambda: core.remove_link(conn, o, Thing(item_id=i)),
    ]
    for n, change in enumerate(changes, start=1):
        before = _record(conn, o)
        assert change()
        assert _history_count(conn, o) == n
        assert _last_saved(conn, o) == before
        assert _record(conn, o) != before
    # A step that changes nothing saves nothing
    assert not core.revise(conn, o, "second")
    assert not core.set_state(conn, o, "faded")
    assert not core.remove_link(conn, o, Thing(item_id=i))
    assert _history_count(conn, o) == len(changes)


def test_a_merge_saves_each_intention_it_changes(conn) -> None:
    o1, o2, untouched = core.create(conn, "o1"), core.create(conn, "o2"), core.create(conn, "o3")
    copy, kept = _item(conn, "copy"), _item(conn, "kept")
    core.set_link(conn, o1, Thing(item_id=copy))
    core.set_link(conn, o2, Thing(item_id=copy), landmark=True)
    before = {o: _record(conn, o) for o in (o1, o2)}
    counts = {o: _history_count(conn, o) for o in (o1, o2, untouched)}
    merge_item(conn, copy, kept)
    for o in (o1, o2):
        assert _history_count(conn, o) == counts[o] + 1
        assert _last_saved(conn, o) == before[o]
        assert core.history(conn, o)[0].reason == f"merge: item {copy} into {kept}"
    assert _history_count(conn, untouched) == counts[untouched]


# MergeMovesLinks (G6a, G7a): a merge moves every link of the merged item to the kept item


def test_merge_moves_links(conn) -> None:
    o1, o2 = core.create(conn, "o1"), core.create(conn, "o2")
    copy, kept = _item(conn, "copy"), _item(conn, "kept")
    core.set_link(conn, o1, Thing(item_id=copy))
    core.set_link(conn, o2, Thing(item_id=copy), landmark=True)
    merge_item(conn, copy, kept)
    assert _links(conn, o1) == {("item", kept): 0}
    assert _links(conn, o2) == {("item", kept): 1}


def test_filling_a_stub_moves_its_links(conn) -> None:
    o = core.create(conn, "o")
    stub, held = make_stub(conn, "test", "urn:x"), _item(conn, "held")
    core.set_link(conn, o, Thing(item_id=stub), landmark=True)
    merge_stub(conn, stub, held)
    assert _links(conn, o) == {("item", held): 1}


# MergeKeepsLandmark (A1): after a merge, the kept link is a landmark if either was


@pytest.mark.parametrize(
    ("copy_landmark", "kept_landmark", "expected"),
    [(False, False, 0), (True, False, 1), (False, True, 1), (True, True, 1)],
)
def test_merge_keeps_landmark(conn, copy_landmark, kept_landmark, expected) -> None:
    o = core.create(conn, "o")
    copy, kept = _item(conn, "copy"), _item(conn, "kept")
    core.set_link(conn, o, Thing(item_id=copy), landmark=copy_landmark)
    core.set_link(conn, o, Thing(item_id=kept), landmark=kept_landmark)
    merge_item(conn, copy, kept)
    assert _links(conn, o) == {("item", kept): expected}


def test_a_chain_of_merges_carries_a_link(conn) -> None:
    o = core.create(conn, "o")
    i1, i2, i3 = _item(conn, "1"), _item(conn, "2"), _item(conn, "3")
    core.set_link(conn, o, Thing(item_id=i1), landmark=True)
    core.set_link(conn, o, Thing(item_id=i3))
    merge_item(conn, i1, i2)
    merge_item(conn, i2, i3)
    assert _links(conn, o) == {("item", i3): 1}


# G8: one link per thing and intention


def test_one_link_per_thing_and_intention(conn) -> None:
    o, i, c = core.create(conn, "o"), _item(conn, "a"), _collection(conn)
    core.set_link(conn, o, Thing(item_id=i))
    core.set_link(conn, o, Thing(item_id=i), landmark=True)
    core.set_link(conn, o, Thing(collection_id=c))
    core.set_link(conn, o, Thing(collection_id=c))
    assert _links(conn, o) == {("item", i): 1, ("collection", c): 0}
    for column, value in (("item_id", i), ("collection_id", c)):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                f"INSERT INTO intention_links (intention_id, {column}) VALUES (?, ?)", (o, value)
            )


# G9, G9a: any state can move to any other, and links change in every state


@pytest.mark.parametrize(("start", "end"), list(permutations(STATES, 2)))
def test_any_state_to_any_other(conn, start, end) -> None:
    o = core.create(conn, "o")
    core.set_state(conn, o, start)
    assert core.set_state(conn, o, end)
    assert core.get(conn, o).state == end


@pytest.mark.parametrize("state", STATES)
def test_links_change_in_every_state(conn, state) -> None:
    o, i = core.create(conn, "o"), _item(conn, "a")
    core.set_state(conn, o, state)
    assert core.set_link(conn, o, Thing(item_id=i))
    assert core.set_link(conn, o, Thing(item_id=i), landmark=True)
    assert core.remove_link(conn, o, Thing(item_id=i))


# G12: a merge always removes the merged item (#448)


def test_merge_stub_leaves_a_held_item_alone(conn) -> None:
    o = core.create(conn, "o")
    held, other = _item(conn, "held"), _item(conn, "other")
    core.set_link(conn, o, Thing(item_id=held), landmark=True)
    conn.execute(
        "INSERT INTO item_links (from_id, to_id, kind, origin, status) "
        "VALUES (?, ?, 'references', 'test', 'confirmed')",
        (other, held),
    )
    tag = conn.execute("INSERT INTO tags (name) VALUES ('t') RETURNING id").fetchone()[0]
    conn.execute("INSERT INTO item_tags (item_id, tag_id) VALUES (?, ?)", (held, tag))
    assert merge_stub(conn, held, other) == []
    assert conn.execute("SELECT COUNT(*) FROM items WHERE id = ?", (held,)).fetchone()[0] == 1
    assert _links(conn, o) == {("item", held): 1}
    refs = conn.execute("SELECT from_id, to_id FROM item_links WHERE kind = 'references'")
    assert [tuple(r) for r in refs] == [(other, held)]
    assert [tuple(r) for r in conn.execute("SELECT item_id FROM item_tags")] == [(held,)]
    assert _history_count(conn, o) == 1  # only the link's own


def test_a_merge_removes_the_merged_item(conn) -> None:
    copy, kept = _item(conn, "copy"), _item(conn, "kept")
    merge_item(conn, copy, kept)
    assert conn.execute("SELECT COUNT(*) FROM items WHERE id = ?", (copy,)).fetchone()[0] == 0


# G13: deleting a collection is not an option; the database refuses one that serves


def test_a_serving_collection_cannot_be_deleted(conn) -> None:
    o, c = core.create(conn, "o"), _collection(conn)
    core.set_link(conn, o, Thing(collection_id=c))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM collections WHERE id = ?", (c,))


# A merge is one transaction: a failure leaves nothing half done


def test_a_failed_merge_changes_nothing(test_db) -> None:
    with get_connection(test_db) as c:
        o = core.create(c, "o")
        copy, kept = _item(c, "copy"), _item(c, "kept")
        core.set_link(c, o, Thing(item_id=copy), landmark=True)
        c.commit()
        saved = _history_count(c, o)
        # A row that refers to the copy, which merge_item doesn't move, blocks its delete
        c.execute("CREATE TABLE blocker (item_id INTEGER REFERENCES items(id) ON DELETE RESTRICT)")
        c.execute("INSERT INTO blocker VALUES (?)", (copy,))
        c.commit()
        with pytest.raises(sqlite3.IntegrityError):
            merge_item(c, copy, kept)
        c.rollback()
        assert _links(c, o) == {("item", copy): 1}
        assert _history_count(c, o) == saved


# Statement and stance (G2, G2a, G2d)


def test_revising_makes_a_new_version_with_the_current_stance(conn) -> None:
    o = core.create(conn, "  read the ontology papers  ")
    assert core.get(conn, o).statement == "read the ontology papers"
    core.revise(conn, o, "read the ontology papers in order")
    got = core.get(conn, o)
    assert (got.version, got.stance, got.state) == (2, "current", "active")
    assert core.history(conn, o)[0].statement == "read the ontology papers"
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE intentions SET stance = 'paused' WHERE id = ?", (o,))
    with pytest.raises(IntentionError):
        core.create(conn, "   ")


def test_serving_lists_a_things_intentions(conn) -> None:
    o1, o2, i = core.create(conn, "o1"), core.create(conn, "o2"), _item(conn, "a")
    core.set_link(conn, o1, Thing(item_id=i), landmark=True)
    core.set_link(conn, o2, Thing(item_id=i))
    assert core.serving(conn, Thing(item_id=i)) == [(o1, True), (o2, False)]


def test_linking_again_without_a_role_keeps_the_landmark(conn) -> None:
    o, i = core.create(conn, "o"), _item(conn, "a")
    core.set_link(conn, o, Thing(item_id=i), landmark=True)
    assert not core.set_link(conn, o, Thing(item_id=i))
    assert _links(conn, o) == {("item", i): 1}
    j = _item(conn, "b")
    assert core.set_link(conn, o, Thing(item_id=j))
    assert _links(conn, o)[("item", j)] == 0


def test_history_names_each_link_change(conn) -> None:
    o, i, j = core.create(conn, "o"), _item(conn, "a"), _item(conn, "b")
    core.set_link(conn, o, Thing(item_id=i))
    core.set_link(conn, o, Thing(item_id=i), landmark=True)
    core.set_link(conn, o, Thing(item_id=i), landmark=False)
    core.set_link(conn, o, Thing(item_id=j), landmark=True)
    core.remove_link(conn, o, Thing(item_id=j))
    assert [h.reason for h in core.history(conn, o)] == [
        "unlinked",
        "linked as a landmark",
        "landmark removed",
        "made a landmark",
        "linked",
    ]


def test_migration_43_renames_objectives_and_keeps_every_row(test_db) -> None:
    """Objectives become intentions with the same ids, links and history; the state
    reached becomes realised, in the record and in its history."""
    from lestash.core.database import MIGRATIONS, SCHEMA_VERSION, apply_migrations

    with get_connection(test_db) as conn:
        for table in ("intention_history", "intention_links", "intentions"):
            conn.execute(f"DROP TABLE {table}")
        conn.executescript(next(sql for v, _, sql in MIGRATIONS if v == 42))
        conn.execute("PRAGMA user_version = 42")
        item, collection = _item(conn, "a"), _collection(conn)
        conn.execute(
            "INSERT INTO objectives (id, statement, version, state) VALUES "
            "(7, 'first', 2, 'reached'), (9, 'second', 1, 'faded')"
        )
        conn.execute(
            "INSERT INTO objective_links (objective_id, item_id, landmark) VALUES (7, ?, 1)",
            (item,),
        )
        conn.execute(
            "INSERT INTO objective_links (objective_id, collection_id) VALUES (9, ?)",
            (collection,),
        )
        conn.execute(
            "INSERT INTO objective_history (objective_id, statement_old, version_old, "
            "stance_old, state_old, links_old, change_reason) VALUES "
            "(7, 'first', 1, 'current', 'reached', '[]', 'state: reached'), "
            "(9, 'second', 1, 'current', 'active', '[]', 'reached it at last')"
        )
        conn.commit()

        assert apply_migrations(conn) == SCHEMA_VERSION - 42
        rows = conn.execute("SELECT id, statement, version, state FROM intentions ORDER BY id")
        assert [tuple(r) for r in rows] == [(7, "first", 2, "realised"), (9, "second", 1, "faded")]
        links = conn.execute(
            "SELECT intention_id, item_id, collection_id, landmark FROM intention_links "
            "ORDER BY intention_id"
        )
        assert [tuple(r) for r in links] == [(7, item, None, 1), (9, None, collection, 0)]
        history = conn.execute(
            "SELECT intention_id, state_old, change_reason FROM intention_history "
            "ORDER BY intention_id"
        )
        assert [tuple(r) for r in history] == [
            (7, "realised", "state: realised"),
            (9, "active", "reached it at last"),  # your words are kept
        ]
        gone = conn.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE '%objective%'"
        ).fetchall()
        assert gone == []

        # The rules hold on the new tables: never deleted, history only grows
        with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
            conn.execute("DELETE FROM intentions WHERE id = 7")
        with pytest.raises(sqlite3.IntegrityError, match="only grows"):
            conn.execute("UPDATE intention_history SET state_old = 'faded'")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute("UPDATE intentions SET state = 'reached' WHERE id = 9")
        assert core.get(conn, 7).state == "realised"
