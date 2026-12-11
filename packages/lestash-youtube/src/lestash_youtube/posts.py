"""A shared YouTube community post becomes a YouTube post item (#489).

The YouTube Data API has no endpoint for community posts, so the post's public page is
read: it embeds the post as ``ytInitialData``, whose ``backstagePostRenderer`` holds its
text, channel and images. No sign-in is needed.

A share of a ``youtube.com/post/…`` link is turned into the post's item in place: the
post's text as content, its channel as author, its images as the item's files, and the
share's title, note, time and place kept. If the post's item is already held, the share
is merged into it. The text in the images is read once by Claude vision and written
under the post's text, so search finds it.

Slow work (the page, the images, the vision calls) runs with no write open; each write
is one short ``write_transaction`` (#401). If the page can't be read, the share stays as
it was (B-5).
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import sqlite3
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast

from lestash.core.config import Config
from lestash.core.database import (
    add_item_media,
    dump_metadata,
    get_connection,
    mark_recent_history,
    max_history_id,
    save_media_file,
    write_transaction,
)

logger = logging.getLogger(__name__)

SOURCE_TYPE = "youtube"
POST_PREFIX = "post:"
POST_URL = "https://www.youtube.com/post/"
CHANNEL_URL = "https://www.youtube.com/channel/"
# Who stored an image: a post's own images, as told from pictures added by hand
IMAGE_ORIGIN = "youtube-post"
# Where the text read from the images starts in the item's content. Above it is the
# post's text; the item page shows what is below it folded, from the metadata.
IMAGE_TEXT_MARKER = "<!-- text in the images -->"
# Bump to read every post's images again, such as after a better prompt
IMAGE_TEXT_VERSION = 1
IMAGE_TEXT_PROMPT = (
    "Transcribe all the text in this image, in reading order, keeping line breaks. "
    "Return only the text, with no preamble, quotes, or commentary. "
    "If the image has no text, return the single word NONE."
)
IMAGE_LIMIT = 20 * 1024 * 1024  # bytes; a post's image is a few hundred KB
PAGE_LIMIT = 8 * 1024 * 1024  # bytes; a post's page is about 1 MB
TIMEOUT_S = 30
# YouTube serves its full page, with ytInitialData, to a browser; consent cookies keep
# a European request off the consent page
BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36"
)
_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept-Language": "en-GB,en;q=0.9",
    "Cookie": "CONSENT=YES+; SOCS=CAI",
}

_POST_ADDRESS = re.compile(
    r"^https?://(?:www\.|m\.)?youtube\.com/post/([A-Za-z0-9_-]{10,})/?(?:[?#].*)?$",
    re.IGNORECASE,
)
_INITIAL_DATA = re.compile(r"ytInitialData\"?\]?\s*=\s*")
_IMAGE_TYPES = (
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG", "image/png", ".png"),
    (b"GIF8", "image/gif", ".gif"),
)

ImageTextStatus = Literal["read", "held", "none", "unavailable"]
_ImageMime = Literal["image/jpeg", "image/png", "image/gif", "image/webp"]


class PostUnavailable(Exception):
    """The post's page couldn't be fetched, or holds no post."""


@dataclass(frozen=True)
class Post:
    post_id: str
    text: str
    channel_name: str | None
    channel_id: str | None
    image_urls: tuple[str, ...]

    @property
    def url(self) -> str:
        return POST_URL + self.post_id

    @property
    def channel_url(self) -> str | None:
        return CHANNEL_URL + self.channel_id if self.channel_id else None


@dataclass(frozen=True)
class Share:
    """A share of a post's link not yet turned into the post's item."""

    item_id: int
    post_id: str
    title: str | None


@dataclass(frozen=True)
class Outcome:
    item_id: int | None  # the post's item; None if the post couldn't be fetched
    images: int = 0  # images stored now
    image_text: ImageTextStatus | None = None
    message: str | None = None


# --- Reading the post's page ----------------------------------------------------------


def post_id_from_url(url: str | None) -> str | None:
    """The post's id from a ``youtube.com/post/<id>`` address, tracking left off."""
    match = _POST_ADDRESS.match((url or "").strip())
    return match.group(1) if match else None


