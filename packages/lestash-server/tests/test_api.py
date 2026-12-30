"""Tests for the LeStash API server endpoints."""

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from lestash.core.database import get_connection


class TestHealth:
    """Test /api/health endpoint."""

    def test_health_returns_ok(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["version"]
        assert data["items"] == 5


class TestItems:
    """Test /api/items endpoints."""

    def test_list_items(self, client):
        resp = client.get("/api/items")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 5
        assert len(data["items"]) == 5
        assert data["limit"] == 20
        assert data["offset"] == 0

    def test_list_items_with_limit(self, client):
        resp = client.get("/api/items?limit=2")
        data = resp.json()
        assert len(data["items"]) == 2
        assert data["total"] == 5

    def test_list_items_with_offset(self, client):
        resp = client.get("/api/items?limit=2&offset=3")
        data = resp.json()
        assert len(data["items"]) == 2
        assert data["total"] == 5

    def test_list_items_filter_by_source(self, client):
        resp = client.get("/api/items?source=linkedin")
        data = resp.json()
        assert data["total"] == 2
        assert all(i["source_type"] == "linkedin" for i in data["items"])

    def test_list_items_filter_own(self, client):
        resp = client.get("/api/items?own=true")
        data = resp.json()
        assert data["total"] == 2
        assert all(i["is_own_content"] for i in data["items"])

    def test_list_items_enriched_fields(self, client):
        resp = client.get("/api/items?limit=1&source=linkedin")
        item = resp.json()["items"][0]
        assert "subtype" in item
        assert "author_display" in item
        assert "actor_display" in item
        assert "preview" in item

    def test_get_item_by_id(self, client):
        # First get an item ID
        items = client.get("/api/items?limit=1").json()["items"]
        item_id = items[0]["id"]

        resp = client.get(f"/api/items/{item_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == item_id
        assert "content" in data
        assert "subtype" in data

    def test_get_item_not_found(self, client):
        resp = client.get("/api/items/999999")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    def test_search_items(self, client):
        resp = client.get("/api/items/search?q=Python")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) > 0

    def test_search_no_results(self, client):
        resp = client.get("/api/items/search?q=xyznonexistent")
        assert resp.status_code == 200
        assert len(resp.json()["items"]) == 0

    def test_search_requires_query(self, client):
        resp = client.get("/api/items/search")
        assert resp.status_code == 422  # validation error

    def test_list_items_exclude_subtype(self, client):
        """Excluding 'reaction' should filter out linkedin likes."""
        resp = client.get("/api/items?exclude_subtype=reaction")
        data = resp.json()
        subtypes = [i["subtype"] for i in data["items"]]
        assert all("reaction" not in s for s in subtypes)

    def test_list_items_exclude_multiple_subtypes(self, client):
        """Excluding multiple subtypes should filter all of them."""
        resp = client.get("/api/items?exclude_subtype=reaction,post")
        data = resp.json()
        subtypes = [i["subtype"] for i in data["items"]]
        assert all("reaction" not in s and "post" not in s for s in subtypes)

    def test_list_items_exclude_fills_every_page(self, client, test_config):
        """Excluded subtypes are dropped before LIMIT: full pages, exact total (#260)."""
        with get_connection(test_config) as conn:
            for n in range(30):
                conn.execute(
                    "INSERT INTO items (source_type, source_id, content, created_at, metadata)"
                    " VALUES ('linkedin', ?, 'like', '2025-01-01', ?)",
                    (f"like-{n}", json.dumps({"resource_name": "socialActions/likes"})),
                )
            post = "ugcPosts"
            for n in range(25):
                conn.execute(
                    "INSERT INTO items (source_type, source_id, content, created_at, metadata)"
                    " VALUES ('linkedin', ?, 'post', ?, ?)",
                    (f"post-{n}", f"2024-12-{n + 1:02d}", json.dumps({"resource_name": post})),
                )
            conn.commit()
        q = "/api/items?source=linkedin&exclude_subtype=reaction,invitation,message&limit=10"
        pages = [client.get(f"{q}&offset={o}").json() for o in (0, 10, 20)]
        assert [len(p["items"]) for p in pages] == [10, 10, 6]
        assert all(p["total"] == 26 for p in pages)
        ids = [i["id"] for p in pages for i in p["items"]]
        assert len(set(ids)) == 26
        assert all("reaction" not in i["subtype"] for p in pages for i in p["items"])

    def test_list_items_tag_includes_tagged_children(self, client, test_config):
        """A tag lists whatever carries it, children included, with an exact total."""
        with get_connection(test_config) as conn:
            parent = conn.execute("SELECT id FROM items WHERE source_id = 'li-1'").fetchone()[0]
            cur = conn.execute(
                "INSERT INTO items (source_type, source_id, content, parent_id)"
                " VALUES ('linkedin', 'child-1', 'child', ?)",
                (parent,),
            )
            for item_id in (parent, cur.lastrowid):
                conn.execute("INSERT OR IGNORE INTO tags (name) VALUES ('t1')")
                conn.execute(
                    "INSERT INTO item_tags (item_id, tag_id)"
                    " SELECT ?, id FROM tags WHERE name = 't1'",
                    (item_id,),
                )
            conn.commit()
        data = client.get("/api/items?tag=t1").json()
        assert data["total"] == 2
        assert sorted(i["id"] for i in data["items"]) == sorted([parent, cur.lastrowid])

    def test_items_carry_their_kind(self, client):
        """Each item says what it is (#261); kind filters run before paging."""
        items = {i["source_id"]: i for i in client.get("/api/items").json()["items"]}
        assert (items["li-1"]["kind"], items["li-1"]["kind_label"]) == ("post", "Post")
        assert items["2401.12345"]["kind"] == "paper"
        assert items["yt-1"]["kind"] == "video"
        data = client.get("/api/items?kind=paper,video").json()
        assert data["total"] == 2
        assert {i["kind"] for i in data["items"]} == {"paper", "video"}
        assert client.get("/api/items?exclude_kind=reaction").json()["total"] == 4

    def test_parent_title_and_reaction_count(self, client, test_config):
        with get_connection(test_config) as conn:
            post = conn.execute("SELECT id FROM items WHERE source_id = 'li-1'").fetchone()[0]
            conn.execute(
                "INSERT INTO items (source_type, source_id, content, parent_id, metadata)"
                " VALUES ('linkedin', 'like-a', 'like', ?, ?)",
                (post, json.dumps({"resource_name": "socialActions/likes"})),
            )
            conn.execute(
                "INSERT INTO items (source_type, source_id, content, parent_id, metadata)"
                " VALUES ('linkedin', 'reply-a', 'a reply', ?, ?)",
                (post, json.dumps({"resource_name": "socialActions/comments"})),
            )
            conn.commit()
        detail = client.get(f"/api/items/{post}").json()
        assert (detail["child_count"], detail["reaction_count"]) == (2, 1)
        replies = client.get(f"/api/items?parent_id={post}&exclude_kind=reaction").json()
        assert [i["kind"] for i in replies["items"]] == ["comment"]
        assert replies["items"][0]["parent_title"] == "First Post"
        assert replies["items"][0]["parent_kind"] == "post"

    def test_list_items_exclude_subtype_default_returns_all(self, client):
        """No exclude param should return all items."""
        resp = client.get("/api/items")
        assert resp.json()["total"] == 5

    def test_list_items_since_filter(self, client):
        """Since filter should only return recently fetched items."""
        # All test items were just inserted, so a recent 'since' should find them
        resp = client.get("/api/items?since=2020-01-01T00:00:00")
        data = resp.json()
        assert data["total"] == 5

    def test_list_items_since_far_future(self, client):
        """Since in the future should return no items."""
        resp = client.get("/api/items?since=2099-01-01T00:00:00")
        data = resp.json()
        assert data["total"] == 0
        assert len(data["items"]) == 0

    def test_children_at_one_time_keep_their_order(self, client, test_config):
        """A Gemini reply has its prompt's time; newest first, it comes before the prompt."""
        with get_connection(test_config) as conn:
            (chat,) = conn.execute(
                "INSERT INTO items (source_type, source_id, content) "
                "VALUES ('gemini', 'c_1', 'chat') RETURNING id"
            ).fetchone()
            for source_id, when in (
                ("c_1-prompt", "2026-01-01 10:00:00+00:00"),
                ("c_1-reply", "2026-01-01 10:00:00+00:00"),
            ):
                conn.execute(
                    "INSERT INTO items (source_type, source_id, content, created_at, parent_id)"
                    " VALUES ('gemini', ?, 'x', ?, ?)",
                    (source_id, when, chat),
                )
            conn.commit()
        resp = client.get(f"/api/items?parent_id={chat}&include_children=true")
        assert [i["source_id"] for i in resp.json()["items"]] == ["c_1-reply", "c_1-prompt"]


class TestItemPatch:
    """Test PATCH /api/items/{id} — user edits create history rows tagged 'user-edit'."""

    def _item_id(self, client, source: str = "linkedin", own: bool | None = None) -> int:
        url = f"/api/items?source={source}&limit=1"
        if own is not None:
            url += f"&own={'true' if own else 'false'}"
        items = client.get(url).json()["items"]
        return items[0]["id"]

    def _history(self, test_config, item_id: int):
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            rows = conn.execute(
                "SELECT change_reason, title_old, content_old, parent_id_old "
                "FROM item_history WHERE item_id = ? ORDER BY id",
                (item_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def test_patch_title_creates_user_edit_history(self, client, test_config):
        item_id = self._item_id(client, own=True)
        resp = client.patch(f"/api/items/{item_id}", json={"title": "Edited Title"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "Edited Title"

        history = self._history(test_config, item_id)
        assert len(history) == 1
        assert history[0]["change_reason"] == "user-edit"
        assert history[0]["title_old"] == "First Post"

    def test_patch_content_creates_user_edit_history(self, client, test_config):
        item_id = self._item_id(client, own=True)
        resp = client.patch(f"/api/items/{item_id}", json={"content": "New body"})
        assert resp.status_code == 200

        history = self._history(test_config, item_id)
        assert len(history) == 1
        assert history[0]["change_reason"] == "user-edit"
        assert history[0]["content_old"] == "My first LinkedIn post about Python"

    def test_patch_parent_id_creates_user_edit_history(self, client, test_config):
        # Use bluesky item; reparent under linkedin item
        bluesky_id = self._item_id(client, "bluesky")
        linkedin_id = self._item_id(client, "linkedin", own=True)

        resp = client.patch(f"/api/items/{bluesky_id}", json={"parent_id": linkedin_id})
        assert resp.status_code == 200

        history = self._history(test_config, bluesky_id)
        assert len(history) == 1
        assert history[0]["change_reason"] == "user-edit"
        assert history[0]["parent_id_old"] is None

    def test_patch_no_change_creates_no_history(self, client, test_config):
        item_id = self._item_id(client, own=True)
        current = client.get(f"/api/items/{item_id}").json()

        resp = client.patch(
            f"/api/items/{item_id}",
            json={"title": current["title"], "content": current["content"]},
        )
        assert resp.status_code == 200

        history = self._history(test_config, item_id)
        assert history == []


class TestItemHistory:
    """Test the GET/POST /api/items/{id}/history* endpoints."""

    def _seeded_item(self, client) -> dict:
        items = client.get("/api/items?source=linkedin&own=true&limit=1").json()["items"]
        return items[0]

    def test_history_list_empty_for_unedited_item(self, client):
        item = self._seeded_item(client)
        resp = client.get(f"/api/items/{item['id']}/history")
        assert resp.status_code == 200
        assert resp.json() == {"versions": []}

    def test_history_list_returns_versions_newest_first(self, client):
        item = self._seeded_item(client)
        client.patch(f"/api/items/{item['id']}", json={"title": "Edit 1"})
        client.patch(f"/api/items/{item['id']}", json={"title": "Edit 2"})

        resp = client.get(f"/api/items/{item['id']}/history")
        versions = resp.json()["versions"]
        assert len(versions) == 2
        assert versions[0]["title_old"] == "Edit 1"
        assert versions[1]["title_old"] == item["title"]
        assert all(v["change_reason"] == "user-edit" for v in versions)

    def test_history_list_404_for_missing_item(self, client):
        resp = client.get("/api/items/999999/history")
        assert resp.status_code == 404

    def test_history_detail_returns_full_snapshot(self, client):
        item = self._seeded_item(client)
        client.patch(f"/api/items/{item['id']}", json={"content": "Edited content"})

        version_id = client.get(f"/api/items/{item['id']}/history").json()["versions"][0]["id"]

        resp = client.get(f"/api/items/{item['id']}/history/{version_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_id"] == item["id"]
        assert body["content_old"] == item["content"]
        assert body["title_old"] == item["title"]
        assert body["change_reason"] == "user-edit"
        assert body["metadata_old"] == item["metadata"]

    def test_history_detail_404_for_missing_version(self, client):
        item = self._seeded_item(client)
        resp = client.get(f"/api/items/{item['id']}/history/999999")
        assert resp.status_code == 404

    def test_history_detail_404_for_mismatched_item(self, client):
        # Edit item A, then ask for that version under item B's ID.
        a = self._seeded_item(client)
        b_items = client.get("/api/items?source=bluesky&limit=1").json()["items"]
        b_id = b_items[0]["id"]
        client.patch(f"/api/items/{a['id']}", json={"title": "Edit"})
        version_id = client.get(f"/api/items/{a['id']}/history").json()["versions"][0]["id"]

        resp = client.get(f"/api/items/{b_id}/history/{version_id}")
        assert resp.status_code == 404

    def test_restore_reverts_to_snapshot(self, client):
        item = self._seeded_item(client)
        original_title = item["title"]
        original_content = item["content"]

        client.patch(
            f"/api/items/{item['id']}",
            json={"title": "Bad rename", "content": "Bad content"},
        )
        version_id = client.get(f"/api/items/{item['id']}/history").json()["versions"][0]["id"]

        resp = client.post(f"/api/items/{item['id']}/history/{version_id}/restore")
        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == original_title
        assert body["content"] == original_content

    def test_restore_creates_new_history_row_tagged_restore(self, client):
        item = self._seeded_item(client)
        client.patch(f"/api/items/{item['id']}", json={"title": "Bad rename"})
        version_id = client.get(f"/api/items/{item['id']}/history").json()["versions"][0]["id"]

        client.post(f"/api/items/{item['id']}/history/{version_id}/restore")

        versions = client.get(f"/api/items/{item['id']}/history").json()["versions"]
        assert len(versions) == 2
        # The newest version captures the pre-restore state ("Bad rename").
        assert versions[0]["change_reason"] == "restore"
        assert versions[0]["title_old"] == "Bad rename"

    def test_restore_404_for_unknown_version(self, client):
        item = self._seeded_item(client)
        resp = client.post(f"/api/items/{item['id']}/history/999999/restore")
        assert resp.status_code == 404

    def test_restore_parent_false_keeps_current_parent(self, client):
        """restore_parent=false must leave the current parent_id alone."""
        # Build child with a parent. Edit child to capture a history row with
        # parent_id_old pointing at the parent. Then null out parent_id_old in
        # that row to simulate a pre-Migration-9 snapshot, and reparent the
        # child to a different parent so we can detect whether restore clears it.
        from lestash.core.database import get_connection

        # Two seeded linkedin items will serve as parents.
        parents = client.get("/api/items?source=linkedin&limit=2").json()["items"]
        parent_a, parent_b = parents[0]["id"], parents[1]["id"]

        # Create a child via POST.
        new_child = client.post(
            "/api/items",
            json={
                "source_type": "note",
                "source_id": f"restore-test-{parent_a}",
                "content": "child v1",
                "parent_id": parent_a,
            },
        ).json()
        child_id = new_child["id"]

        # Edit content to create a history row.
        client.patch(f"/api/items/{child_id}", json={"content": "child v2"})

        # Simulate a pre-Migration-9 row: null out parent_id_old.
        from lestash_server.deps import _config

        with get_connection(_config) as conn:
            conn.execute(
                "UPDATE item_history SET parent_id_old = NULL WHERE item_id = ?",
                (child_id,),
            )
            conn.commit()

        version_id = client.get(f"/api/items/{child_id}/history").json()["versions"][0]["id"]

        # Reparent to B, then restore the (parent-null) version with restore_parent=false.
        client.patch(f"/api/items/{child_id}", json={"parent_id": parent_b})
        resp = client.post(
            f"/api/items/{child_id}/history/{version_id}/restore?restore_parent=false"
        )
        assert resp.status_code == 200
        assert resp.json()["parent_id"] == parent_b  # unchanged
        assert resp.json()["content"] == "child v1"  # content restored

    def test_restore_parent_default_writes_snapshot_value(self, client):
        """restore_parent=true (default) writes parent_id_old verbatim."""
        parents = client.get("/api/items?source=linkedin&limit=2").json()["items"]
        parent_a, parent_b = parents[0]["id"], parents[1]["id"]

        new_child = client.post(
            "/api/items",
            json={
                "source_type": "note",
                "source_id": f"restore-default-{parent_a}",
                "content": "child v1",
                "parent_id": parent_a,
            },
        ).json()
        child_id = new_child["id"]

        # Trigger a history row (this captures parent_id_old=parent_a).
        client.patch(f"/api/items/{child_id}", json={"content": "child v2"})
        version_id = client.get(f"/api/items/{child_id}/history").json()["versions"][0]["id"]

        # Reparent to B, then restore the version (default restore_parent=true).
        client.patch(f"/api/items/{child_id}", json={"parent_id": parent_b})
        resp = client.post(f"/api/items/{child_id}/history/{version_id}/restore")
        assert resp.status_code == 200
        assert resp.json()["parent_id"] == parent_a  # restored from snapshot

    def test_patch_unchanged_title_skips_re_embed(self, client, monkeypatch):
        """Sending the same title back must not call re_embed_item."""
        from lestash_server.routes import items as items_route

        called: list[int] = []

        def fake_re_embed(conn, item_id):
            called.append(item_id)
            return True

        monkeypatch.setattr(items_route, "re_embed_item", fake_re_embed)

        item = self._seeded_item(client)
        resp = client.patch(f"/api/items/{item['id']}", json={"title": item["title"]})
        assert resp.status_code == 200
        assert called == []  # no-op title → no re-embed

    def test_patch_changed_title_triggers_re_embed(self, client, monkeypatch):
        from lestash_server.routes import items as items_route

        called: list[int] = []

        def fake_re_embed(conn, item_id):
            called.append(item_id)
            return True

        monkeypatch.setattr(items_route, "re_embed_item", fake_re_embed)

        item = self._seeded_item(client)
        client.patch(f"/api/items/{item['id']}", json={"title": "Real change"})
        assert called == [item["id"]]


class TestSources:
    """Test /api/sources endpoints."""

    def test_list_sources(self, client):
        resp = client.get("/api/sources")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) > 0
        source = data[0]
        assert "name" in source
        assert "description" in source
        assert "enabled" in source

    def test_source_status(self, client):
        resp = client.get("/api/sources/status")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_sync_unknown_source(self, client):
        resp = client.post("/api/sources/nonexistent/sync")
        assert resp.status_code == 404

    def test_sync_known_source(self, client, monkeypatch):
        # Only the request is under test: the background sync would call arXiv, and the
        # plugin reads its tracking config from the default database (Config.load())
        import lestash_server.routes.sources as sources_routes

        started = []

        def fake(name, on_start):
            started.append(name)
            on_start("started", 7)

        monkeypatch.setattr(sources_routes, "_run_sync", fake)
        resp = client.post("/api/sources/arxiv/sync")
        assert resp.status_code == 200
        assert resp.json() == {"status": "started", "source": "arxiv", "run_id": 7}
        assert started == ["arxiv"]


class TestProfiles:
    """Test /api/profiles endpoint."""

    def test_list_profiles_empty(self, client):
        resp = client.get("/api/profiles")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_a_name_set_in_the_app_names_the_member(self, client):
        urn = "urn:li:person:abc"
        resp = client.put(
            f"/api/profiles/{urn}",
            json={"display_name": "Ann Lee", "profile_url": "https://linkedin.com/in/ann"},
        )
        assert resp.status_code == 200
        profiles = {p["urn"]: p for p in client.get("/api/profiles").json()}
        assert profiles[urn] == {
            "urn": urn,
            "profile_url": "https://linkedin.com/in/ann",
            "display_name": "Ann Lee",
            "source": "web",
        }


class TestStats:
    """Test /api/stats endpoint."""

    def test_stats(self, client):
        resp = client.get("/api/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_items"] == 5
        assert data["own_content"] == 2
        assert "linkedin" in data["sources"]
        assert data["sources"]["linkedin"] == 2
        assert data["sources"]["bluesky"] == 1
        assert data["sources"]["youtube"] == 1
        assert data["sources"]["arxiv"] == 1
        assert data["date_range"]["earliest"] is not None
        assert data["date_range"]["latest"] is not None


class TestCreateItem:
    """Test POST /api/items endpoint."""

    def test_create_item(self, client):
        resp = client.post(
            "/api/items",
            json={"source_type": "test", "content": "Hello from API", "title": "Test Item"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["source_type"] == "test"
        assert data["content"] == "Hello from API"
        assert data["is_own_content"] is True

    def test_create_item_missing_content(self, client):
        resp = client.post("/api/items", json={"source_type": "test"})
        assert resp.status_code == 422

    def test_create_item_defaults_created_at(self, client):
        resp = client.post(
            "/api/items",
            json={"source_type": "test", "content": "dated"},
        )
        assert resp.status_code == 201
        assert resp.json()["created_at"] is not None

    def test_create_item_preserves_provided_created_at(self, client):
        resp = client.post(
            "/api/items",
            json={"source_type": "test", "content": "dated", "created_at": "2024-01-02T03:04:05"},
        )
        assert resp.status_code == 201
        assert resp.json()["created_at"].startswith("2024-01-02T03:04:05")

    def test_create_item_upsert(self, client):
        """Creating same item twice should update, not duplicate."""
        body = {"source_type": "test", "source_id": "upsert-1", "content": "v1"}
        client.post("/api/items", json=body)
        body["content"] = "v2"
        resp = client.post("/api/items", json=body)
        assert resp.status_code == 201
        assert resp.json()["content"] == "v2"


class TestImport:
    """Test POST /api/import endpoint."""

    def test_import_json_file(self, client):
        items = [
            {"source_type": "note", "content": "Note 1", "title": "First"},
            {"source_type": "note", "content": "Note 2"},
        ]
        data = json.dumps(items).encode()
        resp = client.post(
            "/api/import",
            files={"file": ("test.json", io.BytesIO(data), "application/json")},
        )
        assert resp.status_code == 200
        result = resp.json()
        assert result["status"] == "completed"
        assert result["items_added"] == 2
        assert result["source_type"] == "json"

    def test_a_bulk_import_saves_nothing(self, client, test_config):
        from lestash.core.database import get_connection

        data = json.dumps([{"source_type": "note", "content": "bulk"}]).encode()
        client.post("/api/import", files={"file": ("b.json", io.BytesIO(data), "application/json")})
        with get_connection(test_config) as conn:
            assert (
                conn.execute("SELECT count(*) FROM activities WHERE verb = 'saved'").fetchone()[0]
                == 0
            )

    def test_a_web_page_imported_is_saved(self, client, test_config):
        from lestash.core.database import get_connection

        page = b"<html><head><title>A page</title></head><body><p>Words to keep.</p></body></html>"
        resp = client.post(
            "/api/import",
            files={"file": ("page.html", io.BytesIO(page), "text/html")},
            data={"source_url": "https://example.com/page"},
        )
        assert resp.status_code == 200, resp.text
        with get_connection(test_config) as conn:
            rows = conn.execute(
                "SELECT i.parent_id FROM activities a JOIN items i ON i.id = a.item_id"
                " WHERE a.verb = 'saved' AND a.source = 'app:share'"
            ).fetchall()
        assert [r[0] for r in rows] == [None]

    def test_import_empty_json(self, client):
        resp = client.post(
            "/api/import",
            files={"file": ("empty.json", io.BytesIO(b"[]"), "application/json")},
        )
        assert resp.status_code == 200
        assert resp.json()["items_added"] == 0

    def test_import_invalid_json(self, client):
        resp = client.post(
            "/api/import",
            files={"file": ("bad.json", io.BytesIO(b"not json"), "application/json")},
        )
        assert resp.status_code == 400

    def test_import_missing_content(self, client):
        data = json.dumps([{"source_type": "test"}]).encode()
        resp = client.post(
            "/api/import",
            files={"file": ("bad.json", io.BytesIO(data), "application/json")},
        )
        assert resp.status_code == 400

    def test_import_pdf_extracts_and_attaches_media(self, client, test_config):
        """PDF import should extract markdown via Docling and save the
        original as a media attachment of type 'source_pdf' (so the enricher
        can find it for re-runs)."""
        from lestash.core.database import get_connection, get_media_dir

        pdf_bytes = b"%PDF-1.4 fake pdf contents for test"
        with patch(
            "lestash.core.text_extract.convert_to_markdown",
            return_value="# Extracted\n\nhello",
        ) as mock_conv:
            resp = client.post(
                "/api/import",
                files={
                    "file": ("report.pdf", io.BytesIO(pdf_bytes), "application/pdf"),
                },
            )

        assert resp.status_code == 200
        result = resp.json()
        assert result["status"] == "completed"
        assert result["source_type"] == "pdf"
        assert result["items_added"] == 1
        mock_conv.assert_called_once()

        with get_connection(test_config) as conn:
            row = conn.execute(
                "SELECT id, title, content, source_type FROM items WHERE source_type = 'pdf'"
            ).fetchone()
            assert row is not None
            assert row["title"] == "report"
            assert "# Extracted" in row["content"]

            media = conn.execute(
                "SELECT media_type, mime_type, local_path, source_origin "
                "FROM item_media WHERE item_id = ?",
                (row["id"],),
            ).fetchone()
            assert media is not None
            assert media["media_type"] == "source_pdf"
            assert media["mime_type"] == "application/pdf"
            assert media["source_origin"] == "upload"

            saved = get_media_dir(test_config) / media["local_path"]
            assert saved.is_file()
            assert saved.read_bytes() == pdf_bytes
        assert _saved(test_config, row["id"]) == 1

    def test_import_pdf_docling_failure_keeps_original(self, client, test_config):
        """If Docling returns nothing, the item is still created with a
        placeholder body and the PDF is still saved as media."""
        from lestash.core.database import get_connection

        pdf_bytes = b"%PDF-1.4 unreadable"
        with patch(
            "lestash.core.text_extract.convert_to_markdown",
            return_value="",
        ):
            resp = client.post(
                "/api/import",
                files={
                    "file": ("scan.pdf", io.BytesIO(pdf_bytes), "application/pdf"),
                },
            )

        assert resp.status_code == 200
        assert resp.json()["items_added"] == 1

        with get_connection(test_config) as conn:
            row = conn.execute("SELECT content FROM items WHERE source_type = 'pdf'").fetchone()
            assert row is not None
            assert row["content"] == "[PDF: scan.pdf]"

    def test_import_pdf_idempotent_by_content_hash(self, client, test_config):
        """Re-importing the same PDF bytes must not create a duplicate item."""
        from lestash.core.database import get_connection

        pdf_bytes = b"%PDF-1.4 same-content"
        with patch(
            "lestash.core.text_extract.convert_to_markdown",
            return_value="# md",
        ):
            r1 = client.post(
                "/api/import",
                files={"file": ("a.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            )
            r2 = client.post(
                "/api/import",
                files={"file": ("b.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            )

        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r2.json()["items_added"] == 0  # held already: not added again (#338)

        with get_connection(test_config) as conn:
            rows = conn.execute(
                "SELECT COUNT(*) AS n FROM items WHERE source_type = 'pdf'"
            ).fetchone()
            assert rows["n"] == 1


class TestAddFileUnderAnItem:
    """+ Add → File: one or more pages or files under an item."""

    def _parent(self, client, sid="p"):
        resp = client.post(
            "/api/items", json={"source_type": "note", "source_id": sid, "content": "x"}
        )
        return resp.json()["id"]

    def _row(self, test_config, item_id):
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            return conn.execute(
                "SELECT source_type, title, content, parent_id, kind, metadata"
                " FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()

    def test_a_markdown_file_is_kept_as_its_text(self, client, test_config):
        resp = client.post(
            "/api/import",
            files={
                "file": (
                    "Reading notes.md",
                    io.BytesIO(b"\xef\xbb\xbf# Notes\n\n- one"),
                    "text/markdown",
                )
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert (body["items_added"], body["items_held"], body["source_type"]) == (1, 0, "file")
        row = self._row(test_config, body["item_id"])
        assert (row["source_type"], row["title"], row["content"]) == (
            "file",
            "Reading notes",
            "# Notes\n\n- one",
        )
        assert row["kind"] == "document"
        assert json.loads(row["metadata"])["format"] == "markdown"
        assert row["parent_id"] is None
        assert _saved(test_config, body["item_id"]) == 1

    def test_a_text_file_goes_under_the_item(self, client, test_config):
        parent = self._parent(client)
        resp = client.post(
            "/api/import",
            files={"file": ("a.txt", io.BytesIO(b"plain words"), "text/plain")},
            data={"parent_id": str(parent)},
        )
        assert resp.status_code == 200, resp.text
        row = self._row(test_config, resp.json()["item_id"])
        assert (row["parent_id"], json.loads(row["metadata"])["format"]) == (parent, "text")

    def test_a_file_held_already_is_not_moved(self, client, test_config):
        first, second = self._parent(client, "p1"), self._parent(client, "p2")
        files = lambda: {"file": ("a.txt", io.BytesIO(b"same bytes"), "text/plain")}  # noqa: E731
        one = client.post("/api/import", files=files(), data={"parent_id": str(first)}).json()
        two = client.post("/api/import", files=files(), data={"parent_id": str(second)}).json()
        assert two["item_id"] == one["item_id"]
        assert (two["items_added"], two["items_held"]) == (0, 1)
        assert self._row(test_config, one["item_id"])["parent_id"] == first
        assert _saved(test_config, one["item_id"]) == 2  # saved again, as a share is

    def test_a_pdf_goes_under_the_item(self, client, test_config):
        parent = self._parent(client)
        with patch("lestash.core.text_extract.convert_to_markdown", return_value="# md"):
            resp = client.post(
                "/api/import",
                files={"file": ("r.pdf", io.BytesIO(b"%PDF-1.4 under"), "application/pdf")},
                data={"parent_id": str(parent)},
            )
        assert resp.status_code == 200, resp.text
        assert self._row(test_config, resp.json()["item_id"])["parent_id"] == parent

    def test_a_web_page_goes_under_the_item(self, client, test_config):
        parent = self._parent(client)
        page = b"<html><head><title>Kept</title></head><body><p>Words to keep.</p></body></html>"
        resp = client.post(
            "/api/import",
            files={"file": ("page.html", io.BytesIO(page), "text/html")},
            data={"parent_id": str(parent), "source_url": "https://example.com/kept"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert (body["items_added"], body["items_held"]) == (1, 0)
        assert self._row(test_config, body["item_id"])["parent_id"] == parent
        # Dated when saved, as the page gives no date, so it sorts among the parts
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            when = conn.execute(
                "SELECT created_at FROM items WHERE id = ?", (body["item_id"],)
            ).fetchone()[0]
        assert when
        again = client.post(
            "/api/import",
            files={"file": ("page.html", io.BytesIO(page), "text/html")},
            data={
                "parent_id": str(self._parent(client, "p2")),
                "source_url": "https://example.com/kept",
            },
        ).json()
        assert again["items_held"] == 1
        assert self._row(test_config, body["item_id"])["parent_id"] == parent

    def test_an_upper_case_page_name_is_taken(self, client, test_config):
        parent = self._parent(client)
        page = b"<html><head><title>Upper</title></head><body><p>Words.</p></body></html>"
        resp = client.post(
            "/api/import",
            files={"file": ("PAGE.HTML", io.BytesIO(page), "text/html")},
            data={"parent_id": str(parent), "source_url": "https://example.com/upper"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert self._row(test_config, body["item_id"])["parent_id"] == parent
        assert _saved(test_config, body["item_id"]) == 1

    def test_a_page_held_already_is_not_counted_as_added(self, client):
        page = b"<html><head><title>Twice</title></head><body><p>Words.</p></body></html>"
        post = lambda: client.post(  # noqa: E731
            "/api/import",
            files={"file": ("page.html", io.BytesIO(page), "text/html")},
            data={"source_url": "https://example.com/twice"},
        ).json()
        assert (post()["items_added"], post()["items_added"]) == (1, 0)

    def test_a_chat_page_counts_its_turns(self, client):
        from lestash.models.item import ItemCreate

        chat = [
            ItemCreate(source_type="gemini", source_id="chat-1", title="A chat", content="c"),
            ItemCreate(
                source_type="gemini",
                source_id="turn-1",
                content="t",
                metadata={"_parent_source_id": "chat-1"},
            ),
        ]

        def post():
            with patch(
                "lestash_server.parsers.html_page.parse_html_page",
                return_value=([i.model_copy() for i in chat], "gemini"),
            ):
                return client.post(
                    "/api/import",
                    files={"file": ("chat.html", io.BytesIO(b"<html></html>"), "text/html")},
                ).json()

        first, again = post(), post()
        assert (first["items_added"], first["items_held"]) == (2, 0)
        # Held already: refreshed, not added, turns included
        assert (again["items_added"], again["items_held"]) == (0, 1)

    def test_a_held_page_refreshed_is_linked_again(self, client):
        page = b"<html><head><title>Again</title></head><body><p>Words.</p></body></html>"
        files = lambda: {"file": ("page.html", io.BytesIO(page), "text/html")}  # noqa: E731
        data = {"source_url": "https://example.com/again"}
        client.post("/api/import", files=files(), data=data)
        with patch("lestash_server.routes.imports.link_items") as linked:
            body = client.post("/api/import", files=files(), data=data).json()
        assert body["items_held"] == 1
        linked.assert_called_once()

    def test_a_bulk_import_counts_items_held_already(self, client):
        data = json.dumps([{"source_type": "note", "source_id": "b1", "content": "x"}]).encode()
        post = lambda: client.post(  # noqa: E731
            "/api/import", files={"file": ("b.json", io.BytesIO(data), "application/json")}
        ).json()
        assert (post()["items_added"], post()["items_added"]) == (1, 1)

    def test_an_unknown_parent_is_refused(self, client):
        resp = client.post(
            "/api/import",
            files={"file": ("a.txt", io.BytesIO(b"x"), "text/plain")},
            data={"parent_id": "999999"},
        )
        assert resp.status_code == 404

    def test_a_bulk_import_cannot_go_under_an_item(self, client):
        resp = client.post(
            "/api/import",
            files={"file": ("b.json", io.BytesIO(b"[]"), "application/json")},
            data={"parent_id": str(self._parent(client))},
        )
        assert resp.status_code == 400


def _png(taken: str | None = None, offset: str | None = None) -> bytes:
    from PIL import Image

    img = Image.new("RGB", (4, 4))
    exif = Image.Exif()
    if taken:
        # The EXIF sub-IFD; Pillow writes it only when set whole
        exif[0x8769] = {36867: taken, **({36881: offset} if offset else {})}
    out = io.BytesIO()
    img.save(out, format="PNG", exif=exif)
    return out.getvalue()


class TestImageTakenAt:
    """An image item is dated when the picture was taken (#362)."""

    def _image(self, client, sid):
        body = {"source_type": "image", "source_id": sid, "content": "[Image]"}
        return client.post("/api/items", json=body).json()

    def _created(self, test_config, item_id):
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            return conn.execute("SELECT created_at FROM items WHERE id = ?", (item_id,)).fetchone()[
                0
            ]

    def test_the_exif_time_dates_the_image(self, client, test_config):
        item = self._image(client, "i1")
        png = _png("2026:11:18 01:50:40", "+01:00")
        resp = client.post(
            f"/api/items/{item['id']}/media", files={"file": ("2689.png", png, "image/png")}
        )
        assert resp.status_code == 201, resp.text
        assert self._created(test_config, item["id"]) == "2026-11-18T00:50:40+00:00"

    def test_an_image_without_exif_keeps_its_date(self, client, test_config):
        item = self._image(client, "i2")
        before = self._created(test_config, item["id"])
        client.post(
            f"/api/items/{item['id']}/media", files={"file": ("a.png", _png(), "image/png")}
        )
        assert self._created(test_config, item["id"]) == before

    def test_only_an_image_item_is_redated(self, client, test_config):
        note = client.post(
            "/api/items", json={"source_type": "note", "source_id": "n", "content": "x"}
        ).json()
        before = self._created(test_config, note["id"])
        png = _png("2020:01:01 00:00:00")
        client.post(f"/api/items/{note['id']}/media", files={"file": ("a.png", png, "image/png")})
        assert self._created(test_config, note["id"]) == before


class TestVoiceRefine:
    """Test POST /api/voice/refine endpoint."""

    def test_refine_success(self, client):
        """Should return refined text from LLM."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "Cleaned up text."}}],
            "model": "test-model",
        }
        mock_resp.raise_for_status = MagicMock()

        with patch("lestash_server.routes.voice.httpx.post", return_value=mock_resp):
            resp = client.post(
                "/api/voice/refine",
                json={"text": "um so I was thinking about uh the project"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["refined_text"] == "Cleaned up text."
        assert data["model_used"] == "test-model"
        assert "prompt_used" in data

    def test_refine_custom_prompt(self, client):
        """Should use custom prompt when provided."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "Summarized."}}],
            "model": "test-model",
        }
        mock_resp.raise_for_status = MagicMock()

        with patch("lestash_server.routes.voice.httpx.post", return_value=mock_resp) as mock_post:
            resp = client.post(
                "/api/voice/refine",
                json={"text": "some text", "prompt": "Summarize this."},
            )

        assert resp.status_code == 200
        assert resp.json()["prompt_used"] == "Summarize this."
        call_body = mock_post.call_args[1]["json"]
        assert call_body["messages"][0]["content"] == "Summarize this."

    def test_refine_llm_unreachable(self, client):
        """Should return 503 when LLM proxy is unreachable."""
        with patch(
            "lestash_server.routes.voice.httpx.post",
            side_effect=__import__("httpx").ConnectError("Connection refused"),
        ):
            resp = client.post("/api/voice/refine", json={"text": "test"})

        assert resp.status_code == 503
        assert "not reachable" in resp.json()["detail"]

    def test_refine_missing_text(self, client):
        """Should return 422 when text is missing."""
        resp = client.post("/api/voice/refine", json={})
        assert resp.status_code == 422


class TestVoiceUpload:
    """Test POST /api/voice/upload endpoint."""

    def test_upload_audio(self, client, tmp_path, monkeypatch):
        """Should save audio file and return path."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        resp = client.post(
            "/api/voice/upload",
            files={"file": ("test.wav", io.BytesIO(b"fake audio data"), "audio/wav")},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["path"].startswith("voice/")
        assert data["size"] == len(b"fake audio data")

    def test_upload_audio_same_name_keeps_both(self, client, tmp_path, monkeypatch):
        """Two uploads with the same name get different files and keep their data (#510)."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        first = client.post(
            "/api/voice/upload",
            files={"file": ("meeting.wav", io.BytesIO(b"first recording"), "audio/wav")},
        )
        second = client.post(
            "/api/voice/upload",
            files={"file": ("meeting.wav", io.BytesIO(b"second recording"), "audio/wav")},
        )

        assert first.status_code == 200
        assert second.status_code == 200
        first_path = first.json()["path"]
        second_path = second.json()["path"]
        assert first_path != second_path
        cache_dir = tmp_path / ".cache" / "lestash" / "voice"
        assert (cache_dir / first_path.removeprefix("voice/")).read_bytes() == b"first recording"
        assert (cache_dir / second_path.removeprefix("voice/")).read_bytes() == b"second recording"


class TestVoiceTranscribe:
    """Test POST /api/voice/transcribe endpoint."""

    def test_transcribe_success(self, client, monkeypatch, tmp_path):
        """Should transcribe audio file and save as item."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        mock_result = MagicMock()
        mock_result.text = "Hello, this is a test transcription."
        mock_result.language = "en"
        mock_result.duration_seconds = 3.5
        mock_result.model = "base.en"

        with patch("lestash_voice.transcribe.transcribe_file", return_value=mock_result):
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("recording.mp3", io.BytesIO(b"fake mp3 data"), "audio/mpeg")},
                data={"model": "base.en"},
            )

        assert resp.status_code == 201
        data = resp.json()
        assert data["text"] == "Hello, this is a test transcription."
        assert data["language"] == "en"
        assert data["duration_seconds"] == 3.5
        assert data["model"] == "base.en"
        assert data["item_id"] > 0
        assert data["title"] == "recording"

    def test_speech_models(self, client):
        """The models are listed by name, with the one used when none is named (#506)."""
        body = client.get("/api/voice/models").json()
        assert body == {
            "default": "base.en",
            "models": ["base.en", "base", "small", "large-v3-turbo"],
            "used": [],
        }

    @pytest.mark.parametrize("name", ["base.en", "base", "small", "large-v3-turbo", None])
    def test_transcribe_with_each_model(self, client, monkeypatch, tmp_path, name):
        """The named model does the transcribing; with none named, the default does."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)
        with patch(
            "lestash_voice.transcribe.transcribe_file", return_value=self._speech()
        ) as transcribe:
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"model": name} if name else {},
            )
        assert resp.status_code == 201
        assert transcribe.call_args.kwargs["model_name"] == (name or "base.en")

    @pytest.mark.parametrize("name", ["someone/their-model", "../base", "large-v9"])
    def test_transcribe_with_an_unknown_model(self, client, name):
        """An unknown name is refused before any transcribing, so nothing is downloaded."""
        with patch("lestash_voice.transcribe.transcribe_file") as transcribe:
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"model": name},
            )
        assert resp.status_code == 400
        assert "Unknown model" in resp.json()["detail"]
        assert "large-v3-turbo" in resp.json()["detail"]
        transcribe.assert_not_called()

    def test_transcribe_custom_title(self, client, monkeypatch, tmp_path):
        """Should use custom title when provided."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        mock_result = MagicMock()
        mock_result.text = "Meeting notes."
        mock_result.language = "en"
        mock_result.duration_seconds = 60.0
        mock_result.model = "base.en"

        with patch("lestash_voice.transcribe.transcribe_file", return_value=mock_result):
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("meeting.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"title": "Team standup 2026-03-26"},
            )

        assert resp.status_code == 201
        assert resp.json()["title"] == "Team standup 2026-03-26"

    def test_transcribe_accepts_aac(self, client, monkeypatch, tmp_path):
        """A phone recorder's .aac is accepted (#452)."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        mock_result = MagicMock()
        mock_result.text = "A note from the phone."
        mock_result.language = "en"
        mock_result.duration_seconds = 4.0
        mock_result.model = "base.en"

        with patch("lestash_voice.transcribe.transcribe_file", return_value=mock_result) as tr:
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("Recording 1.aac", io.BytesIO(b"fake aac"), "audio/aac")},
            )

        assert resp.status_code == 201
        assert resp.json()["text"] == "A note from the phone."
        assert str(tr.call_args[0][0]).endswith(".aac")

    def test_transcribe_unsupported_format(self, client):
        """Should reject unsupported file formats."""
        resp = client.post(
            "/api/voice/transcribe",
            files={"file": ("video.avi", io.BytesIO(b"fake video"), "video/avi")},
        )
        assert resp.status_code == 400
        assert "Unsupported format" in resp.json()["detail"]

    def test_transcribe_no_speech(self, client, monkeypatch, tmp_path):
        """Should return 422 when no speech is detected."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)

        mock_result = MagicMock()
        mock_result.text = ""
        mock_result.language = "en"
        mock_result.duration_seconds = 2.0
        mock_result.model = "base.en"

        with patch("lestash_voice.transcribe.transcribe_file", return_value=mock_result):
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("silence.wav", io.BytesIO(b"silence"), "audio/wav")},
            )

        assert resp.status_code == 422
        assert "No speech" in resp.json()["detail"]

    def test_transcribe_file_too_large(self, client):
        """Should reject files over 50MB."""
        big_data = b"x" * (51 * 1024 * 1024)
        resp = client.post(
            "/api/voice/transcribe",
            files={"file": ("huge.mp3", io.BytesIO(big_data), "audio/mpeg")},
        )
        assert resp.status_code == 413

    def test_two_recordings_with_one_name_keep_their_own_files(self, client, monkeypatch):
        """The second waits while the first finishes and deletes its file (#506)."""
        monkeypatch.setattr("lestash_server.routes.voice.time.time", lambda: 1_800_000_000)
        heard = []

        def send(content):
            return client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(content), "audio/mp4")},
            )

        def transcribe(path, **_kwargs):
            if not heard:  # the first one: the second is sent, and ends, meanwhile
                heard.append(None)
                assert send(b"second").status_code == 201
            heard.append(Path(path).read_bytes())
            return self._speech()

        with patch("lestash_voice.transcribe.transcribe_file", side_effect=transcribe):
            assert send(b"first").status_code == 201
        assert heard == [None, b"second", b"first"]

    @staticmethod
    def _speech(text="A note about the paper."):
        result = MagicMock()
        result.text, result.language, result.duration_seconds, result.model = (
            text,
            "en",
            4.0,
            "base.en",
        )
        return result

    @staticmethod
    def _li1(test_config):
        with get_connection(test_config) as conn:
            return conn.execute("SELECT id FROM items WHERE source_id = 'li-1'").fetchone()[0]

    def test_transcribe_under_an_item(self, client, test_config, monkeypatch, tmp_path):
        """A shared recording attached to an item is saved under it (#114)."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)
        parent = self._li1(test_config)
        with patch("lestash_voice.transcribe.transcribe_file", return_value=self._speech()):
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"parent_id": str(parent)},
            )
        assert resp.status_code == 201
        assert resp.json()["parent_id"] == parent
        child = client.get(f"/api/items/{resp.json()['item_id']}").json()
        assert child["parent_id"] == parent

    def test_transcribe_under_a_missing_item(self, client, monkeypatch, tmp_path):
        """An unknown item is refused before any transcribing."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)
        with patch("lestash_voice.transcribe.transcribe_file") as transcribe:
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"parent_id": "999999"},
            )
        assert resp.status_code == 404
        transcribe.assert_not_called()

    def test_transcribe_when_the_item_goes_meanwhile(
        self, client, test_config, monkeypatch, tmp_path
    ):
        """An item deleted while the audio is transcribed: the note is kept on its own."""
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)
        parent = self._li1(test_config)

        def transcribe_and_delete(*_args, **_kwargs):
            with get_connection(test_config) as conn:
                conn.execute("DELETE FROM items WHERE id = ?", (parent,))
                conn.commit()
            return self._speech()

        with patch("lestash_voice.transcribe.transcribe_file", side_effect=transcribe_and_delete):
            resp = client.post(
                "/api/voice/transcribe",
                files={"file": ("memo.m4a", io.BytesIO(b"fake m4a"), "audio/mp4")},
                data={"parent_id": str(parent)},
            )
        assert resp.status_code == 201
        assert resp.json()["parent_id"] is None
        assert client.get(f"/api/items/{resp.json()['item_id']}").json()["parent_id"] is None

    def _keep(self, client, monkeypatch, tmp_path, name="memo.m4a", data=None, **speech):
        monkeypatch.setattr("lestash_server.routes.voice.Path.home", lambda: tmp_path)
        with patch("lestash_voice.transcribe.transcribe_file", **speech):
            return client.post(
                "/api/voice/transcribe",
                files={"file": (name, io.BytesIO(b"fake audio"), "audio/m4a")},
                data={"keep_recording": "true"} | (data or {}),
            )

    @staticmethod
    def _voice_rows(test_config):
        with get_connection(test_config) as conn:
            items = conn.execute("SELECT COUNT(*) FROM items WHERE source_type = 'voice'")
            media = conn.execute("SELECT COUNT(*) FROM item_media WHERE media_type = 'audio'")
            return items.fetchone()[0], media.fetchone()[0]

    def test_kept_recording_plays_and_its_transcript_is_under_it(
        self, client, monkeypatch, tmp_path
    ):
        """The recording is the item, with its audio; the note under it names the model (#506)."""
        resp = self._keep(client, monkeypatch, tmp_path, return_value=self._speech())
        assert resp.status_code == 201
        body = resp.json()
        recording = client.get(f"/api/items/{body['item_id']}").json()
        assert recording["title"] == "memo"
        assert recording["content"] == "(audio recording)"
        assert recording["parent_id"] is None
        assert "model" not in recording["metadata"]
        [audio] = recording["media"]
        assert (audio["media_type"], audio["available"]) == ("audio", True)
        served = client.get(audio["serve_url"])
        assert served.content == b"fake audio"
        assert served.headers["content-type"] == "audio/mp4"  # not the phone's audio/m4a

        [note] = client.get(f"/api/items?parent_id={body['item_id']}").json()["items"]
        assert note["id"] == body["transcript_id"]
        assert note["title"] == "memo (base.en)"
        assert note["content"] == "A note about the paper."
        assert note["metadata"]["model"] == "base.en"
        assert note["metadata"]["language"] == "en"

    def test_kept_recording_under_an_item(self, client, test_config, monkeypatch, tmp_path):
        """Attached to an item: the recording goes under it, the transcript under that."""
        parent = self._li1(test_config)
        resp = self._keep(
            client,
            monkeypatch,
            tmp_path,
            data={"parent_id": str(parent)},
            return_value=self._speech(),
        )
        body = resp.json()
        assert body["parent_id"] == parent
        assert client.get(f"/api/items/{body['item_id']}").json()["parent_id"] == parent
        note = client.get(f"/api/items/{body['transcript_id']}").json()
        assert note["parent_id"] == body["item_id"]

    def test_recording_not_kept_is_one_note(self, client, test_config, monkeypatch, tmp_path):
        resp = self._keep(
            client,
            monkeypatch,
            tmp_path,
            data={"keep_recording": "false"},
            return_value=self._speech(),
        )
        assert resp.json()["transcript_id"] is None
        note = client.get(f"/api/items/{resp.json()['item_id']}").json()
        assert (note["content"], note["media"]) == ("A note about the paper.", [])
        assert note["metadata"]["model"] == "base.en"
        assert self._voice_rows(test_config) == (1, 0)

    @pytest.mark.parametrize("why", ["fails", "no speech", "write fails"])
    def test_kept_recording_saves_all_or_nothing(
        self, client, test_config, monkeypatch, tmp_path, why
    ):
        """A failure leaves no recording without its transcript."""
        speech = {"return_value": self._speech("" if why == "no speech" else "Words.")}
        if why == "fails":
            speech = {"side_effect": RuntimeError("bad audio")}
        if why == "write fails":
            monkeypatch.setattr(
                "lestash.core.database.add_item_media",
                MagicMock(side_effect=RuntimeError("disk")),
            )
            with pytest.raises(RuntimeError):
                self._keep(client, monkeypatch, tmp_path, **speech)
        else:
            resp = self._keep(client, monkeypatch, tmp_path, **speech)
            assert resp.status_code == (422 if why == "no speech" else 500)
        assert self._voice_rows(test_config) == (0, 0)

    def _again(self, client, recording: int, model: str = "small", **speech):
        speech = speech or {"return_value": self._speech("Un village.")}
        with patch("lestash_voice.transcribe.transcribe_file", **speech) as transcribe:
            resp = client.post(
                f"/api/voice/recordings/{recording}/transcripts", json={"model": model}
            )
        return resp, transcribe

    def _kept(self, client, monkeypatch, tmp_path) -> int:
        resp = self._keep(client, monkeypatch, tmp_path, return_value=self._speech())
        return resp.json()["item_id"]

    def test_a_kept_recording_gets_a_transcript_from_another_model(
        self, client, monkeypatch, tmp_path
    ):
        """One more note under it, named with its model; the first stays (#506)."""
        recording = self._kept(client, monkeypatch, tmp_path)
        client.patch(f"/api/items/{recording}", json={"title": "Plaque"})
        heard = {}

        def hear(path, model_name):
            heard.update(audio=Path(path).read_bytes(), model=model_name)
            return self._speech("Un village.")

        resp, _ = self._again(client, recording, side_effect=hear)
        assert resp.status_code == 201
        assert heard == {"audio": b"fake audio", "model": "small"}
        notes = client.get(f"/api/items?parent_id={recording}").json()["items"]
        by_model = {n["metadata"]["model"]: n for n in notes}
        assert set(by_model) == {"base.en", "small"}
        assert by_model["small"]["id"] == resp.json()["transcript_id"]
        assert by_model["small"]["title"] == "Plaque (small)"
        assert by_model["small"]["content"] == "Un village."
        assert by_model["base.en"]["content"] == "A note about the paper."
        used = client.get(f"/api/voice/models?recording_id={recording}").json()["used"]
        assert used == ["base.en", "small"]
        # The recording is still there to use again
        [audio] = client.get(f"/api/items/{recording}").json()["media"]
        assert client.get(audio["serve_url"]).content == b"fake audio"

    def test_one_transcript_for_each_model(self, client, monkeypatch, tmp_path):
        """A model used already is refused before any work, until its note is moved away."""
        recording = self._kept(client, monkeypatch, tmp_path)
        resp, transcribe = self._again(client, recording, "base.en")
        assert resp.status_code == 409
        transcribe.assert_not_called()
        [note] = client.get(f"/api/items?parent_id={recording}").json()["items"]
        client.patch(f"/api/items/{note['id']}", json={"parent_id": None})
        assert self._again(client, recording, "base.en")[0].status_code == 201
        moved = client.get(f"/api/items/{note['id']}").json()
        assert (moved["parent_id"], moved["content"]) == (None, note["content"])

    @pytest.mark.parametrize(
        ("why", "status"),
        [("fails", 500), ("no speech", 422), ("recording deleted", 404), ("made meanwhile", 409)],
    )
    def test_a_transcript_that_fails_saves_nothing(
        self, client, test_config, monkeypatch, tmp_path, why, status
    ):
        recording = self._kept(client, monkeypatch, tmp_path)
        saved = {}

        def hear(*_args, **_kwargs):
            if why == "fails":
                raise RuntimeError("bad audio")
            if why == "recording deleted":
                with get_connection(test_config) as conn:
                    conn.execute("DELETE FROM items WHERE id = ?", (recording,))
                    conn.commit()
            if why == "made meanwhile":
                assert self._again(client, recording)[0].status_code == 201
            saved["rows"] = self._voice_rows(test_config)
            return self._speech("" if why == "no speech" else "Words.")

        before = self._voice_rows(test_config)
        resp, _ = self._again(client, recording, side_effect=hear)
        assert resp.status_code == status
        assert self._voice_rows(test_config) == saved.get("rows", before)

    def test_only_a_kept_recording_is_transcribed_again(
        self, client, test_config, monkeypatch, tmp_path
    ):
        recording = self._kept(client, monkeypatch, tmp_path)
        for item, model, status in [
            (self._li1(test_config), "small", 400),  # no recording
            (999999, "small", 404),
            (recording, "someone/else", 400),
        ]:
            resp, transcribe = self._again(client, item, model)
            assert resp.status_code == status
            transcribe.assert_not_called()

    def test_every_supported_recording_has_a_type(self):
        from lestash_server.routes.voice import AUDIO_MIME
        from lestash_voice.source import SUPPORTED_EXTENSIONS

        assert set(AUDIO_MIME) == set(SUPPORTED_EXTENSIONS)


class TestTags:
    """Test tag endpoints."""

    def _create_item(self, client):
        resp = client.post(
            "/api/items",
            json={
                "source_type": "test",
                "source_id": "tag-test-1",
                "content": "Tag test item",
            },
        )
        return resp.json()["id"]

    def test_add_tag(self, client):
        """Should add a tag to an item."""
        item_id = self._create_item(client)
        resp = client.post(f"/api/items/{item_id}/tags", json={"name": "important"})
        assert resp.status_code == 201
        assert "important" in resp.json()["tags"]

    def test_add_duplicate_tag(self, client):
        """Adding the same tag twice should be idempotent."""
        item_id = self._create_item(client)
        client.post(f"/api/items/{item_id}/tags", json={"name": "dup"})
        resp = client.post(f"/api/items/{item_id}/tags", json={"name": "dup"})
        assert resp.status_code == 201
        assert resp.json()["tags"].count("dup") == 1

    def test_remove_tag(self, client):
        """Should remove a tag from an item."""
        item_id = self._create_item(client)
        client.post(f"/api/items/{item_id}/tags", json={"name": "remove-me"})
        resp = client.delete(f"/api/items/{item_id}/tags/remove-me")
        assert resp.status_code == 200
        assert "remove-me" not in resp.json()["tags"]

    def test_list_tags(self, client):
        """Should list all tags with counts."""
        item_id = self._create_item(client)
        client.post(f"/api/items/{item_id}/tags", json={"name": "alpha"})
        client.post(f"/api/items/{item_id}/tags", json={"name": "beta"})
        resp = client.get("/api/items/tags")
        assert resp.status_code == 200
        tags = {t["name"]: t["count"] for t in resp.json()["tags"]}
        assert "alpha" in tags
        assert "beta" in tags

    def test_filter_by_tag(self, client):
        """Should filter items by tag."""
        id1 = self._create_item(client)
        self._create_item(client)  # untagged
        client.post(f"/api/items/{id1}/tags", json={"name": "filtered"})
        resp = client.get("/api/items?tag=filtered")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) >= 1
        assert all("filtered" in i["tags"] for i in items)

    def test_tag_on_nonexistent_item(self, client):
        """Should return 404 for missing item."""
        resp = client.post("/api/items/99999/tags", json={"name": "nope"})
        assert resp.status_code == 404


def _saved(config, item_id: int) -> int:
    from lestash.core.database import get_connection

    with get_connection(config) as conn:
        return conn.execute(
            "SELECT count(*) FROM activities WHERE verb = 'saved' AND item_id = ?"
            " AND source = 'app:share'",
            (item_id,),
        ).fetchone()[0]


class TestSharedCapture:
    """A share saved through POST /api/items is a 'saved' activity (#357)."""

    def test_a_share_is_saved_now(self, client, test_config):
        resp = client.post(
            "/api/items",
            json={
                "source_type": "share",
                "source_id": "share-1",
                "url": "https://example.com/a",
                "content": "a page",
            },
        )
        assert resp.status_code == 201, resp.text
        assert _saved(test_config, resp.json()["id"]) == 1

    def test_an_image_captured_is_saved_now(self, client, test_config):
        resp = client.post(
            "/api/items",
            json={"source_type": "image", "source_id": "image-1", "content": "[Image]"},
        )
        assert resp.status_code == 201, resp.text
        assert _saved(test_config, resp.json()["id"]) == 1

    def test_other_items_record_nothing(self, client, test_config):
        resp = client.post(
            "/api/items",
            json={"source_type": "note", "source_id": "note-1", "content": "a note"},
        )
        assert resp.status_code == 201, resp.text
        assert _saved(test_config, resp.json()["id"]) == 0


class TestImportVideo:
    """Test POST /api/youtube/import-video."""

    VID = "dQw4w9WgXcQ"

    def _insert_video(self, config, subtype="history"):
        from lestash.core.database import get_connection

        with get_connection(config) as conn:
            cur = conn.execute(
                """INSERT INTO items (source_type, source_id, url, title, content)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    "youtube",
                    f"{subtype}:{self.VID}",
                    f"https://www.youtube.com/watch?v={self.VID}",
                    "Existing Video",
                    "",
                ),
            )
            conn.commit()
            return cur.lastrowid

    def test_rejects_non_youtube_url(self, client):
        resp = client.post("/api/youtube/import-video", json={"url": "https://example.com"})
        assert resp.status_code == 400

    def test_dedup_returns_existing_video(self, client, test_config):
        existing_id = self._insert_video(test_config)

        resp = client.post(
            "/api/youtube/import-video",
            json={"url": f"https://youtu.be/{self.VID}"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["created"] is False
        assert data["item_id"] == existing_id
        assert data["title"] == "Existing Video"
        # Shared again: saved now, so it shows on today's Timeline (#357)
        assert _saved(test_config, existing_id) == 1

    def test_mints_new_video(self, client, test_config, monkeypatch):
        import lestash_youtube.client as yt_client

        monkeypatch.setattr(yt_client, "create_youtube_client", lambda: object())
        monkeypatch.setattr(
            yt_client,
            "get_video_details",
            lambda youtube, vid: {
                "id": vid,
                "title": "Fresh Title",
                "description": "desc",
                "channel_id": "UC_chan",
                "channel_title": "Fresh Channel",
                "published_at": "2025-03-01T00:00:00Z",
                "thumbnails": {},
                "tags": [],
                "category_id": "22",
                "duration": "PT3M",
                "definition": "hd",
                "view_count": "10",
                "like_count": "2",
                "comment_count": "1",
            },
        )

        resp = client.post(
            "/api/youtube/import-video",
            json={"url": f"https://youtu.be/{self.VID}", "note": "great explainer"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["created"] is True
        assert data["title"] == "Fresh Title"

        # Persisted as a canonical youtube item with the note preserved.
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            row = conn.execute(
                "SELECT source_id, metadata FROM items WHERE id = ?", (data["item_id"],)
            ).fetchone()
        assert row[0] == f"history:{self.VID}"  # one item per video (#368)
        assert json.loads(row[1])["notes"] == "great explainer"
        assert _saved(test_config, data["item_id"]) == 1

        # It shows on today's Timeline, though its own date is 2025
        from datetime import UTC, datetime, timedelta

        now = datetime.now(UTC)
        timeline = client.get(
            "/api/timeline",
            params={
                "start": (now - timedelta(hours=1)).isoformat(),
                "end": (now + timedelta(hours=1)).isoformat(),
            },
        ).json()
        assert [(e["verb"], e["item"]["id"]) for e in timeline["entries"]] == [
            ("saved", data["item_id"])
        ]

    def test_a_new_video_goes_under_the_item_it_was_added_to(
        self, client, test_config, monkeypatch
    ):
        import lestash_youtube.client as yt_client
        from lestash.core.database import get_connection

        monkeypatch.setattr(yt_client, "create_youtube_client", lambda: object())
        monkeypatch.setattr(
            yt_client,
            "get_video_details",
            lambda youtube, vid: {
                "id": vid,
                "title": "Child video",
                "channel_title": "C",
                "published_at": "2025-03-01T00:00:00Z",
            },
        )
        with get_connection(test_config) as conn:
            parent = conn.execute(
                "INSERT INTO items (source_type, source_id, content) VALUES ('note', 'p', 'x')"
            ).lastrowid
            conn.commit()
        resp = client.post(
            "/api/youtube/import-video",
            json={"url": f"https://youtu.be/{self.VID}", "parent_id": parent},
        )
        assert resp.status_code == 200, resp.text
        with get_connection(test_config) as conn:
            row = conn.execute(
                "SELECT parent_id FROM items WHERE id = ?", (resp.json()["item_id"],)
            ).fetchone()
        assert row[0] == parent
        assert _saved(test_config, resp.json()["item_id"]) == 1

    def test_a_video_already_held_is_not_moved(self, client, test_config):
        existing_id = self._insert_video(test_config)
        resp = client.post(
            "/api/youtube/import-video",
            json={"url": f"https://youtu.be/{self.VID}", "parent_id": 1},
        )
        assert resp.json()["created"] is False
        from lestash.core.database import get_connection

        with get_connection(test_config) as conn:
            assert (
                conn.execute("SELECT parent_id FROM items WHERE id = ?", (existing_id,)).fetchone()[
                    0
                ]
                is None
            )

    def test_missing_video_returns_404(self, client, monkeypatch):
        import lestash_youtube.client as yt_client

        monkeypatch.setattr(yt_client, "create_youtube_client", lambda: object())
        monkeypatch.setattr(yt_client, "get_video_details", lambda youtube, vid: None)

        resp = client.post(
            "/api/youtube/import-video",
            json={"url": f"https://youtu.be/{self.VID}"},
        )
        assert resp.status_code == 404


class TestCORS:
    """Test CORS headers."""

    def test_cors_tauri_origin(self, client):
        resp = client.get("/api/health", headers={"Origin": "tauri://localhost"})
        assert resp.headers.get("access-control-allow-origin") == "tauri://localhost"

    def test_cors_tailscale_origin(self, client):
        resp = client.get(
            "/api/health",
            headers={"Origin": "https://pop-mini.monkey-ladon.ts.net:8444"},
        )
        assert "ts.net" in resp.headers.get("access-control-allow-origin", "")


def test_a_drive_file_goes_under_the_item_it_was_added_to(client, test_config, monkeypatch):
    """+ Add → New link with a Drive link: the document under the item, saved now."""
    import lestash.core.google_drive as gd
    from lestash.core.database import get_connection
    from lestash.models.item import ItemCreate

    monkeypatch.setattr(gd, "classify_drive_url", lambda url: ("file", "F1"))
    monkeypatch.setattr(
        gd,
        "sync_single_file",
        lambda file_id: gd.DriveFile(
            ItemCreate(
                source_type="google-drive", source_id="drive:F1", title="A doc", content="text"
            ),
            None,
            "doc",
            [],
        ),
    )
    with get_connection(test_config) as conn:
        parent = conn.execute(
            "INSERT INTO items (source_type, source_id, content) VALUES ('note', 'p2', 'x')"
        ).lastrowid
        conn.commit()
    resp = client.post(
        "/api/import/drive/sync",
        json={"urls": ["https://docs.google.com/document/d/F1/edit"], "parent_id": parent},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["items_added"] == 1
    with get_connection(test_config) as conn:
        (item_id, parent_id) = conn.execute(
            "SELECT id, parent_id FROM items WHERE source_id = 'drive:F1'"
        ).fetchone()
    assert parent_id == parent
    assert _saved(test_config, item_id) == 1


def _drive_file(monkeypatch, file_id: str) -> None:
    import lestash.core.google_drive as gd
    from lestash.models.item import ItemCreate

    monkeypatch.setattr(gd, "classify_drive_url", lambda url: ("file", file_id))
    monkeypatch.setattr(
        gd,
        "sync_single_file",
        lambda fid: gd.DriveFile(
            ItemCreate(
                source_type="google-drive", source_id=f"drive:{fid}", title="Doc", content="t"
            ),
            None,
            "doc",
            [],
        ),
    )


def test_a_drive_file_imported_alone_is_saved_each_time(client, test_config, monkeypatch):
    """Settings or capture, with no item to go under: on today's Timeline all the same (#387)."""
    from lestash.core.database import get_connection

    _drive_file(monkeypatch, "F3")
    url = {"urls": ["https://docs.google.com/document/d/F3/edit"]}
    assert client.post("/api/import/drive/sync", json=url).status_code == 200
    with get_connection(test_config) as conn:
        (item_id,) = conn.execute("SELECT id FROM items WHERE source_id = 'drive:F3'").fetchone()
    assert _saved(test_config, item_id) == 1
    # Importing it again is saving it again, as a YouTube re-share is
    assert client.post("/api/import/drive/sync", json=url).status_code == 200
    assert _saved(test_config, item_id) == 2


def test_a_drive_folder_saves_only_its_new_files(client, test_config, monkeypatch):
    import lestash.core.google_drive as gd
    from lestash.core.database import get_connection
    from lestash.models.item import ItemCreate

    def folder(folder_id, recursive=True):
        for fid in ("D1", "D2"):
            yield gd.DriveFile(
                ItemCreate(
                    source_type="google-drive", source_id=f"drive:{fid}", title=fid, content="t"
                ),
                None,
                fid,
                [],
            )

    monkeypatch.setattr(gd, "classify_drive_url", lambda url: ("folder", "FOLDER"))
    monkeypatch.setattr(gd, "sync_drive_folder", folder)
    with get_connection(test_config) as conn:
        held = conn.execute(
            "INSERT INTO items (source_type, source_id, content)"
            " VALUES ('google-drive', 'drive:D1', 't')"
        ).lastrowid
        conn.commit()
    resp = client.post(
        "/api/import/drive/sync", json={"urls": ["https://drive.google.com/drive/folders/X"]}
    )
    assert resp.status_code == 200, resp.text
    with get_connection(test_config) as conn:
        (new,) = conn.execute("SELECT id FROM items WHERE source_id = 'drive:D2'").fetchone()
    assert _saved(test_config, new) == 1
    assert _saved(test_config, held) == 0


def test_a_drive_word_file_gets_its_pictures(client, test_config, monkeypatch):
    """A Google Doc's pictures are saved and fill its markers (#394)."""
    import io

    import lestash.core.google_drive as gd
    from lestash.core.database import get_connection
    from lestash.core.text_extract import DocPicture
    from lestash.models.item import ItemCreate
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(buffer, "JPEG")
    monkeypatch.setattr(gd, "classify_drive_url", lambda url: ("file", "F4"))
    monkeypatch.setattr(
        gd,
        "sync_single_file",
        lambda file_id: gd.DriveFile(
            ItemCreate(
                source_type="google-drive",
                source_id="drive:F4",
                title="Doc",
                content="see <!-- image -->",
            ),
            None,
            "doc",
            [DocPicture(buffer.getvalue(), "image/jpeg")],
        ),
    )
    url = {"urls": ["https://docs.google.com/document/d/F4/edit"]}
    assert client.post("/api/import/drive/sync", json=url).status_code == 200
    with get_connection(test_config) as conn:
        (item_id, content) = conn.execute(
            "SELECT id, content FROM items WHERE source_id = 'drive:F4'"
        ).fetchone()
        (media_id,) = conn.execute(
            "SELECT id FROM item_media WHERE item_id = ? AND media_type = 'image'", (item_id,)
        ).fetchone()
    assert content == f"see ![Picture 1](/api/media/{media_id})"


def test_a_drive_file_already_held_is_not_moved(client, test_config, monkeypatch):
    import lestash.core.google_drive as gd
    from lestash.core.database import get_connection
    from lestash.models.item import ItemCreate

    monkeypatch.setattr(gd, "classify_drive_url", lambda url: ("file", "F2"))
    monkeypatch.setattr(
        gd,
        "sync_single_file",
        lambda file_id: gd.DriveFile(
            ItemCreate(source_type="google-drive", source_id="drive:F2", title="Held", content="t"),
            None,
            "doc",
            [],
        ),
    )
    with get_connection(test_config) as conn:
        held = conn.execute(
            "INSERT INTO items (source_type, source_id, content)"
            " VALUES ('google-drive', 'drive:F2', 't')"
        ).lastrowid
        parent = conn.execute(
            "INSERT INTO items (source_type, source_id, content) VALUES ('note', 'p3', 'x')"
        ).lastrowid
        conn.commit()
    resp = client.post(
        "/api/import/drive/sync",
        json={"urls": ["https://docs.google.com/document/d/F2/edit"], "parent_id": parent},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["items_held"] == 1
    with get_connection(test_config) as conn:
        assert (
            conn.execute("SELECT parent_id FROM items WHERE id = ?", (held,)).fetchone()[0] is None
        )
