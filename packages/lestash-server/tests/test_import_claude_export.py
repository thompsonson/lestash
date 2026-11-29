"""POST /api/import reads a Claude data export (#88), and a second upload adds no copies."""

import io
import json
import zipfile

from lestash.core.database import get_connection

CONV, PROJECT = "conv-1", "proj-1"


def _export() -> bytes:
    message = {
        "uuid": "msg-1",
        "text": "What is active inference?",
        "content": [],
        "sender": "human",
        "created_at": "2026-03-01T10:00:00Z",
        "attachments": [],
        "files": [],
    }
    files = {
        "users.json": [{"uuid": "u1"}],
        "conversations.json": [
            {
                "uuid": CONV,
                "name": "Active inference",
                "summary": "",
                "created_at": "2026-03-01T09:59:00Z",
                "chat_messages": [message, {**message, "uuid": "msg-2", "sender": "assistant"}],
            }
        ],
        "projects.json": [
            {
                "uuid": PROJECT,
                "name": "Book",
                "description": "Chapters.",
                "prompt_template": "",
                "is_private": True,
                "created_at": "2025-04-06T13:44:44Z",
                "docs": [{"uuid": "doc-1", "filename": "ch1.md", "content": "# One"}],
            }
        ],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, json.dumps(data))
    return buf.getvalue()


def _post(client) -> dict:
    resp = client.post(
        "/api/import",
        files={"file": ("data-batch-0000.zip", io.BytesIO(_export()), "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_an_export_uploaded_twice(client, test_config) -> None:
    first = _post(client)
    assert (first["source_type"], first["items_added"], first["errors"]) == ("claude", 5, [])
    _post(client)
    with get_connection(test_config) as conn:
        rows = conn.execute(
            "SELECT i.source_type, i.source_id, p.source_id FROM items i"
            " LEFT JOIN items p ON p.id = i.parent_id"
            " WHERE i.source_type IN ('claude', 'claude-project')"
            " ORDER BY i.source_type, i.source_id"
        ).fetchall()
        imports = conn.execute(
            "SELECT json_extract(details, '$.source') FROM activities WHERE verb = 'imported'"
        ).fetchall()
    assert [tuple(r) for r in rows] == [
        ("claude", CONV, None),
        ("claude", "msg-1", CONV),
        ("claude", "msg-2", CONV),
        ("claude-project", "doc-1", PROJECT),
        ("claude-project", PROJECT, None),
    ]
    # Each upload counts for the Claude export's reminder (#403)
    assert [r[0] for r in imports] == ["claude", "claude"]


def test_a_zip_may_pass_50_mb_but_other_files_may_not(client, monkeypatch) -> None:
    """A Claude export's parts pass 50 MB (#88); the limits are lowered to test them."""
    from lestash_server.routes import imports

    monkeypatch.setattr(imports, "MAX_FILE_SIZE", 10)
    monkeypatch.setattr(imports, "MAX_ZIP_SIZE", 10_000)
    resp = client.post(
        "/api/import",
        files={"file": ("conversations-000.zip", io.BytesIO(_export()), "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    too_big = client.post(
        "/api/import", files={"file": ("notes.md", io.BytesIO(b"x" * 11), "text/markdown")}
    )
    assert too_big.status_code == 413
    monkeypatch.setattr(imports, "MAX_ZIP_SIZE", 10)
    resp = client.post(
        "/api/import",
        files={"file": ("conversations-000.zip", io.BytesIO(_export()), "application/zip")},
    )
    assert resp.status_code == 413
    assert "512 MB" in resp.json()["detail"]


def test_a_part_with_nothing_to_import_says_why(client) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "artifacts/a1/artifact.json",
            json.dumps({"id": "a1", "versions": [], "active_version": "v1"}),
        )
    resp = client.post(
        "/api/import",
        files={"file": ("frames-000.zip", io.BytesIO(buf.getvalue()), "application/zip")},
    )
    assert resp.status_code == 400
    assert "#437" in resp.json()["detail"]


def test_message_blocks_go_to_the_file_store_not_the_row(client, test_config):
    """#443: each message's blocks are one JSON file in the store, named in its metadata."""
    from lestash.core.blobs import BlobStore, store_root

    message = {
        "uuid": "msg-b",
        "text": "thinking\nHello",
        "content": [
            {"type": "thinking", "thinking": "thinking"},
            {"type": "text", "text": "Hello"},
        ],
        "sender": "assistant",
        "created_at": "2026-03-01T10:00:00Z",
        "parent_message_uuid": "msg-a",
    }
    conversation = {"uuid": "conv-b", "name": "B", "summary": "", "chat_messages": [message]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("conversations.json", json.dumps([conversation]))
    resp = client.post(
        "/api/import", files={"file": ("conversations-000.zip", buf, "application/zip")}
    )
    assert resp.status_code == 200, resp.text

    with get_connection(test_config) as conn:
        content, raw = conn.execute(
            "SELECT content, metadata FROM items WHERE source_id = 'msg-b'"
        ).fetchone()
        metadata = json.loads(raw)
        named = metadata["content_blocks"]
        recorded = conn.execute(
            "SELECT size, mime_type FROM blobs WHERE sha256 = ?", (named["sha256"],)
        ).fetchone()
    assert content == "Hello"
    assert "_content_blocks" not in metadata and metadata["parent_message_uuid"] == "msg-a"
    assert tuple(recorded) == (named["size"], "application/json")
    stored = BlobStore(store_root(test_config)).path(named["sha256"])
    assert json.loads(stored.read_text())[0] == {"type": "thinking", "thinking": "thinking"}


def test_an_import_whose_blocks_cannot_be_stored_writes_nothing(client, test_config, monkeypatch):
    from lestash.core.blobs import BlobStore

    def fail(self, stream):
        raise OSError("disk full")

    monkeypatch.setattr(BlobStore, "put_stream", fail)
    message = {"uuid": "m", "content": [{"type": "text", "text": "Hi"}], "sender": "human"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        conversation = {"uuid": "c", "name": "C", "chat_messages": [message]}
        zf.writestr("conversations.json", json.dumps([conversation]))
    resp = client.post(
        "/api/import", files={"file": ("conversations-000.zip", buf, "application/zip")}
    )
    assert resp.status_code == 500 and "disk full" in resp.json()["detail"]
    with get_connection(test_config) as conn:
        count = conn.execute("SELECT COUNT(*) FROM items WHERE source_type = 'claude'")
        assert count.fetchone()[0] == 0
