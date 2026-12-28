"""Check "Transcribe with" on a kept recording's page (#506).

Drives the item page against a test server in a temporary HOME, with the speech
models stubbed in the browser's requests: nothing is transcribed, and nothing
touches the live database. The server's side has its own tests.

    uv run --with playwright==1.47.0 python scripts/check_transcribe_with.py

Exits 1 if any check fails.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_redraws import Checks, call, free_port, start_server  # noqa: E402

MODELS = ["base.en", "base", "small", "large-v3-turbo"]
AUDIO = [{"id": 1, "media_type": "audio", "available": True, "serve_url": "/x", "position": 0}]


def note(base: str, source_id: str, title: str, **more) -> dict:
    body = {"source_type": "voice", "source_id": source_id, "title": title}
    body |= {"content": f"The words of {title}.", "metadata": {"input_type": "transcript"}}
    return call(base, "POST", "/api/items", body | more)


def run(base: str) -> list[str]:
    c = Checks()
    recording = note(base, "rec", "Plaque")["id"]
    note(base, "t1", "Plaque (base.en)", parent_id=recording)
    plain = note(base, "plain", "No audio")["id"]
    used = ["base.en"]
    held: list = []
    sent: list[str] = []

    def with_audio(route) -> None:
        response = route.fetch()
        body = response.json()
        if body.get("id") == recording:
            body["media"] = AUDIO
        route.fulfill(response=response, json=body)

    def answer(title: str) -> None:
        """The held request is answered: the note is saved, and named in the reply."""
        saved = note(base, title, title, parent_id=recording)
        reply = {"title": title, "transcript_id": saved["id"], "item_id": recording}
        held.pop().fulfill(status=201, content_type="application/json", body=json.dumps(reply))

    def hold(route) -> None:
        sent.append(route.request.post_data or "")
        held.append(route)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page: Page = browser.new_page(viewport={"width": 400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(f"**/api/items/{recording}?*", with_audio)
        page.route(f"**/api/items/{recording}", with_audio)
        page.route(
            "**/api/voice/models?*",
            lambda r: r.fulfill(json={"default": "base.en", "models": MODELS, "used": used}),
        )
        page.route("**/api/voice/recordings/*/transcripts", hold)

        box = page.locator(".transcribe-with")
        select = page.locator("#transcribe-with-model")
        button = box.locator("button")

        def wait(ms: int = 700) -> None:
            page.wait_for_timeout(ms)

        def toast() -> str:
            return page.locator("#toasts > *").last.inner_text()

        page.goto(f"{base}/items/{plain}")
        wait(1200)
        c.check("an item with no recording has no list", box.count() == 0)

        page.goto(f"{base}/items/{recording}")
        wait(1200)
        options = select.locator("option").all_text_contents()
        c.check(
            f"a recording lists the models, the used one marked: {options}",
            options == ["base.en (done)", *MODELS[1:]],
        )
        c.check("it opens on the first model not used", select.input_value() == "base")

        select.select_option("small")
        button.click()
        page.click("text=+ Add")
        page.click('[data-action="show-note-form"]')
        page.fill("#note-text", "half a note")
        wait()
        c.check("the chosen model is sent", json.loads(sent[-1]) == {"model": "small"})
        c.check("while it works the button is off", button.is_disabled())
        c.check("while it works it names the model", "with small" in box.inner_text())
        used.append("small")
        answer("Plaque (small)")
        wait(1200)
        parts = page.inner_text("#children-list")
        c.check("the transcript joins the parts", "Plaque (small)" in parts)
        c.check("the first transcript stays", "Plaque (base.en)" in parts)
        count = page.inner_text("#parts-title")
        c.check(f"the parts are counted: {count}", count == "Parts (2)")
        c.check("a note being written is kept", page.input_value("#note-text") == "half a note")
        c.check("the list is ready again", button.is_enabled() and select.input_value() == "base")
        page.click('[data-action="save-note"]')
        wait(1200)
        count = page.inner_text("#parts-title")
        c.check(f"a note added next is counted too: {count}", count == "Parts (3)")

        button.click()
        wait()
        # Within the app, as a link does: a new page load would end the request
        go = f"import('/js/router.js').then(r => r.navigate('/items/{plain}'))"
        page.evaluate(go)
        wait(1200)
        used.append("base")
        answer("Plaque (base)")
        wait()
        c.check(f"done after leaving the page: {toast()}", "Plaque (base)" in toast())
        parts = page.inner_text("#children-list")
        c.check("another item's parts are left alone", "Plaque (base)" not in parts)

        page.goto(f"{base}/items/{recording}")
        wait(1200)
        button.click()
        wait()
        held.pop().fulfill(status=422, json={"detail": "No speech detected in audio"})
        wait()
        c.check(f"a refusal gives its reason: {toast()}", "No speech" in toast())
        c.check("after it, you can try again", button.is_enabled())
        button.click()
        wait()
        held.pop().abort()
        wait()
        c.check(f"a lost connection is said: {toast()}", "may still be saved" in toast())

        page.route("**/api/items/*", lambda r: r.abort())
        button.click()
        wait()
        answer("Plaque (large-v3-turbo)")
        wait()
        c.check(
            f"a saved note that can't be read is not a failure: {toast()}", "is saved" in toast()
        )
        page.unroute("**/api/items/*")
        page.route(f"**/api/items/{recording}", with_audio)
        page.evaluate(go)
        wait()
        page.evaluate(go.replace(f"/items/{plain}", f"/items/{recording}"))
        wait(1200)
        shown = page.inner_text("#children-list"), page.inner_text("#parts-title")
        c.check(
            f"  ...opened again, it is there and counted: {shown[1]}",
            "(large-v3-turbo)" in shown[0] and shown[1] == "Parts (5)",
        )

        # The page shown when the connection was lost, then a try that works
        used[:] = MODELS[:1]
        page.goto(f"{base}/items/{recording}")
        wait(1200)
        button.click()
        wait()
        held.pop().abort()
        wait()
        button.click()
        wait()
        answer("Plaque (after a failure)")
        wait(1200)
        count = page.inner_text("#parts-title")
        c.check(f"after a failure, the next one is counted: {count}", count == "Parts (6)")
        page.click("text=+ Add")
        page.click('[data-action="show-note-form"]')
        page.fill("#note-text", "another note")
        page.click('[data-action="save-note"]')
        wait(1200)
        count = page.inner_text("#parts-title")
        c.check(f"  ...and so is a note after it: {count}", count == "Parts (7)")

        used[:] = MODELS
        page.goto(f"{base}/items/{recording}")
        wait(1200)
        c.check("with every model used, there is nothing to press", button.is_disabled())
        c.check("  ...and it says why", "every model" in box.inner_text())

        page.unroute("**/api/voice/models?*")
        page.route("**/api/voice/models?*", lambda r: r.abort())
        page.goto(f"{base}/items/{recording}")
        wait(1200)
        c.check("a list that can't load is said", "Could not load" in box.inner_text())
        c.check(f"no page errors{f': {errors}' if errors else ''}", not errors)
        browser.close()
    return c.failed


def main() -> None:
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="lestash-transcribe-check-") as home:
        server = start_server(home, port)
        try:
            failed = run(f"http://127.0.0.1:{port}")
        finally:
            server.terminate()
            server.wait(timeout=10)
    print("all passed" if not failed else f"{len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