def _initial_data(html: str) -> Any:
    for match in _INITIAL_DATA.finditer(html):
        start = html.find("{", match.end())
        if start < 0 or start - match.end() > 2:
            continue
        try:
            data, _ = json.JSONDecoder().raw_decode(html, start)
        except ValueError:
            continue
        return data
    return None


def _renderers(value: Any) -> Iterator[dict[str, Any]]:
    """Every backstagePostRenderer in the page's data, depth first."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "backstagePostRenderer" and isinstance(child, dict):
                yield child
            yield from _renderers(child)
    elif isinstance(value, list):
        for child in value:
            yield from _renderers(child)


def _runs_text(value: Any) -> str:
    """A YouTube text: its runs joined (a link keeps its text), or its simpleText."""
    if not isinstance(value, dict):
        return ""
    if isinstance(value.get("simpleText"), str):
        return value["simpleText"]
    runs = value.get("runs")
    if not isinstance(runs, list):
        return ""
    return "".join(
        r["text"] for r in runs if isinstance(r, dict) and isinstance(r.get("text"), str)
    )


def _largest(image: Any) -> str | None:
    """The largest thumbnail of a backstageImageRenderer's image."""
    thumbs = image.get("thumbnails") if isinstance(image, dict) else None
    if not isinstance(thumbs, list):
        return None
    sized = [
        (int(t.get("width") or 0) * int(t.get("height") or 0), n, t["url"])
        for n, t in enumerate(thumbs)
        if isinstance(t, dict) and isinstance(t.get("url"), str)
    ]
    if not sized:
        return None
    url = max(sized)[2]
    return "https:" + url if url.startswith("//") else url


def _images(attachment: Any) -> tuple[str, ...]:
    if not isinstance(attachment, dict):
        return ()
    renderers: list[Any] = []
    multi = attachment.get("postMultiImageRenderer")
    if isinstance(multi, dict) and isinstance(multi.get("images"), list):
        renderers = [
            i.get("backstageImageRenderer") for i in multi["images"] if isinstance(i, dict)
        ]
    elif isinstance(attachment.get("backstageImageRenderer"), dict):
        renderers = [attachment["backstageImageRenderer"]]
    urls = (_largest(r.get("image")) for r in renderers if isinstance(r, dict))
    return tuple(u for u in urls if u)


def parse_post(html: str, post_id: str) -> Post | None:
    """The post in a post page's ``ytInitialData``; None if the page holds none."""
    data = _initial_data(html)
    renderers = list(_renderers(data))
    found = next((r for r in renderers if r.get("postId") == post_id), None)
    if found is None:
        return None
    endpoint = found.get("authorEndpoint")
    browse = endpoint.get("browseEndpoint") if isinstance(endpoint, dict) else None
    channel_id = browse.get("browseId") if isinstance(browse, dict) else None
    name = _runs_text(found.get("authorText")).strip()
    return Post(
        post_id=post_id,
        text=_runs_text(found.get("contentText")).strip(),
        channel_name=name or None,
        channel_id=channel_id if isinstance(channel_id, str) and channel_id else None,
        image_urls=_images(found.get("backstageAttachment")),
    )


