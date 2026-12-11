"""POST /api/items: a share of a YouTube post's link is fetched after the answer (#489)."""

import lestash_server.routes.items as items_route
from lestash_youtube import posts
from lestash_youtube.posts import Outcome

POST = "https://youtube.com/post/UgkxTestPost0000000000000000000000001?si=abc"


def _share(client, url):
    return client.post(
        "/api/items",
        json={
            "source_type": "share",
            "source_id": f"share-{url}",
            "url": url,
            "title": "Interesting repos",
            "content": url,
            "metadata": {"shared_text": url},
        },
    )


def test_a_shared_post_link_is_saved_then_fetched(client, monkeypatch):
    fetched: list[int] = []

    def enrich(item_id, *, config):
        fetched.append(item_id)
        return Outcome(item_id, images=3, image_text="read")

    monkeypatch.setattr(posts, "enrich_share", enrich)
    response = _share(client, POST)
    assert response.status_code == 201
    # Saved as a share first, so a failed fetch loses nothing (B-5); the test client
    # runs the background step before returning
    assert response.json()["source_type"] == "share"
    assert fetched == [response.json()["id"]]


def test_other_shared_links_are_not_fetched(client, monkeypatch):
    def enrich(item_id, *, config):
        raise AssertionError("not a post")

    monkeypatch.setattr(posts, "enrich_share", enrich)
    assert _share(client, "https://www.youtube.com/watch?v=dQw4w9WgXcQ").status_code == 201


def test_a_failed_fetch_leaves_the_share(client, monkeypatch):
    def enrich(item_id, *, config):
        raise RuntimeError("YouTube changed its page")

    monkeypatch.setattr(posts, "enrich_share", enrich)
    response = _share(client, POST)
    assert response.status_code == 201
    item = client.get(f"/api/items/{response.json()['id']}").json()
    assert item["source_type"] == "share" and item["url"] == POST
    assert items_route._youtube_post_of(POST) == "UgkxTestPost0000000000000000000000001"
