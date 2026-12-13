"""Each annotated state of a Kobo copy becomes its paper's next PDF version (#471, B-2).

The Elipsa saves pen notes into the PDF file itself. Each snapshot where a book's bytes
changed is an annotated state, kept as a version of the book's ``pdf`` media with the
time it was first seen. For a book that is a copy of a paper (``alternate_of``):

- Each state, oldest first, becomes the paper's current PDF; the one before stays as an
  earlier version, back to the clean original (R-2.1, R-2.3).
- A state with bytes the paper already has, as its current PDF or any earlier version,
  adds no version and no activity (R-2.4). So a second, clean copy of a paper, whose
  first state is the original bytes, never replaces the annotated PDF (#491).
- Each new version records an ``annotated`` activity on the paper, naming the version
  (R-2.6).
- Single marks are not read out of the PDF: LeStash keeps no item per mark (R-2.8).

A book's states are read in order, and each one once: the newest read is kept in
``blob_text`` (tool ``kobo-annotated:item-N``). A book not yet linked to a paper waits,
so every state, even one drawn before LeStash first saw the copy, reaches the paper once
the copy is matched (R-2.2). A state whose file is gone from the store stops that book's
states until it is back, so they never come out of order.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime

from lestash.core.activities import record_activities
from lestash.core.blobs import media_file, sha_file
from lestash.core.config import Config
from lestash.core.database import save_media_file
from lestash.core.pdf_enrich.persistence import (
    SOURCE_PDF_MEDIA_TYPE,
    SOURCE_PDF_VERSION_MEDIA_TYPE,
    set_source_pdf,
)
from lestash.models.item import ActivityCreate

from lestash_kobo.reader import SOURCE_TYPE

logger = logging.getLogger(__name__)

TOOL = "kobo-annotated"
TOOL_VERSION = "1"
VERB = "annotated"


@dataclass
class AnnotatedResult:
    states: int = 0  # annotated states read
    versions: int = 0  # new PDF versions made on papers
    papers: set[int] = field(default_factory=set)  # papers given a new version
    errors: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # states waiting: no file


@dataclass
class _State:
    sha256: str
    local_path: str | None
    seen: datetime  # when it was first seen


def tool(book_id: int) -> str:
    """The blob_text tool name of one book's states: the same bytes on two books are
    two states."""
    return f"{TOOL}:item-{book_id}"


def _when(value: object) -> datetime:
    when = datetime.fromisoformat(str(value).replace("Z", "+00:00").replace(" ", "T"))
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _copies(conn: sqlite3.Connection) -> list[tuple[int, int, datetime | None]]:
    """(book, paper, since) for each Kobo book linked as a copy of an item that isn't a
    book. A book linked to two items goes to the one whose copy LeStash made at its path
    and hasn't seen leave, the newest such copy first; else the lowest id. ``since`` is
    when that copy was made: states seen before it belong to an earlier file there."""
    rows = conn.execute(
        """
        SELECT l.from_id, l.to_id, c.copied_at FROM item_links l
        JOIN items b ON b.id = l.from_id AND b.source_type = ?
          AND b.source_id NOT LIKE 'bookmark:%'
        JOIN items p ON p.id = l.to_id AND p.source_type != ?
        LEFT JOIN item_places c ON c.item_id = l.to_id AND c.place = 'kobo'
          AND c.path = json_extract(b.metadata, '$.device_path')
          AND c.copied_at IS NOT NULL AND c.removed_at IS NULL
        WHERE l.kind = 'alternate_of' AND l.status = 'confirmed'
        ORDER BY l.from_id, c.item_id IS NULL, datetime(c.copied_at) DESC, l.to_id
        """,
        (SOURCE_TYPE, SOURCE_TYPE),
    ).fetchall()
    chosen: dict[int, tuple[int, datetime | None]] = {}
    for book, paper, copied_at in rows:
        chosen.setdefault(book, (paper, _when(copied_at) if copied_at else None))
    return [(book, paper, since) for book, (paper, since) in sorted(chosen.items())]


def _states(conn: sqlite3.Connection, book_id: int) -> list[_State]:
    """The book's PDF states, oldest first. A version keeps when it was seen in
    created_at; bytes that come back later are a new state, at their new time."""
    rows = conn.execute(
        "SELECT sha256, local_path, created_at FROM item_media"
        " WHERE item_id = ? AND media_type = 'pdf' AND sha256 IS NOT NULL",
        (book_id,),
    ).fetchall()
    return sorted((_State(r[0], r[1], _when(r[2])) for r in rows), key=lambda s: (s.seen, s.sha256))


def _read_up_to(conn: sqlite3.Connection, book_id: int) -> datetime | None:
    """When the newest state read for the book was seen."""
    times = [
        _when(json.loads(text)["seen"])
        for (text,) in conn.execute("SELECT text FROM blob_text WHERE tool = ?", (tool(book_id),))
    ]
    return max(times, default=None)


def _record(
    conn: sqlite3.Connection, book_id: int, state: _State, paper: int, version: int | None
) -> None:
    """Record a state read, and the paper version it made, if any."""
    conn.execute(
        "INSERT OR REPLACE INTO blob_text (sha256, tool, tool_version, text) VALUES (?, ?, ?, ?)",
        (
            state.sha256,
            tool(book_id),
            TOOL_VERSION,
            json.dumps({"seen": state.seen.isoformat(), "paper": paper, "version": version}),
        ),
    )


def _has_bytes(conn: sqlite3.Connection, config: Config, paper: int, sha256: str) -> bool:
    """Whether the paper already has these bytes, as its current PDF or an earlier
    version. A row with no SHA-256 recorded is hashed from its file, if it is there."""
    rows = conn.execute(
        "SELECT sha256, local_path FROM item_media WHERE item_id = ? AND media_type IN (?, ?)",
        (paper, SOURCE_PDF_MEDIA_TYPE, SOURCE_PDF_VERSION_MEDIA_TYPE),
    ).fetchall()
    if any(sha == sha256 for sha, _ in rows):
        return True
    for sha, local_path in rows:
        if sha is None:
            path = media_file({"sha256": None, "local_path": local_path}, config)
            if path is not None and sha_file(path) == sha256:
                return True
    return False


def _version_count(conn: sqlite3.Connection, paper: int) -> int:
    """The paper's PDF versions, the current one included."""
    (count,) = conn.execute(
        "SELECT COUNT(*) FROM item_media WHERE item_id = ? AND media_type IN (?, ?)",
        (paper, SOURCE_PDF_MEDIA_TYPE, SOURCE_PDF_VERSION_MEDIA_TYPE),
    ).fetchone()
    return count