def _get(url: str, limit: int) -> bytes:
    request = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
        data: bytes = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{url} is larger than {limit // (1024 * 1024)} MB")
    return data


def fetch_page(post_id: str) -> str:
    return _get(POST_URL + post_id, PAGE_LIMIT).decode("utf-8", errors="replace")


def fetch_post(post_id: str, *, get_page: Callable[[str], str] | None = None) -> Post:
    """The post, from its public page. Raises PostUnavailable if it can't be read."""
    try:
        html = (get_page or fetch_page)(post_id)
    except Exception as e:
        raise PostUnavailable(f"the post's page could not be fetched: {e}") from e
    post = parse_post(html, post_id)
    if post is None:
        raise PostUnavailable("the post's page holds no post")
    return post


def download_image(url: str) -> bytes:
    return _get(url, IMAGE_LIMIT)


def image_type(data: bytes) -> tuple[str, str] | None:
    """(MIME type, extension) of an image Claude can read; None for anything else."""
    for magic, mime, ext in _IMAGE_TYPES:
        if data.startswith(magic):
            return mime, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


# --- The post's item ------------------------------------------------------------------


def _metadata(raw: str | None) -> dict[str, Any]:
    try:
        meta = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return meta if isinstance(meta, dict) else {}


def post_title(text: str) -> str | None:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if not first:
        return None
    return first[:100] + ("…" if len(first) > 100 else "")


def _content(post_text: str, notes: str | None) -> str:
    """The post's text, after your note as a share shows it."""
    if notes and notes.strip():
        return f"{notes.strip()}\n\n---\n\n{post_text}" if post_text else notes.strip()
    return post_text


def _post_metadata(post: Post) -> dict[str, Any]:
    fields = {
        "source_subtype": "post",
        "post_id": post.post_id,
        "channel_title": post.channel_name,
        "channel_id": post.channel_id,
        "channel_url": post.channel_url,
        "post_images": list(post.image_urls),
        "post_fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return {k: v for k, v in fields.items() if v is not None}


def _add_text(meta: dict[str, Any], key: str, text: Any) -> None:
    """Keep ``text`` under ``key``, after the text already there, unless that already
    holds it as whole paragraphs: a share of the same note again adds nothing."""
    if not isinstance(text, str) or not text.strip():
        return
    held = meta.get(key)
    if isinstance(held, str) and held.strip():
        if f"\n\n{text.strip()}\n\n" not in f"\n\n{held.strip()}\n\n":
            meta[key] = f"{held}\n\n{text.strip()}"
    else:
        meta[key] = text.strip()


def shares_of_posts(conn: sqlite3.Connection) -> list[Share]:
    """Shares of a post's link not yet turned into the post's item (B-6)."""
    rows = conn.execute(
        "SELECT id, url, title FROM items WHERE source_type = 'share' "
        "AND url LIKE '%youtube.com/post/%' ORDER BY id"
    ).fetchall()
    return [
        Share(r[0], post_id, r[2]) for r in rows if (post_id := post_id_from_url(r[1])) is not None
    ]


def _held_post(conn: sqlite3.Connection, post_id: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM items WHERE source_type = ? AND source_id = ? AND held = 1",
        (SOURCE_TYPE, POST_PREFIX + post_id),
    ).fetchone()
    return row[0] if row else None


def make_post_item(conn: sqlite3.Connection, share_id: int, post: Post) -> int | None:
    """Turn a share of the post's link into the post's item; returns that item's id.

    The share keeps its id, title, note, time and place, and becomes ``youtube`` /
    ``post:<id>`` with the post's text and channel. If the post's item is already held,
    the share is merged into it instead. A stub for the post, made by a comment on it,
    is merged in. None if the share is gone or is no longer a share. Commits.
    """
    from lestash.core.stubs import merge_item
    from lestash.importers.youtube_comments import merge_post_stub

    with write_transaction(conn):
        row = conn.execute(
            "SELECT source_type, title, metadata FROM items WHERE id = ?", (share_id,)
        ).fetchone()
        if row is None or row[0] != "share":
            return None
        share_title, share_meta = row[1], _metadata(row[2])
        notes = share_meta.get("notes") if isinstance(share_meta.get("notes"), str) else None
        title = share_title or post_title(post.text)
        pre_max = max_history_id(conn)
        held = _held_post(conn, post.post_id)
        if held is None:
            meta = {**share_meta, **_post_metadata(post), "source": "share"}
            conn.execute(
                "UPDATE items SET source_type = ?, source_id = ?, url = ?, title = ?, "
                "content = ?, author = ?, metadata = ? WHERE id = ?",
                (
                    SOURCE_TYPE,
                    POST_PREFIX + post.post_id,
                    post.url,
                    title,
                    _content(post.text, notes),
                    post.channel_name,
                    dump_metadata(meta),
                    share_id,
                ),
            )
            item_id = share_id
        else:
            # Viewed before, from Takeout, or shared before: the share joins that item
            held_title, held_content, held_raw = conn.execute(
                "SELECT title, content, metadata FROM items WHERE id = ?", (held,)
            ).fetchone()
            held_meta = _metadata(held_raw)
            # The held item keeps its title and notes; the share's are added to them,
            # as a paper already held keeps a new share's (lestash_arxiv.share)
            meta = {**held_meta, **_post_metadata(post)}
            for key, text in (
                ("notes", notes),
                ("shared_text", share_meta.get("shared_text")),
                ("shared_title", share_title if held_title else None),
            ):
                _add_text(meta, key, text)
            kept_notes = meta.get("notes") if isinstance(meta.get("notes"), str) else None
            content = _content(post.text, kept_notes)
            # Text already read from its images stays under the new text, for search
            if IMAGE_TEXT_MARKER in (held_content or ""):
                section = held_content.split(IMAGE_TEXT_MARKER, 1)[1].strip()
                content = f"{content}\n\n{IMAGE_TEXT_MARKER}\n\n{section}"
            conn.execute(
                "UPDATE items SET title = ?, content = ?, author = ?, metadata = ? WHERE id = ?",
                (held_title or title, content, post.channel_name, dump_metadata(meta), held),
            )
            merge_item(conn, share_id, held)
            item_id = held
        merge_post_stub(conn, POST_PREFIX + post.post_id, item_id)
        mark_recent_history(conn, pre_max, "enricher", item_ids=[item_id])
    return item_id


def attach_images(
    item_id: int,
    post: Post,
    *,
    config: Config,
    download: Callable[[str], bytes] | None = None,
) -> int:
    """Store the post's images as the item's files, in order; returns how many were
    stored now. An image already stored isn't fetched again; one that fails is logged
    and skipped, so a later run fetches it."""
    with get_connection(config) as conn:
        held = {
            r[0]
            for r in conn.execute(
                "SELECT url FROM item_media WHERE item_id = ? AND source_origin = ?",
                (item_id, IMAGE_ORIGIN),
            )
        }
    download = download or download_image
    saved: list[tuple[int, str, str, str]] = []
    for position, url in enumerate(post.image_urls):
        if url in held:
            continue
        try:
            data = download(url)
        except Exception as e:
            logger.warning(
                "Item %d: image %d of the post not fetched: %s", item_id, position + 1, e
            )
            continue
        kind = image_type(data)
        if kind is None:
            logger.warning("Item %d: image %d of the post is not an image", item_id, position + 1)
            continue
        mime, ext = kind
        local_path = save_media_file(item_id, data, f"image{ext}", config)
        saved.append((position, url, local_path, mime))
    if not saved:
        return 0
    from lestash.core.blobs import adopt_media

    with get_connection(config) as conn:
        with write_transaction(conn):
            ids = [
                add_item_media(
                    conn,
                    item_id,
                    media_type="image",
                    url=url,
                    local_path=local_path,
                    mime_type=mime,
                    alt_text=f"Image {position + 1} of the post",
                    position=position,
                    source_origin=IMAGE_ORIGIN,
                    _commit=False,
                )
                for position, url, local_path, mime in saved
            ]
        try:
            adopt_media(conn, config, ids=ids)  # into the file store, as an upload is
        except sqlite3.Error as e:
            # Stored in the media folder; the next sync or `lestash media adopt` moves it
            logger.warning("Item %d: post images not yet in the file store: %s", item_id, e)
    return len(saved)


def posts_missing_images(conn: sqlite3.Connection) -> list[tuple[int, Post]]:
    """Post items made from a share with an image not stored, such as one whose
    download failed: the item and its post, as its metadata recorded it."""
    rows = conn.execute(
        "SELECT id, metadata FROM items WHERE source_type = ? AND source_id GLOB 'post:*' "
        "AND metadata LIKE '%post_images%' ORDER BY id",
        (SOURCE_TYPE,),
    ).fetchall()
    out = []
    for item_id, raw in rows:
        meta = _metadata(raw)
        urls = meta.get("post_images")
        if not isinstance(urls, list) or not urls:
            continue
        held = {
            r[0]
            for r in conn.execute(
                "SELECT url FROM item_media WHERE item_id = ? AND source_origin = ?",
                (item_id, IMAGE_ORIGIN),
            )
        }
        if any(u not in held for u in urls):
            post = Post(
                post_id=str(meta.get("post_id") or ""),
                text="",
                channel_name=None,
                channel_id=None,
                image_urls=tuple(str(u) for u in urls),
            )
            out.append((item_id, post))
    return out


# --- Text in the images ---------------------------------------------------------------


class TextUnavailable(Exception):
    """Images can't be read here: no API key, or no SDK."""


def transcribe_image(data: bytes, mime_type: str) -> str:
    """The text in one image, by Claude vision; "" if it has none. As the PDF
    handwriting OCR does it (core/pdf_enrich/ocr.py): its model, its key."""
    from lestash.core.pdf_enrich.ocr import ANTHROPIC_MODEL

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise TextUnavailable("ANTHROPIC_API_KEY is not set")
    try:
        import anthropic
    except ImportError as e:
        raise TextUnavailable(f"anthropic SDK not installed: {e}") from e

    from anthropic.types import ImageBlockParam

    image: ImageBlockParam = {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": cast(_ImageMime, mime_type),
            "data": base64.standard_b64encode(data).decode("ascii"),
        },
    }
    client = anthropic.Anthropic()
    message = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=2048,
        messages=[
            {"role": "user", "content": [image, {"type": "text", "text": IMAGE_TEXT_PROMPT}]}
        ],
    )
    text = "".join(
        getattr(block, "text", "")
        for block in message.content
        if getattr(block, "type", None) == "text"
    ).strip()
    return "" if text == "NONE" else text


