"""items.kind (SQL, migration 24) and item_kind (Python) give the same kind."""

import json
import sqlite3

import pytest
from lestash.core.kinds import KIND_SQL, KINDS, item_kind, kind_detail, kind_noun

CASES = [
    ("linkedin", {"resource_name": "ugcPosts"}, None, True, "post"),
    ("linkedin", {"resource_name": "instantReposts"}, None, True, "post"),
    ("linkedin", {"resource_name": "socialActions/likes"}, 1, True, "reaction"),
    ("linkedin", {"resource_name": "socialActions/comments"}, None, True, "comment"),
    ("linkedin", {"resource_name": "messages"}, None, True, "message"),
    ("linkedin", {"resource_name": "invitations"}, None, True, "message"),
    ("linkedin", {"resource_name": "people/positions"}, None, True, "other"),
    ("linkedin", {"resource_name": 5}, None, True, "other"),
    ("linkedin", None, None, False, "stub"),
    ("bluesky", None, None, True, "post"),
    ("bluesky", None, 3, True, "comment"),
    ("microblog", {}, None, True, "post"),
    ("youtube", {"source_subtype": "history"}, None, True, "video"),
    ("youtube", {"source_subtype": "liked"}, None, True, "video"),
    ("youtube", {"source_subtype": "post"}, None, True, "post"),
    ("youtube", {"source_subtype": "search"}, None, True, "search"),
    ("youtube", {"source_subtype": "comment"}, 5, True, "comment"),
    ("youtube", {"type": "transcript"}, 4, True, "transcript"),
    ("arxiv", None, None, True, "paper"),
    ("kobo", {"kind": "store"}, None, True, "book"),
    ("kobo", {"kind": "drive_pdf"}, None, True, "book"),
    ("kobo", {"kind": "highlight"}, 2, True, "highlight"),
    ("kobo", {"kind": "dogear"}, 2, True, "highlight"),
    ("audible", {"type": "book"}, None, True, "book"),
    ("audible", {"type": "audible.clip"}, 2, True, "highlight"),
    ("jelu", None, None, True, "book"),
    ("jelu", {"type": "notes"}, 2, True, "note"),
    ("jelu", {"type": "review"}, 2, True, "note"),
    ("jelu", {"type": "review"}, None, True, "note"),  # a review of a book not held
    ("jelu", {"type": "quote"}, 2, True, "highlight"),
    ("claude", None, None, True, "chat"),
    ("claude", None, 9, True, "turn"),
    ("claude-code", None, None, True, "chat"),
    ("mistral", None, 9, True, "turn"),
    ("gemini", {"type": "chat"}, None, True, "chat"),
    ("gemini", None, 9, True, "turn"),
    ("gemini", {"type": "canvas"}, None, True, "document"),
    ("notebooklm", {"type": "notebook"}, None, True, "notebook"),
    ("notebooklm", {"type": "artifact", "artifact_type": "slides"}, 1, True, "artifact"),
    ("notebooklm", {"type": "report"}, 1, True, "artifact"),
    ("notebooklm", {"type": "chat"}, 1, True, "chat"),
    ("notebooklm", {"type": "note"}, 1, True, "note"),
    ("notebooklm", {"type": "source"}, 1, True, "document"),
    ("claude-project", None, None, True, "project"),
    ("claude-project", {"type": "doc"}, 1, True, "document"),
    ("gmail", {"type": "thread"}, None, True, "email"),
    ("email", None, None, True, "email"),
    ("email", None, 2, True, "message"),
    ("voice", None, None, True, "note"),
    ("claude-memory", {"type": "project"}, None, True, "note"),
    ("image", None, 1, True, "image"),
    ("google-drive", None, None, True, "document"),
    ("share", None, None, True, "document"),
    ("something-new", None, None, True, "document"),
]


def _sql_kind(source_type, metadata, parent_id, held, raw=None):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE items (source_type TEXT, metadata TEXT, parent_id INTEGER, held INTEGER,"
        f" kind TEXT GENERATED ALWAYS AS ({KIND_SQL}) VIRTUAL)"
    )
    stored = raw if raw is not None else (json.dumps(metadata) if metadata is not None else None)
    conn.execute("INSERT INTO items VALUES (?, ?, ?, ?)", (source_type, stored, parent_id, held))
    return conn.execute("SELECT kind FROM items").fetchone()[0]


@pytest.mark.parametrize(("source", "metadata", "parent", "held", "expected"), CASES)
def test_sql_and_python_agree(source, metadata, parent, held, expected):
    assert item_kind(source, metadata, parent, held) == expected
    assert _sql_kind(source, metadata, parent, int(held)) == expected


