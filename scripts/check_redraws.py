"""Check how the app's pages redraw (#459): reconnect, failed loads and stale draws.

The rule (docs/ux-object-model-design.md, "How a screen is built"): something you
didn't do, such as a reconnect, must not redraw a page or lose an edit in progress;
a page whose load failed is drawn again. A draw that a newer one replaced must not
land.

It starts a test server on a free port, with HOME in a new temporary folder, seeds
an item, a collection and an intention through the API, then drives Chromium.
Nothing touches the live database.

    uv run --with playwright==1.47.0 python scripts/check_redraws.py
    uv run --with playwright==1.47.0 python -m playwright install chromium   # once

Exits 1 if any check fails.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def people_list(url: str) -> bool:
    """The People list's requests only: the glob "people?*" also matches /people/me."""
    return "/api/people?" in url


STATIC = ROOT / "app" / "src"
ME = {
    "id": 1,
    "is_self": True,
    "kind": "person",
    "name": "Check Person",
    "short_name": "Check",
    "accounts": [],
    "made": [],
    "your_activity": [],
    "items": 0,
    "mentioned_in": 0,
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(base: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        base + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def start_server(home: str, port: int) -> subprocess.Popen:
    env = {**os.environ, "HOME": home}
    server = subprocess.Popen(
        [
            str(Path(sys.executable).parent / "lestash-server"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--static-dir",
            str(STATIC),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(300):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/intentions")
            return server
        except OSError:
            time.sleep(0.1)
    server.kill()
    raise SystemExit("the test server did not start")


def seed(base: str) -> dict:
    item = call(
        base,
        "POST",
        "/api/items",
        {
            "source_type": "check",
            "source_id": "check-1",
            "title": "A checked note",
            "content": "The words of a checked note.",
        },
    )
    coll = call(base, "POST", "/api/collections", {"name": "A checked collection"})
    call(base, "POST", f"/api/collections/{coll['id']}/items", {"item_id": item["id"]})
    intent = call(base, "POST", "/api/intentions", {"statement": "A checked intention"})
    call(base, "PUT", f"/api/intentions/{intent['id']}/links", {"item_id": item["id"]})
    return {"item": item["id"], "collection": coll["id"], "intention": intent["id"]}


class Checks:
    def __init__(self) -> None:
        self.failed: list[str] = []

    def check(self, name: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            self.failed.append(name)


def text(page: Page) -> str:
    return page.inner_text("main")


def settle(page: Page, ms: int = 1200) -> None:
    page.wait_for_timeout(ms)


def reconnect(page: Page) -> None:
    page.evaluate("reconnect()")
    settle(page)


def failed_then_reconnect(
    c: Checks, page: Page, base: str, path: str, api, expect: str, restore=None
) -> None:
    """The page's load fails; after reconnect it is drawn. `restore` puts back a stub
    that unroute removed with the failure."""
    page.route(api, lambda r: r.abort())
    page.goto(base + path)
    settle(page)
    broke = expect not in text(page)
    page.unroute(api)
    if restore:
        restore(page)
    reconnect(page)
    c.check(f"{path}: a failed load is drawn again on reconnect", broke and expect in text(page))


def stub_me(page: Page, name: str = "Check Person") -> None:
    page.route(
        "**/api/people/me",
        lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({**ME, "name": name})
        ),
    )


def run(base: str, ids: dict) -> list[str]:
    c = Checks()
    i, coll, item = ids["intention"], ids["collection"], ids["item"]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # A failed load is drawn again on reconnect
        failed_then_reconnect(
            c, page, base, "/intentions", "**/api/intentions", "A checked intention"
        )
        failed_then_reconnect(
            c, page, base, f"/intentions/{i}", f"**/api/intentions/{i}", "A checked intention"
        )
        failed_then_reconnect(
            c, page, base, f"/items/{item}", f"**/api/items/{item}?*", "A checked note"
        )
        failed_then_reconnect(
            c,
            page,
            base,
            f"/collections/{coll}",
            f"**/api/collections/{coll}",
            "A checked collection",
        )
        failed_then_reconnect(c, page, base, "/people", people_list, "in all")
        stub_me(page)
        failed_then_reconnect(
            c, page, base, "/people/me", "**/api/people/me", "Check Person", restore=stub_me
        )
        page.unroute("**/api/people/me")
        # Keyword: hybrid waits on the embedding model, which a new test folder lacks
        failed_then_reconnect(
            c,
            page,
            base,
            "/search?q=checked&mode=keyword",
            "**/api/items/search?*",
            "A checked note",
        )

        # Reconnect on a loaded page keeps what you typed
        page.goto(base + f"/intentions/{i}")
        settle(page)
        page.click("#intention-revise")
        page.fill("#intention-revise-form textarea", "half-typed words")
        reconnect(page)
        c.check(
            "intention page: reconnect keeps an open Revise",
            page.input_value("#intention-revise-form textarea") == "half-typed words",
        )
        page.goto(base + "/people")
        settle(page)
        page.fill(".people-search input", "half-typed")
        reconnect(page)
        c.check(
            "/people: reconnect keeps a name typed but not searched",
            page.input_value(".people-search input") == "half-typed",
        )
        stub_me(page)
        page.goto(base + "/people/me")
        settle(page)
        page.fill("#short-name-input", "typed")
        reconnect(page)
        c.check(
            "/people/me: reconnect keeps a byline edit",
            page.input_value("#short-name-input") == "typed",
        )
        page.unroute("**/api/people/me")

        # A draw that a newer one replaced does not land: the older answer comes last
        def older_last(path: str, api: str, old: dict, new: dict, title: str, sel: str) -> None:
            held = []
            seen = {"n": 0}

            def answer(r):
                seen["n"] += 1
                body = old if seen["n"] == 1 else new
                if seen["n"] == 1:
                    held.append((r, body))
                else:
                    r.fulfill(status=200, content_type="application/json", body=json.dumps(body))

            page.goto(base + "/more")
            settle(page, 500)
            page.route(api, answer)
            for q in ("?a=1", "?a=2"):
                go = f"history.pushState({{}}, '', '{path}{q}')"
                page.evaluate(f"{go}; dispatchEvent(new PopStateEvent('popstate'))")
                settle(page, 400)
            r, body = held[0]
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            settle(page)
            page.unroute(api)
            c.check(title, "NEWER" in page.inner_text(sel))

        intent = call(base, "GET", f"/api/intentions/{i}")
        older_last(
            f"/intentions/{i}",
            f"**/api/intentions/{i}",
            {**intent, "statement": "OLDER"},
            {**intent, "statement": "NEWER"},
            "intention page: an older draw finishing last does not land",
            "#intention-statement",
        )
        older_last(
            "/people/me",
            "**/api/people/me",
            {**ME, "name": "OLDER"},
            {**ME, "name": "NEWER"},
            "person page: an older draw finishing last does not land",
            "#item-view-content .item-view-title",
        )

        # The collection page after your own changes: the older reload's answer comes last
        page.goto(base + f"/collections/{coll}")
        settle(page)
        detail = call(base, "GET", f"/api/collections/{coll}")
        reloads = {"n": 0}
        held = []

        def coll_answer(r):
            reloads["n"] += 1
            name = "OLDER" if reloads["n"] == 1 else "NEWER"
            body = json.dumps({**detail, "name": name})
            if reloads["n"] == 1:
                held.append((r, body))
            else:
                r.fulfill(status=200, content_type="application/json", body=body)

        page.route(f"**/api/collections/{coll}", coll_answer)

        def wait_for_reloads(n: int) -> None:
            for _ in range(100):
                if reloads["n"] >= n:
                    return
                page.wait_for_timeout(50)

        page.click("#collection-kobo-switch")
        wait_for_reloads(1)
        page.click("#collection-kobo-switch")
        wait_for_reloads(2)
        settle(page, 600)
        if held:
            r, body = held[0]
            r.fulfill(status=200, content_type="application/json", body=body)
        settle(page)
        page.unroute(f"**/api/collections/{coll}")
        if reloads["n"] != 2:
            print(f"    collection page: {reloads['n']} reloads, not 2")
        c.check(
            "collection page: an older reload finishing last does not land",
            "NEWER" in page.inner_text("#item-view-content .item-view-title"),
        )

        # The Timeline refreshes on reconnect: a day's entries change while you are away
        page.goto(base + "/")
        settle(page)
        fetched = []
        page.on("request", lambda r: fetched.append(r.url) if "/api/timeline" in r.url else None)
        reconnect(page)
        c.check("/: reconnect fetches the day again", bool(fetched))

        # After your own change, the page is drawn again in place: same scroll, History open
        page.set_viewport_size({"width": 400, "height": 300})
        page.goto(base + f"/intentions/{i}")
        settle(page)
        page.click("summary:has-text('History')")
        scroller = "document.querySelector('main')"
        page.evaluate(f"{scroller}.scrollTop = 120")
        before = page.evaluate(f"{scroller}.scrollTop")
        page.click(".intention-states button[data-state='faded']")
        settle(page)
        c.check(
            "intention page: a change redraws in place, at the same scroll, History open",
            "Faded" in page.inner_text(".intention-states button[aria-pressed='true']")
            and before > 0
            and page.evaluate(f"{scroller}.scrollTop") == before
            and page.locator(".intention-history-section[open]").count() == 1,
        )
        page.click(".intention-states button[data-state='active']")
        settle(page)
        page.set_viewport_size({"width": 400, "height": 900})

        # Load more fails on the People list: the list stays, and Load more tries again
        people = [
            {
                "id": n,
                "is_self": False,
                "kind": "person",
                "name": f"Person {n}",
                "platforms": [],
                "items": 1,
            }
            for n in range(1, 51)
        ]
        pages = {"n": 0}

        def people_answer(r):
            pages["n"] += 1
            if pages["n"] == 2:
                return r.abort()
            body = {"people": people, "total": 60, "limit": 50, "offset": 0}
            r.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        page.route(people_list, people_answer)
        page.goto(base + "/people?switch=ai")
        settle(page)
        page.click(".people-more")
        settle(page)
        c.check(
            "/people: a failed Load more keeps the list and the button",
            page.locator(".people-list > *").count() == 50 and page.is_visible(".people-more"),
        )
        page.unroute(people_list)

        # Every other page loads and takes a reconnect without a page error
        for path in (
            "/recent",
            "/notes",
            "/library",
            "/collections",
            "/more",
            "/help",
            "/settings/sources",
            "/settings/stats",
            "/settings/debug",
            "/day/2026-03-01",
        ):
            page.goto(base + path)
            settle(page, 800)
            reconnect(page)

        c.check("no page errors", not errors)
        for e in errors:
            print("   ", e)
        browser.close()
    return c.failed


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="lestash-redraws-") as home:
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        server = start_server(home, port)
        try:
            failed = run(base, seed(base))
        finally:
            server.terminate()
            server.wait()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
