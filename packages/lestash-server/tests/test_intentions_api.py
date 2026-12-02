"""The intentions routes: create, revise, move state, link, landmark, history."""

from lestash.core.database import get_connection


def _ids(test_config) -> tuple[int, int, int]:
    with get_connection(test_config) as conn:
        a, b = (r[0] for r in conn.execute("SELECT id FROM items ORDER BY id LIMIT 2"))
        c = conn.execute("INSERT INTO collections (name) VALUES ('Ontology') RETURNING id")
        collection = c.fetchone()[0]
        conn.commit()
    return a, b, collection


def test_an_intention_from_creation_to_history(client, test_config) -> None:
    item, _, collection = _ids(test_config)
    r = client.post("/api/intentions", json={"statement": "read the ontology papers"})
    assert r.status_code == 201
    o = r.json()
    assert (o["state"], o["version"], o["stance"], o["links"]) == ("active", 1, "current", [])

    r = client.put(f"/api/intentions/{o['id']}/links", json={"item_id": item, "landmark": True})
    assert r.status_code == 200
    r = client.put(f"/api/intentions/{o['id']}/links", json={"collection_id": collection})
    links = r.json()["links"]
    assert [(link["item_id"], link["collection_id"], link["landmark"]) for link in links] == [
        (item, None, True),
        (None, collection, False),
    ]
    assert links[1]["title"] == "Ontology"

    r = client.patch(
        f"/api/intentions/{o['id']}",
        json={"statement": "read the ontology papers in order", "state": "faded"},
    )
    assert (r.json()["version"], r.json()["state"]) == (2, "faded")

    r = client.delete(f"/api/intentions/{o['id']}/links", params={"collection_id": collection})
    assert len(r.json()["links"]) == 1

    history = client.get(f"/api/intentions/{o['id']}/history").json()
    assert [h["reason"] for h in history] == [
        "unlinked",
        "state: faded",
        "revised",
        "linked",
        "linked as a landmark",
    ]
    assert history[0]["state"] == "faded" and len(history[0]["links"]) == 2

    listed = client.get("/api/intentions", params={"state": "faded"}).json()
    assert [x["id"] for x in listed] == [o["id"]]
    assert client.get("/api/intentions", params={"state": "active"}).json() == []


def test_the_rules_are_refused(client, test_config) -> None:
    item, _, collection = _ids(test_config)
    o = client.post("/api/intentions", json={"statement": "o"}).json()
    url = f"/api/intentions/{o['id']}/links"
    assert client.put(url, json={"collection_id": collection, "landmark": True}).status_code == 422
    assert client.put(url, json={"item_id": item, "collection_id": collection}).status_code == 422
    assert client.put(url, json={}).status_code == 422
    assert client.put(url, json={"item_id": 999999}).status_code == 422
    assert client.patch(f"/api/intentions/{o['id']}", json={"state": "done"}).status_code == 422
    assert client.post("/api/intentions", json={"statement": " "}).status_code == 422
    assert client.get("/api/intentions/999999").status_code == 404
    # No route deletes an intention, or a collection
    assert client.delete(f"/api/intentions/{o['id']}").status_code == 405
    assert client.delete(f"/api/collections/{collection}").status_code == 405


def test_what_serves_from_either_end(client, test_config) -> None:
    item, other, collection = _ids(test_config)
    a = client.post("/api/intentions", json={"statement": "a"}).json()["id"]
    b = client.post("/api/intentions", json={"statement": "b"}).json()["id"]
    client.put(f"/api/intentions/{a}/links", json={"item_id": item, "landmark": True})
    client.put(f"/api/intentions/{a}/links", json={"item_id": other})
    client.put(f"/api/intentions/{b}/links", json={"item_id": item})
    client.put(f"/api/intentions/{b}/links", json={"collection_id": collection})

    def ids(params: dict) -> list[int]:
        return [i["id"] for i in client.get("/api/items", params=params).json()["items"]]

    assert sorted(ids({"intention": a})) == sorted([item, other])
    assert ids({"intention": a, "landmark": True}) == [item]
    assert ids({"intention": a, "landmark": False}) == [other]
    assert ids({"intention": b, "landmark": True}) == []

    def serving(params: dict) -> list[int]:
        return sorted(o["id"] for o in client.get("/api/intentions", params=params).json())

    assert serving({"item_id": item}) == sorted([a, b])
    assert serving({"item_id": other}) == [a]
    assert serving({"collection_id": collection}) == [b]


def test_a_stub_that_serves_is_listed(client, test_config) -> None:
    with get_connection(test_config) as conn:
        stub = conn.execute(
            "INSERT INTO items (source_type, source_id, content, held) "
            "VALUES ('linkedin', 'stub:urn:x', '', 0) RETURNING id"
        ).fetchone()[0]
        conn.commit()
    o = client.post("/api/intentions", json={"statement": "o"}).json()["id"]
    client.put(f"/api/intentions/{o}/links", json={"item_id": stub})
    items = client.get("/api/items", params={"intention": o}).json()["items"]
    assert [i["id"] for i in items] == [stub]
    assert stub not in [i["id"] for i in client.get("/api/items").json()["items"]]