def test_invalid_metadata_is_read_as_none():
    assert _sql_kind("youtube", None, None, 1, raw="{not json") == "video"
    assert _sql_kind("notebooklm", None, None, 1, raw="{not json") == "document"


def test_every_kind_has_a_label():
    assert {c[-1] for c in CASES} <= set(KINDS)


def test_artifact_detail_in_words():
    assert kind_detail("artifact", {"artifact_type": "audio_overview"}) == "Audio overview"
    assert kind_detail("artifact", {"type": "report"}) == "Report"
    assert kind_detail("video", {}) is None


def test_migration_32_relabels_stored_jelu_items(tmp_path) -> None:
    """A database made before #347 gets the new kinds for rows already stored."""
    import sqlite3

    from lestash.core.config import Config, GeneralConfig
    from lestash.core.database import apply_migrations, init_database

    config = Config(general=GeneralConfig(database_path=str(tmp_path / "t.db")))
    init_database(config)
    conn = sqlite3.connect(tmp_path / "t.db")
    # The kind column as it was before migration 32: every Jelu item a book
    conn.execute("DROP INDEX idx_items_kind")
    conn.execute("ALTER TABLE items DROP COLUMN kind")
    conn.execute(
        "ALTER TABLE items ADD COLUMN kind TEXT GENERATED ALWAYS AS"
        " (CASE WHEN source_type = 'jelu' THEN 'book' ELSE 'other' END) VIRTUAL"
    )
    conn.execute("PRAGMA user_version = 31")
    conn.execute(
        "INSERT INTO items (source_type, source_id, content, metadata)"
        """ VALUES ('jelu', 'jelu:notes:1', 'Everand audiobook', '{"type": "notes"}')"""
    )
    conn.commit()
    assert conn.execute("SELECT kind FROM items").fetchone()[0] == "book"
    apply_migrations(conn)
    assert conn.execute("SELECT kind FROM items").fetchone()[0] == "note"
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'idx_items_kind'").fetchone()
    conn.close()


def test_migration_45_relabels_stored_youtube_comments(tmp_path) -> None:
    """A database made before #478 reads a stored YouTube comment as a comment."""
    from lestash.core.config import Config, GeneralConfig
    from lestash.core.database import apply_migrations, init_database

    config = Config(general=GeneralConfig(database_path=str(tmp_path / "t.db")))
    init_database(config)
    conn = sqlite3.connect(tmp_path / "t.db")
    # The kind column as it was before migration 45: every YouTube item not a post or
    # search a video
    conn.execute("DROP INDEX idx_items_kind")
    conn.execute("ALTER TABLE items DROP COLUMN kind")
    conn.execute(
        "ALTER TABLE items ADD COLUMN kind TEXT GENERATED ALWAYS AS"
        " (CASE WHEN source_type = 'youtube' THEN 'video' ELSE 'other' END) VIRTUAL"
    )
    conn.execute("PRAGMA user_version = 44")
    conn.execute(
        "INSERT INTO items (source_type, source_id, content, metadata)"
        """ VALUES ('youtube', 'comment:Ugz1', 'Hi', '{"source_subtype": "comment"}')"""
    )
    conn.commit()
    assert conn.execute("SELECT kind FROM items").fetchone()[0] == "video"
    assert apply_migrations(conn) == 1
    assert conn.execute("SELECT kind FROM items").fetchone()[0] == "comment"
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'idx_items_kind'").fetchone()
    conn.close()


def test_kind_noun_names_one_item():
    assert kind_noun("artifact", {"artifact_type": "slides"}) == "Slide deck"
    assert kind_noun("artifact", {"artifact_type": "infographic"}) == "Infographic"
    assert kind_noun("turn", {}) == "Turn"
    assert kind_noun("nonsense", {}) is None
    # A type not listed, and none at all (#373 review round 1)
    assert kind_noun("artifact", {"artifact_type": "data_table"}) == "Data table"
    assert kind_noun("artifact", {}) == "Generated item"
    assert kind_noun("artifact", {"type": "artifact"}) == "Generated item"
    assert kind_noun("artifact", {"artifact_type": " _ARTIFACT_ "}) == "Generated item"
    assert kind_noun("artifact", {"artifact_type": "  ", "type": "report"}) == "Report"
    assert kind_noun("artifact", {"artifact_type": "\t", "type": "report"}) == "Report"
    assert kind_noun("artifact", {"artifact_type": "artifact", "type": "report"}) == "Report"
    assert kind_noun("artifact", {"type": "report"}) == "Report"
    assert kind_noun("artifact", {"artifact_type": " _ "}) == "Generated item"
