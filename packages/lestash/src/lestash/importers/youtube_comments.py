"""Your YouTube comments, from a Google Takeout export's ``comments.csv`` (#478).

See docs/behaviours/youtube-comments.md and its mechanism. One item per comment,
``youtube`` / ``comment:{Comment ID}``, kind ``comment``, your own content:

- Its parent is the video's ``history:{video_id}`` item, made if LeStash doesn't hold the
  video, as a like makes it. A comment on a community post is under the post's
  ``post:{post_id}`` item, or a stub for the post.
- A ``commented`` activity on the video, or the post, at the comment's time.
- A reply links ``in_reply_to`` the comment it directly answers (``Parent comment ID``):
  your own comment, or a stub for someone else's. A stub is merged into your comment
  once that comment is held, whichever is read first.
- A comment is found again by its comment id, never by its text. A row's text replaces
  the stored text only when the row's export is newer than the one the text came from,
  both known by their names;
  the item history trigger keeps the old text. A comment a newer export lacks is left
  as it is.

``parse_comments`` reads the file. ``place_comment`` runs before a comment is stored
and ``link_comment`` after, both in the writer's transaction (importers/merge.py).
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from contextlib import suppress
from datetime import datetime
from typing import Any

from lestash.core.activities import record_activities
from lestash.core.stubs import STUB_PREFIX, make_stub, merge_stub
from lestash.importers.notebooklm_artifacts import export_time
from lestash.importers.youtube_history import SOURCE
from lestash.models.item import ActivityCreate, ItemCreate

# The names of an English-language Takeout, as for YouTube history
COMMENTS_FILE = re.compile(r"^Takeout/YouTube[^/]*/comments/comments\.csv$")
COMMENT = "comment:"
SUBTYPE = "comment"
ORIGIN = "import:youtube"  # item_links.origin of a reply's link
WATCH_URL = "https://www.youtube.com/watch?v="
POST_URL = "https://www.youtube.com/post/"


def comment_text(raw: str) -> str:
    """A comment's text: its JSON parts' text joined. Takeout writes the parts with no
    brackets around them, such as ``{"text":"Hi "},{"text":"@name","mention":{…}}``; a
    mention keeps its @name. Text that isn't such parts is kept as it is."""
    try:
        parts = json.loads(f"[{raw}]")
    except json.JSONDecodeError:
        return raw
    if not all(isinstance(p, dict) for p in parts):
        return raw
    return "".join(str(p.get("text") or "") for p in parts)


def _time(value: str) -> datetime | None:
    with suppress(ValueError):
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return None


def comment_url(comment_id: str, video_id: str | None, post_id: str | None) -> str | None:
    if video_id:
        return f"{WATCH_URL}{video_id}&lc={comment_id}"
    if post_id:
        return f"{POST_URL}{post_id}?lc={comment_id}"
    return None


def parse_comments(data: bytes, export: str | None = None) -> list[ItemCreate]:
    """One item per row of ``comments.csv``. ``export``: the name of the zip it came
    from, whose request time says which of two exports is newer."""
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    seen_at = export_time(export) if export else None
    items = []
    for row in reader:
        comment_id = (row.get("Comment ID") or "").strip()
        if not comment_id:
            continue
        video_id = (row.get("Video ID") or "").strip() or None
        post_id = (row.get("Post ID") or "").strip() or None
        text = comment_text(row.get("Comment text") or "")
        first_line = text.strip().splitlines()[0] if text.strip() else "Comment"
        metadata = {
            "source_subtype": SUBTYPE,
            "source": "takeout",
            "comment_id": comment_id,
            "video_id": video_id,
            "post_id": post_id,
            "parent_comment_id": (row.get("Parent comment ID") or "").strip() or None,
            "top_level_comment_id": (row.get("Top-level comment ID") or "").strip() or None,
            "channel_id": (row.get("Channel ID") or "").strip() or None,
            "export": export,
            "export_time": seen_at,
        }
        items.append(
            ItemCreate(
                source_type="youtube",
                source_id=COMMENT + comment_id,
                url=comment_url(comment_id, video_id, post_id),
                title=first_line[:100] + ("…" if len(first_line) > 100 else ""),
                content=text,
                created_at=_time(row.get("Comment create timestamp") or ""),
                is_own_content=True,
                metadata={k: v for k, v in metadata.items() if v is not None},
            )
        )
    return items


