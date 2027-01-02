"""Check that each kind of share opens the right dialog, reading files by id (#462).

The Android app's share-receive plugin keeps what another app shared; the page
takes it with get_share and reads each file with read_share(id). This drives the
page as the Android app would, with a stub for the two plugin commands, against
a test server in a temporary HOME. Nothing touches the live database, and no
phone is needed; the plugin's Kotlin side is checked on a phone.

    uv run --with playwright==1.47.0 python scripts/check_share.py

Exits 1 if any check fails.
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_redraws import Checks, free_port, start_server  # noqa: E402

FILE_ID = "0123456789abcdef0123456789abcdef"


def as_http(url: str) -> str:
    return url.replace("https://", "http://", 1)


def one(mime: str, name: str) -> dict:
    """A share of one file."""
    return {"mimeType": mime, "files": [{"id": FILE_ID, "name": name, "mimeType": mime}]}


# Stands in for the Tauri runtime: get_share hands out window.__share once;
# read_share returns window.__bytes for a known id and records every id asked.
TAURI_STUB = """
window.__share = null; window.__bytes = {}; window.__reads = [];
window.__TAURI_INTERNALS__ = {
  transformCallback: () => 0,
  invoke: async (cmd, args) => {
    if (cmd === 'plugin:share-receive|get_share') {
      const s = window.__share; window.__share = null; return s;
    }
    if (cmd === 'plugin:share-receive|read_share') {
      window.__reads.push(args.id);
      const b = window.__bytes[args.id];
      if (!b) throw 'not a share id';
      return new TextEncoder().encode(b).buffer;
    }
    if (cmd === 'plugin:event|listen') return 0;
    if (cmd === 'get_app_version') return 'check';
    if (cmd === 'get_stt_status') return { listening: false, model_exists: true, model_path: '' };
    throw 'unexpected command ' + cmd;
  },
};
"""

CASES = [
    # name, share, bytes by id, the modal that must open
    (
        "an audio file opens the share dialog",
        one("audio/mp4", "memo.m4a"),
        {FILE_ID: "audio"},
        "share-file-modal",
    ),
    (
        "one image opens the image dialog",
        one("image/png", "photo.png"),
        {FILE_ID: "png"},
        "image-capture-modal",
    ),
    (
        "several images open the multi-image dialog",
        {
            "mimeType": "image/jpeg",
            "files": [
                {"id": FILE_ID, "name": "a.jpg", "mimeType": "image/jpeg"},
                {"id": "f" * 32, "name": "b.jpg", "mimeType": "image/jpeg"},
            ],
        },
        {FILE_ID: "a", "f" * 32: "b"},
        "multi-image-capture-modal",
    ),
    (
        "an HTML file opens the HTML import dialog",
        one("text/html", "page.html"),
        {FILE_ID: "<html><body><h1>Checked page</h1></body></html>"},
        "html-import-modal",
    ),
    (
        "a PDF opens the share dialog",
        one("application/pdf", "paper.pdf"),
        {FILE_ID: "%PDF-1.4"},
        "share-file-modal",
    ),
    (
        "a Markdown file opens the share dialog",
        one("text/markdown", "notes.md"),
        {FILE_ID: "# Notes"},
        "share-file-modal",
    ),
    (
        "shared text opens the capture dialog",
        {
            "mimeType": "text/plain",
            "files": [],
            "text": "https://example.org/a-page",
            "subject": "A page",
        },
        {},
        "capture-modal",
    ),
    (
        "a page whose link holds a YouTube one opens the capture dialog",
        {
            "mimeType": "text/plain",
            "files": [],
            "text": "https://example.org/?u=https://youtube.com/shorts/dQw4w9WgXcQ",
            "subject": "A page",
        },
        {},
        "capture-modal",
    ),
] + [
    (
        f"a shared YouTube link opens the capture dialog: {link}",
        {"mimeType": "text/plain", "files": [], "text": f"https://{link}", "subject": "A video"},
        {},
        "capture-modal",
    )
    for link in (
        "www.youtube.com/watch?v=dQw4w9WgXcQ",
        "youtu.be/dQw4w9WgXcQ?si=x",
        "youtube.com/shorts/dQw4w9WgXcQ?is=x",
        "www.youtube.com/live/dQw4w9WgXcQ?feature=share",
    )
]


def open_modals(page: Page) -> list[str]:
    return page.eval_on_selector_all(
        ".modal.open, [id$='-modal'].open", "els => els.map(e => e.id)"
    )


def check_keep(page: Page, checks: Checks, audio: bool) -> None:
    """Keep recording: offered for a recording only, ticked, and sent as chosen (#506)."""
    box = page.locator("#share-file-keep")
    checks.check(
        f"  ...Keep recording is {'' if audio else 'not '}offered", box.is_visible() == audio
    )
    if not audio:
        return
    checks.check("  ...and starts ticked", box.is_checked())
    sent: list[str] = []

    def transcribed(route):
        sent.append(route.request.post_data_buffer.decode("utf-8", "replace"))
        route.fulfill(status=422, json={"detail": "No speech detected in audio"})

    page.route("**/api/voice/transcribe", transcribed)
    for keep in (True, False):
        if not keep:
            page.evaluate(
                "s => { window.__share = s;"
                " document.dispatchEvent(new Event('visibilitychange')); }",
                one("audio/mp4", "memo.m4a"),
            )
            page.wait_for_selector("#share-file-modal.open", timeout=8000)
            checks.check("  ...opened again, it is ticked again", box.is_checked())
            box.uncheck()
            hint = page.inner_text("#share-file-keep-hint")
            checks.check("  ...unticked, it says the recording is deleted", "deleted" in hint)
        page.click("#share-file-save")
        page.wait_for_timeout(500)
        part = f'name="keep_recording"\r\n\r\n{str(keep).lower()}\r\n'
        checks.check(f"  ...saved with keep_recording={str(keep).lower()}", part in sent[-1])


def check_link(page: Page, checks: Checks, url: str) -> None:
    """A YouTube link of any kind is saved as the video, with its transcript (#523)."""
    video = "example.org" not in url
    offered = page.locator("#capture-transcript-option").is_visible()
    checks.check(f"  ...its transcript is {'' if video else 'not '}offered", offered == video)
    sent: list[tuple[str, str]] = []

    def saved(route):
        sent.append((route.request.url.split("/api/")[1], route.request.post_data_json["url"]))
        route.fulfill(json={"item_id": 1, "title": "A video", "created": True, "word_count": 9})

    for path in ("youtube/import-video", "youtube/fetch-transcript", "items"):
        page.route(f"**/api/{path}", saved)
    page.click("#capture-save-btn")
    page.wait_for_selector("#capture-modal:not(.open)", state="attached", timeout=8000)
    wanted = ["youtube/import-video", "youtube/fetch-transcript"] if video else ["items"]
    checks.check(f"  ...saved with {sent}", sent == [(w, url) for w in wanted])


MODELS = ["base.en", "base", "small", "large-v3-turbo"]


def share_again(page: Page, name: str = "memo.m4a") -> None:
    page.evaluate(
        "s => { window.__share = s; document.dispatchEvent(new Event('visibilitychange')); }",
        one("audio/mp4", name),
    )
    page.wait_for_selector("#share-file-modal.open", timeout=8000)


def check_model(page: Page, checks: Checks, audio: bool) -> None:
    """The model list: for a recording only, by name, on the default, sent as chosen (#506)."""
    select = page.locator("#share-file-model")
    if not audio:
        checks.check("  ...the model list is not offered", not select.is_visible())
        return
    page.unroute("**/api/voice/transcribe")
    sent: list[str] = []
    reply: dict = {"status": 422, "json": {"detail": "No speech detected in audio"}}
    held: list = []

    def transcribed(route):
        sent.append(route.request.post_data_buffer.decode("utf-8", "replace"))
        if reply:
            route.fulfill(**reply)
        else:
            held.append(route)

    def toast() -> str:
        return page.locator("#toasts > *").last.inner_text()

    page.route("**/api/voice/transcribe", transcribed)
    share_again(page)
    page.wait_for_function("document.querySelectorAll('#share-file-model option').length > 1")
    checks.check("  ...the model list is offered", select.is_visible())
    names = select.locator("option").all_text_contents()
    checks.check(f"  ...it names the server's models: {names}", names == MODELS)
    checks.check("  ...it starts on the default", select.input_value() == "base.en")
    select.select_option("large-v3-turbo")
    page.click("#share-file-save")
    page.wait_for_timeout(500)
    part = 'name="model"\r\n\r\nlarge-v3-turbo\r\n'
    checks.check("  ...the chosen model is sent", part in sent[-1])
    checks.check(f"  ...a refusal gives its reason: {toast()}", "No speech" in toast())

    share_again(page)
    page.wait_for_function("document.querySelectorAll('#share-file-model option').length > 1")
    checks.check("  ...opened again, it is on the default again", select.input_value() == "base.en")
    select.select_option("small")
    reply.clear()
    page.click("#share-file-save")
    page.wait_for_timeout(500)
    status = page.inner_text("#record-status")
    checks.check(f"  ...while it works, it names the model: {status}", "with small" in status)
    held[-1].abort()
    page.wait_for_timeout(500)
    checks.check(
        f"  ...a lost connection is not called a failure: {toast()}",
        "may still be saved: look in Notes" in toast(),
    )

    share_again(page)
    page.wait_for_function("document.querySelectorAll('#share-file-model option').length > 1")
    select.select_option("small")
    page.check("input[name=share-file-mode][value=attach]")
    page.fill("#share-file-search", "Plaque")
    page.locator("#share-file-results > *", has_text="Plaque photo").first.click()
    page.wait_for_function(
        "document.getElementById('share-file-selected').textContent.includes('Plaque photo')"
    )
    page.click("#share-file-save")
    page.wait_for_timeout(500)
    hint = page.inner_text("#share-file-hint")
    checks.check(
        f"  ...when attaching, it names the model: {hint}",
        "with small" in hint,
    )
    held[-1].abort()
    page.wait_for_timeout(500)
    checks.check(
        f"  ...when attaching, it points to the item: {toast()}",
        "look under the item you picked" in toast(),
    )
    page.click("#share-file-cancel")

    share_again(page, "memo.amr")
    before = len(sent)
    page.click("#share-file-save")
    page.wait_for_timeout(500)
    status = page.inner_text("#record-status")
    checks.check(
        f"  ...a format it can't take is not sent, and nothing says it is working: {toast()}",
        len(sent) == before and "Unsupported" in toast() and not status,
    )

    page.route("**/api/voice/models", lambda route: route.abort())
    share_again(page)
    page.wait_for_function(
        "document.getElementById('share-file-model').textContent.includes('not loaded')"
    )
    page.click("#share-file-save")
    page.wait_for_timeout(500)
    status = page.inner_text("#record-status")
    checks.check(
        f"  ...without the list, it says the default is at work: {status}",
        "with the server's default" in status,
    )
    held[-1].abort()
    checks.check("  ...without the list, no model is sent", 'name="model"' not in sent[-1])


def run(port: int) -> list[str]:
    checks = Checks()
    http = f"http://127.0.0.1:{port}"
    settings = json.dumps({"host": "127.0.0.1", "port": port})
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, share, data, modal in CASES:
            page = browser.new_page(viewport={"width": 400, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            # In the app the page calls https://<host>:<port>; the test server speaks HTTP.
            page.route(
                f"https://127.0.0.1:{port}/**",
                lambda route: route.fulfill(response=route.fetch(url=as_http(route.request.url))),
            )
            page.add_init_script(
                f"localStorage.setItem('lestash-settings', {json.dumps(settings)});"
                + TAURI_STUB
                + f"window.__share = {json.dumps(share)}; window.__bytes = {json.dumps(data)};"
            )
            if modal == "share-file-modal":  # something to attach a recording to
                item = {"source_type": "image", "source_id": name, "title": "Plaque photo"}
                item |= {"content": "[Image]", "is_own_content": True}
                page.request.post(http + "/api/items", data=item)
            page.goto(http + "/")
            with contextlib.suppress(Exception):
                page.wait_for_selector(f"#{modal}.open", timeout=8000)
            opened = open_modals(page)
            reads = page.evaluate("window.__reads")
            wanted = [f["id"] for f in share["files"]]
            checks.check(
                f"{name}{'' if opened == [modal] else f' (open: {opened})'}",
                opened == [modal],
            )
            checks.check(
                f"  ...it read {len(wanted)} file(s) by id", sorted(reads) == sorted(wanted)
            )
            if modal == "html-import-modal":
                preview = page.inner_text("#html-import-preview")
                checks.check("  ...and shows the page's own text", "Checked page" in preview)
            # Coming back to the app checks again; the share was taken, so nothing reopens
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            page.wait_for_timeout(300)
            again = page.evaluate("window.__reads")
            checks.check("  ...and it is handled once", sorted(again) == sorted(wanted))
            if modal == "share-file-modal":
                check_keep(page, checks, audio=share["mimeType"].startswith("audio/"))
                check_model(page, checks, audio=share["mimeType"].startswith("audio/"))
            if modal == "capture-modal":
                check_link(page, checks, share["text"])
            checks.check(
                f"  ...with no page errors{'' if not errors else f': {errors}'}", not errors
            )
            page.unroute_all(behavior="ignoreErrors")  # a save redraws: requests may be out
            page.close()
        browser.close()
    return checks.failed


def main() -> None:
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="lestash-share-check-") as home:
        server = start_server(home, port)
        try:
            failed = run(port)
        finally:
            server.terminate()
            server.wait(timeout=10)
    print()
    print("all passed" if not failed else f"{len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
