"""Check that a recording uploaded or made on the Notes page, or made from an item's
"+ Add" form, is saved as you choose (#520, #515).

All open the box a shared recording does: "Transcribe with" and "Keep recording". A
recording just made is held by nothing else, so it must outlast a failure and Back.
The browser's pretend microphone is recorded; the server's transcription is a stub.

    uv run --with playwright==1.47.0 python scripts/check_web_recording.py

Exits 1 if any check fails.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_redraws import Checks, call, free_port, start_server  # noqa: E402

MIC = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]
JOURNAL = {"name": "Morning journal.mp3", "mimeType": "audio/mpeg", "buffer": b"audio"}


def run(base: str) -> list[str]:
    c = Checks()
    item = {"source_type": "image", "source_id": "p", "title": "Plaque photo", "content": "x"}
    plaque = call(base, "POST", "/api/items", item)["id"]
    bare = {
        "source_type": "web",
        "source_id": "b",
        "content": "",
        "url": "https://example.org/post",
    }
    stub = call(base, "POST", "/api/items", bare)["id"]
    sent: list[str] = []
    held: list = []

    def hold(route) -> None:
        sent.append(route.request.post_data_buffer.decode("utf-8", "replace"))
        held.append(route)

    def field(name: str) -> str | None:
        found = re.search(rf'name="{name}"\r\n\r\n(.*?)\r\n', sent[-1])
        return found and found.group(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=MIC)
        page: Page = browser.new_page(viewport={"width": 900, "height": 800})
        page.set_default_timeout(8000)
        page.add_init_script("""
            window.__recorders = []; window.__slow = 0;
            window.MediaRecorder = class extends MediaRecorder {
              constructor(...a) { super(...a); window.__recorders.push(this); }
            };
            const ask = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia = async (c) => {
              await new Promise((r) => setTimeout(r, window.__slow)); return ask(c);
            };
        """)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/api/voice/transcribe", hold)
        box = page.locator("#share-file-modal")
        model = page.locator("#share-file-model")
        keep = page.locator("#share-file-keep")
        player = page.locator("#share-file-player")
        record = page.locator("#record-btn")
        upload = page.locator("#upload-btn")

        def wait(ms: int = 500) -> None:
            page.wait_for_timeout(ms)

        def toast() -> str:
            return page.locator("#toasts > *").last.inner_text()

        def status() -> str:
            return page.inner_text("#record-status")

        def upload_off() -> bool:
            return upload.evaluate("e => getComputedStyle(e).pointerEvents") == "none"

        def listed() -> None:
            page.wait_for_function(
                "document.querySelectorAll('#share-file-model option').length > 1", timeout=8000
            )

        def answer(parent: int | None = None) -> None:
            reply = {"title": "Morning journal", "text": "three small words", "parent_id": parent}
            held.pop().fulfill(status=201, json=reply)
            wait()

        def make() -> None:
            record.dispatch_event("click")  # it pulses, so it is never "stable" to click
            wait(1500)
            record.dispatch_event("click")
            page.wait_for_selector("#share-file-modal.open", timeout=8000)
            listed()

        page.goto(base + "/")
        wait()
        page.locator('a[href="/notes"]').first.click()  # in the app, so Back stays in it
        wait(800)

        # Upload File
        page.set_input_files("#audio-file-input", JOURNAL)
        listed()
        c.check("an uploaded recording opens the box", box.is_visible())
        c.check("  ...and nothing is sent yet", not sent)
        c.check("  ...named as a recording", "Save Recording" in box.inner_text())
        c.check("  ...Keep recording starts ticked", keep.is_checked())
        c.check("  ...the model starts on the default", model.input_value() == "base.en")
        c.check("  ...with no player: you have the file", not player.is_visible())
        page.click("#share-file-cancel")
        c.check("  ...Cancel saves nothing", not box.is_visible() and not sent)
        page.set_input_files("#audio-file-input", JOURNAL)
        listed()
        c.check("the same file can be picked again", box.is_visible())
        model.select_option("small")
        page.click("#share-file-save")
        wait()
        c.check("the chosen model is sent", field("model") == "small")
        c.check("the recording is kept", field("keep_recording") == "true")
        c.check("it is named after the file", field("title") == "Morning journal")
        c.check(f"while it works it names the model: {status()}", "with small" in status())
        c.check("while it works no other can start", record.is_disabled() and upload_off())
        answer()
        c.check(f"it says it is saved: {toast()}", "Saved: Morning journal" in toast())
        c.check("then another can start", record.is_enabled() and not upload_off())
        page.set_input_files("#audio-file-input", JOURNAL)
        listed()
        keep.uncheck()
        page.click("#share-file-save")
        wait()
        c.check("unticked, it is not kept", field("keep_recording") == "false")
        held.pop().fulfill(status=422, json={"detail": "No speech detected in audio"})
        wait()
        c.check(f"a failure gives its reason: {toast()}", "No speech" in toast())
        c.check("  ...and an uploaded file is not offered again", not box.is_visible())

        # Record
        record.dispatch_event("click")
        wait(1500)
        c.check(f"it counts while it records: {status()}", "Recording..." in status())
        c.check("nothing can be uploaded while it records", upload_off())
        record.dispatch_event("click")
        listed()
        c.check("a recording just made opens the box", box.is_visible())
        c.check("  ...with its length", "Recorded 0:01" in page.inner_text("#share-file-name"))
        c.check("  ...and the count is gone", status() == "")
        c.check("  ...with a player", player.is_visible())
        page.wait_for_function("document.getElementById('share-file-player').readyState > 0")
        c.check("  ...that holds the recording", True)
        c.check("  ...Keep recording starts ticked", keep.is_checked())
        page.go_back()
        wait()
        c.check("Back doesn't lose it", box.is_visible() and page.url.endswith("/notes"))
        model.select_option("small")
        page.click("#share-file-save")
        wait()
        title = field("title") or ""
        named = re.fullmatch(r"Recording \d{1,2} \w+ \d{4}, \d\d:\d\d", title)
        c.check(f"it is named by when it was made: {title}", bool(named))
        c.check("its file type is one the server takes", '.webm"' in sent[-1])
        c.check("  ...with the chosen model, kept", field("model") == "small")
        held.pop().fulfill(status=422, json={"detail": "No speech detected in audio"})
        wait()
        c.check("after a failure it is still here", box.is_visible() and player.is_visible())
        page.wait_for_function("document.getElementById('share-file-player').readyState > 0")
        c.check("  ...and still plays", True)
        page.click("#share-file-save")
        wait()
        c.check("  ...and is sent again under the same name", field("title") == title)
        answer()
        c.check("once saved the box stays closed", not box.is_visible())
        c.check("  ...and the player let go of it", player.get_attribute("src") is None)

        make()
        record.focus()
        page.keyboard.press("Space")
        wait(1300)
        c.check("a key can't start another behind the box", status() == "" and box.is_visible())
        page.click("#share-file-cancel")
        before = len(sent)
        c.check("Discard closes the box and sends nothing", not box.is_visible())
        page.go_back()
        wait()
        c.check("  ...and Back works again", not page.url.endswith("/notes"))
        page.goto(base + "/notes")
        wait(800)

        make()
        page.check("input[name=share-file-mode][value=attach]")
        page.fill("#share-file-search", "Plaque")
        page.locator("#share-file-results > *", has_text="Plaque photo").first.click()
        page.click("#share-file-save")
        wait()
        c.check("it can go under an item", field("parent_id") == str(plaque))
        answer(parent=plaque)
        c.check(f"  ...and says so: {toast()}", "attached" in toast() and not box.is_visible())
        c.check("  ...sent once", len(sent) == before + 1)

        # A recording made while an uploaded one is still being saved under an item
        page.set_input_files("#audio-file-input", JOURNAL)
        listed()
        page.check("input[name=share-file-mode][value=attach]")
        page.fill("#share-file-search", "Plaque")
        page.locator("#share-file-results > *", has_text="Plaque photo").first.click()
        page.click("#share-file-save")
        wait()
        page.go_back()  # closes the box; the save goes on
        wait()
        make()
        answer(parent=plaque)
        c.check("an earlier save ending doesn't close the box", box.is_visible())
        c.check("  ...and the recording can then be saved", page.is_enabled("#share-file-save"))
        page.click("#share-file-cancel")

        # The microphone goes away, or takes a while to be allowed
        record.dispatch_event("click")
        wait(1300)
        page.evaluate("window.__recorders.at(-1).stop()")
        listed()
        c.check("a recorder that stops by itself opens the box", box.is_visible())
        c.check("  ...and nothing is being made", record.inner_text() == "Record")
        page.click("#share-file-cancel")
        page.evaluate("window.__slow = 1200")
        record.dispatch_event("click")
        wait(300)
        c.check("while the microphone is asked for, both are off", record.is_disabled())
        c.check("  ...Upload File too", upload_off())
        wait(1500)
        c.check("  ...then it records", "Recording..." in status() and record.is_enabled())

        # Leaving the Notes page: an item's "+ Add" form can stop it, and it is still a new note
        page.evaluate("window.__slow = 0")
        mic = page.locator('[data-action="record-note"]')
        note = page.locator("#note-text")

        def go(path: str) -> None:
            page.evaluate("p => import('/js/router.js').then(m => m.navigate(p))", path)
            wait(1200)

        def open_form() -> None:
            page.click("text=+ Add")
            page.click('[data-action="show-note-form"]')

        go(f"/items/{plaque}")
        open_form()
        c.check("an item's form shows what is being made", mic.text_content() == "Stop")
        mic.dispatch_event("click")
        listed()
        c.check("ended from an item, it is not still being made", not upload_off())
        c.check("  ...and it still asks where to go", page.is_visible("#share-file-mode-section"))
        page.click("#share-file-cancel")

        # Made from an item's "+ Add" form
        note.fill("half a note")
        mic.dispatch_event("click")
        wait(1500)
        c.check("it counts in the form", "Recording..." in page.inner_text("#note-record-status"))
        mic.dispatch_event("click")
        listed()
        c.check("made from an item, it opens the box", box.is_visible() and player.is_visible())
        under = page.inner_text("#share-file-under")
        c.check(f"  ...which names the item: {under}", under == "Goes under: Plaque photo")
        c.check("  ...and doesn't ask", not page.is_visible("#share-file-mode-section"))
        model.select_option("small")
        page.click("#share-file-save")
        wait()
        c.check("it goes under that item", field("parent_id") == str(plaque))
        c.check("  ...with the model, kept", field("model") == "small")
        c.check("  ...and kept", field("keep_recording") == "true")
        held.pop().fulfill(status=422, json={"detail": "No speech detected in audio"})
        wait()
        c.check("after a failure it is still here", box.is_visible() and player.is_visible())
        page.click("#share-file-save")
        wait()
        part = {"source_type": "voice", "source_id": "r1", "title": "Recording A", "content": "x"}
        made = call(base, "POST", "/api/items", {**part, "parent_id": plaque})["id"]
        reply = {"title": "Recording A", "text": "x", "parent_id": plaque, "item_id": made}
        held.pop().fulfill(status=201, json=reply)
        wait(1000)
        parts = page.locator("#children-list")
        c.check("saved, it is among the parts", "Recording A" in parts.inner_text())
        c.check("  ...and counted", "(1)" in page.inner_text("#parts-title"))
        c.check("  ...and a half-typed note is kept", note.input_value() == "half a note")
        page.click('[data-action="save-note"]')
        wait(1000)
        c.check("a typed note is saved as before", "half a note" in parts.inner_text())
        c.check("  ...and the form closes", not note.is_visible())

        # An item known only by its address is named by it, as its page is
        go(f"/items/{stub}")
        open_form()
        mic.dispatch_event("click")
        wait(1300)
        mic.dispatch_event("click")
        listed()
        under = page.inner_text("#share-file-under")
        c.check(f"with no title, the box gives the address: {under}", "example.org/post" in under)
        page.click("#share-file-cancel")
        go(f"/items/{plaque}")

        # Cancel, and leaving the item meanwhile
        open_form()
        before = len(sent)
        mic.dispatch_event("click")
        wait(1300)
        page.click('[data-action="cancel-note"]')
        wait()
        c.check("Cancel in the form saves nothing", not box.is_visible() and len(sent) == before)
        c.check("  ...and ends it", record.text_content() == "Record" and not note.is_visible())
        live = "window.__recorders.at(-1).stream.getTracks().some(t => t.readyState === 'live')"
        c.check("  ...and lets go of the microphone", not page.evaluate(live))
        open_form()
        mic.dispatch_event("click")
        wait(800)
        note.fill("typed while recording")
        page.click('[data-action="save-note"]')
        wait(1000)
        c.check("a note saved meanwhile leaves Stop there", mic.is_visible())
        go("/notes")
        c.check("on the Notes page it is still being made", record.inner_text() == "Stop")
        go(f"/items/{plaque}")
        c.check("back on the item, the form shows it", mic.is_visible())
        c.check("  ...with Stop", mic.text_content() == "Stop")
        go("/notes")
        record.dispatch_event("click")
        listed()
        under = page.inner_text("#share-file-under")
        c.check("stopped on the Notes page it still names its item", "Plaque photo" in under)
        page.click("#share-file-cancel")
        page.set_input_files("#audio-file-input", JOURNAL)
        listed()
        c.check("the next one asks again", page.is_visible("#share-file-mode-section"))
        c.check("  ...and names no item", not page.is_visible("#share-file-under"))
        page.click("#share-file-cancel")

        # Leaving LeStash: the browser asks first, only while a recording isn't saved
        asked: list[str] = []
        page.on("dialog", lambda d: (asked.append(d.type), d.dismiss()))
        page.goto(base + "/notes")
        wait(800)
        c.check("leaving with nothing unsaved asks nothing", not asked)
        record.click()
        wait(1300)
        page.evaluate("toggleRecording(); toggleRecording()")
        listed()
        wait(300)
        c.check("a second press of Stop starts nothing", record.inner_text() == "Record")
        page.mouse.click(5, 5)  # the browser asks only about a page that has been used
        page.evaluate("setTimeout(() => location.reload())")
        wait(800)
        c.check(f"leaving with one unsaved asks first: {asked}", asked == ["beforeunload"])
        c.check("  ...and staying keeps it", box.is_visible() and player.is_visible())
        page.click("#share-file-save")
        wait()
        page.evaluate("setTimeout(() => location.reload())")
        wait(800)
        c.check("while it is being saved, leaving still asks", len(asked) == 2)
        held.pop().fulfill(status=422, json={"detail": "No speech detected in audio"})
        wait()
        page.evaluate("setTimeout(() => location.reload())")
        wait(800)
        c.check("  ...and after a failure", len(asked) == 3 and box.is_visible())
        page.click("#share-file-save")
        wait()
        answer()
        page.evaluate("setTimeout(() => location.reload())")
        wait(1200)
        c.check("once saved, leaving asks nothing", len(asked) == 3)

        c.check(f"no page errors{'' if not errors else f': {errors}'}", not errors)
        browser.close()
    return c.failed


def main() -> None:
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="lestash-web-recording-check-") as home:
        server = start_server(home, port)
        try:
            failed = run(f"http://127.0.0.1:{port}")
        finally:
            server.terminate()
            server.wait(timeout=10)
    print()
    print("all passed" if not failed else f"{len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