def is_comment(item: ItemCreate) -> bool:
    return item.source_type == "youtube" and (item.source_id or "").startswith(COMMENT)


def _stored(conn: sqlite3.Connection, source_id: str) -> tuple[int, str, str, dict] | None:
    row = conn.execute(
        "SELECT id, title, content, metadata FROM items "
        "WHERE source_type = 'youtube' AND source_id = ?",
        (source_id,),
    ).fetchone()
    if not row:
        return None
    metadata: Any = {}
    with suppress(TypeError, json.JSONDecodeError):
        metadata = json.loads(row[3]) if row[3] else {}
    return row[0], row[1], row[2], metadata if isinstance(metadata, dict) else {}


def _newer(row_export: str | None, stored_export: str | None) -> bool:
    """Whether a row's export is known to be newer than the one the stored text came
    from. An export not known by its name is never known to be newer or older, so its
    text neither replaces stored text nor is replaced."""
    return row_export is not None and stored_export is not None and row_export > stored_export


def _thing(conn: sqlite3.Connection, metadata: dict[str, Any], when: datetime | None) -> int | None:
    """The item a comment is on: the video's ``history:`` item, made if not held, or
    the community post's ``post:`` item, else a stub for the post."""
    if video_id := metadata.get("video_id"):
        from lestash.core.youtube_videos import video_item

        return video_item(conn, video_id, when)
    if post_id := metadata.get("post_id"):
        if found := _stored(conn, f"post:{post_id}"):
            return found[0]
        return make_stub(
            conn,
            "youtube",
            f"post:{post_id}",
            url=POST_URL + post_id,
            metadata={"post_id": post_id},
        )
    return None


def place_comment(conn: sqlite3.Connection, item: ItemCreate) -> None:
    """Before a comment is stored: put it under its video or post, and keep the stored
    text unless this row's export is newer. Changes ``item`` in place."""
    metadata = item.metadata or {}
    stored = _stored(conn, item.source_id or "")
    if stored and not _newer(metadata.get("export_time"), stored[3].get("export_time")):
        # An older export, or the same one again: what is stored stays as it is
        _, item.title, item.content, item.metadata = stored
        metadata = stored[3]
    item.parent_id = _thing(conn, metadata, item.created_at)


def link_comment(conn: sqlite3.Connection, item: ItemCreate, item_id: int) -> None:
    """After a comment is stored: merge a stub that stood for it, record its
    ``commented`` activity, and link a reply to the comment it answers."""
    metadata = item.metadata or {}
    comment_id = metadata.get("comment_id")
    if stub := _stored(conn, f"{STUB_PREFIX}{COMMENT}{comment_id}"):
        merge_stub(conn, stub[0], item_id)
    if item.parent_id is not None and item.created_at is not None:
        record_activities(
            conn,
            item.parent_id,
            [
                ActivityCreate(
                    verb="commented",
                    occurred_at=item.created_at,
                    source=SOURCE,
                    details={"comment_id": comment_id},
                )
            ],
        )
    answers = metadata.get("parent_comment_id")
    if not answers:
        return
    held = _stored(conn, COMMENT + answers)
    if held:
        target = held[0]
    else:
        video_id, post_id = metadata.get("video_id"), metadata.get("post_id")
        target = make_stub(
            conn,
            "youtube",
            COMMENT + answers,
            url=comment_url(answers, video_id, post_id),
            metadata={
                k: v
                for k, v in {
                    "comment_id": answers,
                    "video_id": video_id,
                    "post_id": post_id,
                }.items()
                if v
            },
        )
    conn.execute(
        "INSERT OR IGNORE INTO item_links (from_id, to_id, kind, evidence, origin, status) "
        "VALUES (?, ?, 'in_reply_to', ?, ?, 'confirmed')",
        (item_id, target, answers, ORIGIN),
    )


def merge_post_stub(conn: sqlite3.Connection, post_source_id: str, item_id: int) -> None:
    """After a community post is stored: merge the stub its comments were under."""
    if stub := _stored(conn, STUB_PREFIX + post_source_id):
        merge_stub(conn, stub[0], item_id)
