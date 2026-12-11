"""Check how an item page shows a shared YouTube post's images and their text (#489).

B-4 of docs/behaviours/youtube-post-shares.md: an item with four or more images shows
them as a grid of square previews, each opening the image full size; an item with
fewer looks as before. The text read from the images is folded under them, closed,
and the post's text above doesn't repeat it.

It starts a test server on a free port, with HOME in a new temporary folder, seeds two
posts through the API, one with ten images and one with three, then drives Chromium.
Nothing touches the live database.

    uv run --with playwright==1.47.0 python scripts/check_post_grid.py

Exits 1 if any check fails. ``seed_post`` is also used to take screenshots of the page.
"""

from __future__ import annotations

import io
import sys
import tempfile
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_redraws import Checks, call, free_port, settle, start_server  # noqa: E402

MARKER = "<!-- text in the images -->"  # lestash_youtube.posts.IMAGE_TEXT_MARKER
POST_TEXT = (
    "Save this post before you forget! Which repo are you trying first?\n\n"
    "Share this with a friend who loves discovering cool tech!\n\n"
    "#GitHub #OpenSource #Tools"
)
REPOS = [
    ("8 GitHub repos so good they feel illegal", "#e8e2d0"),
    ("Bitwarden. Securely store and manage your passwords and passkeys.", "#f4efe3"),
    ("Plausible Analytics. Simple, privacy-friendly web analytics.", "#f4efe3"),
    ("Diagram Design. Create clean, readable diagrams from text.", "#f4efe3"),
    ("Humanizer. Rewrite text so it reads naturally.", "#f4efe3"),
    ("Ollama. Run open models on your own machine.", "#f4efe3"),
    ("OpenMontage Studio. Edit video in the browser.", "#f4efe3"),
    ("Chatterbox. Open-source text to speech.", "#f4efe3"),
    ("Paperclip. Manage and search your papers.", "#f4efe3"),
    ("Want to stay ahead in AI? Follow for more.", "#e8e2d0"),
]


def test_image(n: int, words: str, colour: str) -> bytes:
    """A made-up post image: a coloured card with a heading and its words."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (640, 640), colour)
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 40, 600, 600), outline="#2f6f5e", width=6)
    draw.text((70, 80), f"TEST CARD {n}", fill="#2f6f5e")
    y = 140
    for i in range(0, len(words), 34):
        draw.text((70, y), words[i : i + 34], fill="#1d1f22")
        y += 24
    draw.rectangle((70, 380, 570, 560), fill="#1d2b36")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def upload(base: str, item_id: int, data: bytes, name: str) -> dict:
    boundary = uuid.uuid4().hex
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    req = urllib.request.Request(
        f"{base}/api/items/{item_id}/media",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req) as r:
        import json

        return json.loads(r.read())


def seed_post(base: str, images: int, key: str = "grid") -> int:
    """A YouTube post made from a share, with ``images`` images and their text."""
    repos = REPOS[:images]
    texts = [
        {"image": n + 1, "media_id": 0, "text": words, "version": 1}
        for n, (words, _) in enumerate(repos)
    ]
    section = "\n\n".join(f"Image {e['image']}: {e['text']}" for e in texts)
    item = call(
        base,
        "POST",
        "/api/items",
        {
            "source_type": "youtube",
            "source_id": f"post:UgkxCheck{key}",
            "url": f"https://www.youtube.com/post/UgkxCheck{key}",
            "title": "Interesting GitHub repos",
            "content": f"{POST_TEXT}\n\n{MARKER}\n\n{section}",
            "author": "Test Channel",
            "created_at": datetime(2026, 12, 11, 9, 30, tzinfo=UTC).isoformat(),
            "metadata": {
                "source_subtype": "post",
                "source": "share",
                "post_id": f"UgkxCheck{key}",
                "channel_title": "Test Channel",
                "channel_id": "UCcheckchannel000000000a",
                "channel_url": "https://www.youtube.com/channel/UCcheckchannel000000000a",
                "image_text": texts,
                "image_text_read_at": "2026-12-11T09:31:00+00:00",
            },
        },
    )
    for n, (words, colour) in enumerate(repos):
        upload(base, item["id"], test_image(n + 1, words, colour), f"image{n + 1}.jpg")
    return int(item["id"])


def run(base: str, grid_id: int, few_id: int) -> list[str]:
    c = Checks()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (400, 1200):
            page = browser.new_page(viewport={"width": width, "height": 2000})
            errors: list[str] = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.goto(f"{base}/items/{grid_id}")
            page.wait_for_selector(".item-media-gallery img")
            settle(page)
            gallery = page.locator(".item-media-gallery")
            c.check(
                f"{width}px: ten images show as a grid",
                "grid" in (gallery.get_attribute("class") or ""),
            )
            c.check(
                f"{width}px: each preview opens its image full size",
                page.locator(".item-media-gallery a.grid-image[target=_blank] img").count() == 10,
            )
            box = page.locator(".item-media-gallery img").first.bounding_box()
            c.check(
                f"{width}px: previews are square",
                box is not None and abs(box["width"] - box["height"]) < 2,
            )
            per_row = page.evaluate(
                "() => { const t = [...document.querySelectorAll('.item-media-gallery img')]"
                ".map(i => Math.round(i.getBoundingClientRect().top));"
                " return t.filter(x => x === t[0]).length; }"
            )
            c.check(
                f"{width}px: {per_row} previews a row",
                per_row == 3 if width == 400 else 6 <= per_row <= 7,
            )
            meta = page.locator(".item-view-meta").inner_text()
            c.check(
                f"{width}px: the header says Post · YouTube · Shared",
                meta.startswith("Post · YouTube · Shared "),
            )
            c.check(f"{width}px: the header names the channel", "by Test Channel" in meta)
            details = page.locator("details.image-text")
            c.check(
                f"{width}px: text in the images is closed",
                details.count() == 1 and not details.evaluate("d => d.open"),
            )
            summary = details.locator("summary").inner_text()
            c.check(
                f"{width}px: its summary counts the images and says when",
                summary.startswith("Text in the images (10 images, read "),
            )
            content = page.locator("#item-content-display").inner_text()
            c.check(
                f"{width}px: the post's text doesn't repeat the images' text",
                "Image 1:" not in content
                and "text in the images" not in content
                and "Which repo" in content,
            )
            details.locator("summary").click()
            body = details.locator(".item-view-content").inner_text()
            c.check(
                f"{width}px: one paragraph per image",
                body.count("Image ") == 10 and "Image 2: Bitwarden" in body,
            )
            c.check(
                f"{width}px: no sideways scroll",
                page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"),
            )

            page.goto(f"{base}/items/{few_id}")
            page.wait_for_selector(".item-media-gallery img")
            settle(page)
            c.check(
                f"{width}px: three images stay as before",
                "grid" not in (page.locator(".item-media-gallery").get_attribute("class") or "")
                and page.locator(".item-media-gallery a.grid-image").count() == 0,
            )
            c.check(f"{width}px: no page errors", not errors)
            for e in errors:
                print("   ", e)
            page.close()
        browser.close()
    return c.failed


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="lestash-post-grid-") as home:
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        server = start_server(home, port)
        try:
            failed = run(base, seed_post(base, 10), seed_post(base, 3, key="few"))
        finally:
            server.terminate()
            server.wait()
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