def _make_version(
    conn: sqlite3.Connection, config: Config, paper: int, state: _State, data: bytes
) -> int:
    """Make the state's bytes the paper's current PDF; return its version number."""
    rel = save_media_file(paper, data, f"{state.sha256[:12]}.pdf", config)
    row = set_source_pdf(conn, config, paper, local_path=rel, source_origin=SOURCE_TYPE)
    conn.execute("UPDATE item_media SET sha256 = ? WHERE id = ?", (state.sha256, row))
    return _version_count(conn, paper)


def apply_annotated_states(conn: sqlite3.Connection, config: Config) -> AnnotatedResult:
    """Apply every annotated state not read yet to its paper. Commits after each state."""
    result = AnnotatedResult()
    for book_id, paper, since in _copies(conn):
        last = _read_up_to(conn, book_id)
        for state in _states(conn, book_id):
            if last is not None and state.seen <= last:
                continue
            if since is not None and state.seen < since:
                continue  # an earlier file at the path, before this copy was made
            path = media_file({"sha256": state.sha256, "local_path": state.local_path}, config)
            if path is None:
                result.missing.append(
                    f"book {book_id}: file {state.sha256[:12]} is not in the store"
                )
                break  # later states wait, so they never come first
            try:
                version = None
                if not _has_bytes(conn, config, paper, state.sha256):
                    version = _make_version(conn, config, paper, state, path.read_bytes())
                    record_activities(
                        conn,
                        paper,
                        [
                            ActivityCreate(
                                verb=VERB,
                                occurred_at=state.seen,
                                source=SOURCE_TYPE,
                                details={
                                    "sha256": state.sha256,
                                    "version": version,
                                    "book": book_id,
                                },
                            )
                        ],
                    )
                    result.versions += 1
                    result.papers.add(paper)
                _record(conn, book_id, state, paper, version)
                conn.commit()
            except Exception as e:
                # Tried again at the next run; later states wait, so they never come first
                conn.rollback()
                logger.warning("Applying book %d's annotated state failed: %s", book_id, e)
                result.errors.append(f"book {book_id}: {e}")
                break
            result.states += 1
    return result
