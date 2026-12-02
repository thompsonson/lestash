"""Check the item picker stays above a phone's keyboard (#466).

On a phone the keyboard covers the lower half of the screen. The intention page's
"Add an item" search must lift itself to the top of the sheet, so its results and
the Add buttons sit in the upper half. The "Add a collection" select must stay
inside the sheet.

It starts a test server in a temporary HOME, seeds through the API, and drives
Chromium as a touch phone (400 x 800). It can't open a real keyboard, so it checks
where things are: everything needed must end above the screen's middle.

    uv run --with playwright==1.47.0 python scripts/check_picker.py

Exits 1 if any check fails.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_redraws import Checks, call, free_port, seed, start_server  # noqa: E402

WIDTH, HEIGHT = 400, 800
ABOVE_KEYBOARD = HEIGHT * 0.55  # a phone keyboard takes about the lower 45%


def run(base: str, ids: dict) -> list[str]:
    checks = Checks()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        phone = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT}, has_touch=True, is_mobile=True
        )
        page = phone.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/intentions")
        page.wait_for_load_state("networkidle")
        page.locator(f"a[href='/intentions/{ids['intention']}']").first.click()
        page.wait_for_timeout(1200)
        checks.check(
            "the intention opens as a sheet",
            page.evaluate("document.body.classList.contains('sheet-open')"),
        )

        search = page.locator("#intention-add-search")
        search.tap()
        page.wait_for_timeout(500)
        search.type("checked", delay=30)
        page.wait_for_timeout(1500)
        box = search.bounding_box()
        results = page.locator("#intention-add-results").bounding_box()
        add = page.locator("#intention-add-landmark").bounding_box()
        checks.check(f"the search box lifts to the top (top {box['y']:.0f})", box["y"] < 150)
        bottom = results["y"] + results["height"]
        checks.check(f"the results end above the keyboard ({bottom:.0f})", bottom <= ABOVE_KEYBOARD)
        add_bottom = add["y"] + add["height"]
        checks.check(
            f"the Add buttons end above it ({add_bottom:.0f})", add_bottom <= ABOVE_KEYBOARD
        )

        page.locator("#intention-add-results .img-attach-result").first.tap()
        page.wait_for_timeout(300)
        checks.check(
            "a result can be picked", "A checked note" in page.inner_text("#intention-add-selected")
        )

        page.wait_for_timeout(500)
        room = page.evaluate("!!document.querySelector('.picker-room')")
        checks.check("the room below goes once the box loses focus", not room)

        select = page.locator("#intention-add-collection").bounding_box()
        sheet = page.locator("#item-view").bounding_box()
        checks.check(
            "the collection select stays inside the sheet",
            select["x"] + select["width"] <= sheet["x"] + sheet["width"],
        )
        checks.check(f"no page errors{'' if not errors else f': {errors}'}", not errors)
        browser.close()
    return checks.failed


def main() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="lestash-picker-check-") as home:
        server = start_server(home, port)
        try:
            ids = seed(base)
            # A long name widens the select; padding notes give the sheet height
            call(
                base, "POST", "/api/collections", {"name": "A collection " + "named at length " * 6}
            )
            for n in range(8):
                call(
                    base,
                    "POST",
                    "/api/items",
                    {
                        "source_type": "check",
                        "source_id": f"pad-{n}",
                        "title": f"Padding {n}",
                        "content": "padding words",
                    },
                )
            failed = run(base, ids)
        finally:
            server.terminate()
            server.wait(timeout=10)
    print()
    print("all passed" if not failed else f"{len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
