"""`lestash linkedin backfill-parents` keeps PARTIAL_UPDATE events (#444, #244)."""

import json
import tempfile
from pathlib import Path

import pytest
from lestash.core.config import Config, GeneralConfig
from lestash.core.database import get_connection, init_database
from lestash_linkedin.source import LinkedInSource
from typer.testing import CliRunner


@pytest.fixture
def config(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg = Config(general=GeneralConfig(database_path=str(Path(tmpdir) / "test.db")))
        init_database(cfg)
        monkeypatch.setattr(Config, "load", classmethod(lambda cls: cfg))
        yield cfg


def _item(conn, source_id: str, method: str, resource: str) -> int:
    metadata = {"method": method, "resource_name": resource, "raw": {"resourceId": "1"}}
    return conn.execute(
        "INSERT INTO items (source_type, source_id, content, metadata) "
        "VALUES ('linkedin', ?, 'text', ?) RETURNING id",
        (source_id, json.dumps(metadata)),
    ).fetchone()[0]


def test_backfill_parents_keeps_partial_update_events_and_what_hangs_off_them(config):
    with get_connection(config) as conn:
        created = _item(
            conn, "changelog-socialActions/comments-111", "CREATE", "socialActions/comments"
        )
        edited = _item(
            conn, "changelog-socialActions/comments-1", "PARTIAL_UPDATE", "socialActions/comments"
        )
        liked = _item(
            conn, "changelog-socialActions/likes-1", "PARTIAL_UPDATE", "socialActions/likes"
        )
        conn.execute(
            "INSERT INTO item_links (from_id, to_id, kind, origin, status) "
            "VALUES (?, ?, 'references', 'test', 'confirmed')",
            (edited, created),
        )
        conn.commit()

    result = CliRunner().invoke(LinkedInSource().get_commands(), ["backfill-parents"])
    assert result.exit_code == 0, result.output

    with get_connection(config) as conn:
        kept = {r[0] for r in conn.execute("SELECT id FROM items")}
        links = conn.execute("SELECT COUNT(*) FROM item_links WHERE from_id = ?", (edited,))
        assert {created, edited, liked} <= kept
        assert links.fetchone()[0] == 1


def test_backfill_parents_dry_run_no_longer_counts_partial_updates_as_duplicates(config):
    with get_connection(config) as conn:
        _item(conn, "changelog-socialActions/likes-1", "PARTIAL_UPDATE", "socialActions/likes")
        conn.commit()

    result = CliRunner().invoke(LinkedInSource().get_commands(), ["backfill-parents", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "PARTIAL_UPDATE" not in result.output