def _post_images(conn: sqlite3.Connection, item_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, position, local_path, sha256, mime_type FROM item_media "
        "WHERE item_id = ? AND source_origin = ? AND media_type = 'image' "
        "ORDER BY position, id",
        (item_id, IMAGE_ORIGIN),
    ).fetchall()
    return [
        {"id": r[0], "position": r[1], "local_path": r[2], "sha256": r[3], "mime_type": r[4]}
        for r in rows
    ]


def _read(meta: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    """The images already read at this version, by media id."""
    entries = meta.get("image_text")
    if not isinstance(entries, list):
        return {}
    return {
        e["media_id"]: e
        for e in entries
        if isinstance(e, dict)
        and isinstance(e.get("media_id"), int)
        and e.get("version") == IMAGE_TEXT_VERSION
    }


def image_text_section(entries: list[dict[str, Any]]) -> str:
    """The text in the images as the content holds it, for search: "Image n: …"."""
    lines = [f"Image {e['image']}: {e['text']}" for e in entries if e.get("text")]
    return "\n\n".join(lines)


def posts_with_unread_images(conn: sqlite3.Connection) -> list[int]:
    """Post items with an image whose text isn't read at this version."""
    rows = conn.execute(
        "SELECT DISTINCT i.id, i.metadata FROM items i JOIN item_media m ON m.item_id = i.id "
        "WHERE m.source_origin = ? AND m.media_type = 'image' ORDER BY i.id",
        (IMAGE_ORIGIN,),
    ).fetchall()
    out = []
    for item_id, raw in rows:
        done = _read(_metadata(raw))
        if any(img["id"] not in done for img in _post_images(conn, item_id)):
            out.append(item_id)
    return out


def read_image_text(
    item_id: int,
    *,
    config: Config,
    transcribe: Callable[[bytes, str], str] | None = None,
) -> ImageTextStatus:
    """Read the text in each of the item's post images once, and keep it (B-3).

    Each image is one vision call. An image read at this version isn't sent again, so a
    re-run doesn't spend again. The text is kept in ``metadata.image_text``, and under
    the post's text in the content, after ``IMAGE_TEXT_MARKER``, so search finds it.
    Returns ``unavailable`` without writing if images can't be read here.
    """
    from lestash.core.blobs import media_file

    transcribe = transcribe or transcribe_image
    with get_connection(config) as conn:
        row = conn.execute("SELECT metadata FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return "none"
        images = _post_images(conn, item_id)
        done = _read(_metadata(row[0]))
    if not images:
        return "none"
    todo = [img for img in images if img["id"] not in done]
    if not todo:
        return "held"

    read: dict[int, str] = {}
    for img in todo:
        path = media_file(img, config)
        if path is None:
            logger.warning("Item %d: image %d is missing on disk", item_id, img["position"] + 1)
            continue
        data = path.read_bytes()
        kind = image_type(data)
        if kind is None:
            continue
        try:
            read[img["id"]] = transcribe(data, kind[0])
        except TextUnavailable as e:
            logger.info("Item %d: text in the images not read: %s", item_id, e)
            if not read:
                return "unavailable"
            break
        except Exception:
            logger.exception("Item %d: image %d could not be read", item_id, img["position"] + 1)
    if not read:
        return "unavailable"

    now = datetime.now(UTC).isoformat(timespec="seconds")
    with get_connection(config) as conn, write_transaction(conn):
        row = conn.execute(
            "SELECT content, metadata FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return "none"
        meta = _metadata(row[1])
        done = _read(meta)
        for media_id, text in read.items():
            done[media_id] = {"media_id": media_id, "text": text, "version": IMAGE_TEXT_VERSION}
        position = {img["id"]: img["position"] for img in _post_images(conn, item_id)}
        entries = sorted(
            (
                {**e, "image": position[media_id] + 1}
                for media_id, e in done.items()
                if media_id in position
            ),
            key=lambda e: e["image"],
        )
        meta["image_text"] = entries
        meta["image_text_read_at"] = now
        body = (row[0] or "").split(IMAGE_TEXT_MARKER)[0].rstrip()
        section = image_text_section(entries)
        content = f"{body}\n\n{IMAGE_TEXT_MARKER}\n\n{section}" if section else body
        pre_max = max_history_id(conn)
        conn.execute(
            "UPDATE items SET content = ?, metadata = ? WHERE id = ?",
            (content, dump_metadata(meta), item_id),
        )
        mark_recent_history(conn, pre_max, "enricher", item_ids=[item_id])
    return "read"


# --- All of it, for one share ---------------------------------------------------------


def _link_agents(config: Config) -> None:
    """Record the post's channel as its author: a Person, as other channels are."""
    from lestash.core.agents import link_agents

    with get_connection(config) as conn:
        try:
            link_agents(conn)
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception("Recording agents failed after a post was fetched")


def enrich_share(
    share_id: int,
    *,
    config: Config,
    get_page: Callable[[str], str] | None = None,
    download: Callable[[str], bytes] | None = None,
    transcribe: Callable[[bytes, str], str] | None = None,
) -> Outcome:
    """Turn a share of a post's link into the post's item: fetch the post, make the
    item, store its images, record its channel and read the text in its images.

    If the post can't be fetched the share stays as it was, and the reason is logged
    and returned (B-5).
    """
    with get_connection(config) as conn:
        row = conn.execute(
            "SELECT source_type, url FROM items WHERE id = ?", (share_id,)
        ).fetchone()
    post_id = post_id_from_url(row[1]) if row and row[0] == "share" else None
    if post_id is None:
        return Outcome(None, message="not a share of a YouTube post")
    try:
        post = fetch_post(post_id, get_page=get_page)
    except PostUnavailable as e:
        logger.warning("Share %d of YouTube post %s kept as a link: %s", share_id, post_id, e)
        return Outcome(None, message=str(e))
    with get_connection(config) as conn:
        item_id = make_post_item(conn, share_id, post)
    if item_id is None:
        return Outcome(None, message="the share is gone")
    images = attach_images(item_id, post, config=config, download=download)
    _link_agents(config)
    status = read_image_text(item_id, config=config, transcribe=transcribe)
    return Outcome(item_id, images=images, image_text=status)
