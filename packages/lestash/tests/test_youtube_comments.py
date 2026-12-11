"""YouTube comments from Takeout's comments.csv (#478).

docs/behaviours/youtube-comments.md; each rule of the model's conformance list
(docs/models/youtube-comments/README.md) has one test here. The fixture is synthetic,
shaped like the real file: a byte order mark, times with and without microseconds, text
as JSON parts with no brackets, a mention, replies and a community post.
"""

import csv
import io
import json
import zipfile
from pathlib import Path

import lestash.importers.merge as merge
import pytest
from lestash.core.database import get_connection
from lestash.core.sync import SyncStore
from lestash.importers import CorruptZip, parse_zip
from lestash.importers.youtube_comments import comment_text, parse_comments
from lestash.models.item import ItemCreate

FIXTURE = Path(__file__).parent / "fixtures" / "youtube_comments.csv"
COMMENTS = "Takeout/YouTube and YouTube Music/comments/comments.csv"
OLDER = "takeout-20260122T210608Z-3-001.zip"
NEWER = "takeout-20261209T182356Z-1-001.zip"
HEADER = [
    "Comment ID",
    "Channel ID",
    "Comment create timestamp",
    "Price",
    "Parent comment ID",
    "Post ID",
    "Video ID",
    "Comment text",
    "Top-level comment ID",
]
OWN = "UgzOwn1AaBbCc"
OWN_REPLY = "UgzOwn1AaBbCc.AzReply2"
OTHER = "Ugzother1AaBbCc"
OTHER_REPLY = "Ugzother1AaBbCc.AzReply1"


def _row(comment_id: str, text: str, *, parent: str = "", video: str = "AAAAAAAAAAA") -> list:
    return [
        comment_id,
        "UCsyntheticOwner0000000",
        "2026-05-01T08:00:00+00:00",
        "",
        parent,
        "",
        video,
        json.dumps({"text": text}),
        parent or comment_id,
    ]


def _csv(rows: list[list]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(HEADER)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def _zip(path: Path, csv_bytes: bytes) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(COMMENTS, csv_bytes)
    return path


def _read(test_db, tmp_path: Path, name: str, csv_bytes: bytes) -> None:
    """Read one export's zip as the Takeout sync does: parse_zip, then the sync's store."""
    items, _ = parse_zip(_zip(tmp_path / name, csv_bytes))
    with get_connection(test_db) as conn:
        store = SyncStore(conn, "takeout")
        store.run(items)


def _item(test_db, source_id: str):
    with get_connection(test_db) as conn:
        return conn.execute(
            "SELECT id, title, content, parent_id, held, kind, metadata, is_own_content "
            "FROM items WHERE source_type = 'youtube' AND source_id = ?",
            (source_id,),
        ).fetchone()


def _links(test_db, from_source_id: str) -> list[str]:
    with get_connection(test_db) as conn:
        return [
            row[0]
            for row in conn.execute(
                "SELECT t.source_id FROM item_links l JOIN items f ON f.id = l.from_id "
                "JOIN items t ON t.id = l.to_id WHERE l.kind = 'in_reply_to' AND f.source_id = ?",
                (from_source_id,),
            )
        ]


def _count(test_db, sql: str, *args) -> int:
    with get_connection(test_db) as conn:
        return conn.execute(sql, args).fetchone()[0]


# --- reading the file ---------------------------------------------------------------------


def test_comment_text_joins_its_parts_and_keeps_a_mention() -> None:
    raw = '{"text":"@name","mention":{"externalChannelId":"UCx"}},{"text":" thanks"}'
    assert comment_text(raw) == "@name thanks"
    assert comment_text("not json, kept as it is") == "not json, kept as it is"


def test_the_fixture_is_read_row_by_row() -> None:
    items = parse_comments(FIXTURE.read_bytes(), NEWER)
    assert [i.source_id for i in items] == [
        f"comment:{OTHER_REPLY}",
        f"comment:{OWN_REPLY}",
        f"comment:{OWN}",
        "comment:UgzPost1AaBbCc",
        "comment:UgzOld1AaBbCc",
    ]
    own = items[2]
    assert own.content == "A synthetic top-level comment.\nSecond line."
    assert own.title == "A synthetic top-level comment."
    assert own.created_at is not None and own.created_at.microsecond == 500000
    assert own.metadata is not None
    assert own.metadata["export_time"] == "2026-12-09 18:23:56"
    assert own.url == f"https://www.youtube.com/watch?v=AAAAAAAAAAA&lc={OWN}"
    assert items[4].created_at is not None and items[4].created_at.year == 2010


# --- the conformance list -----------------------------------------------------------------


def test_every_row_of_the_file_is_a_comment_item(test_db, tmp_path) -> None:
    """R-1.4 (AllHeld), and R-1.1: each comment is an item of your own, under its video."""
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())
    for comment_id in (OTHER_REPLY, OWN_REPLY, OWN, "UgzPost1AaBbCc", "UgzOld1AaBbCc"):
        row = _item(test_db, f"comment:{comment_id}")
        assert row is not None, comment_id
        assert row[5] == "comment" and row[7] == 1 and row[3] is not None
    video = _item(test_db, "history:AAAAAAAAAAA")
    assert _item(test_db, f"comment:{OWN}")[3] == video[0]


def test_a_comment_on_an_unwatched_video_is_under_a_video_item(test_db, tmp_path) -> None:
    """R-1.2 (UnderVideo): the video gets its history: item, with a commented activity."""
    _read(test_db, tmp_path, NEWER, _csv([_row("UgzA", "hello", video="DDDDDDDDDDD")]))
    video = _item(test_db, "history:DDDDDDDDDDD")
    assert video is not None and video[4] == 1 and video[5] == "video"
    assert _item(test_db, "comment:UgzA")[3] == video[0]
    activity = _count(
        test_db,
        "SELECT COUNT(*) FROM activities WHERE verb = 'commented' AND item_id = ?",
        video[0],
    )
    assert activity == 1


def test_a_watched_video_keeps_its_item_and_title(test_db, tmp_path) -> None:
    """The comment goes under the video already held; nothing of the video changes."""
    with get_connection(test_db) as conn:
        SyncStore(conn, "takeout").run(
            [
                ItemCreate(
                    source_type="youtube",
                    source_id="history:AAAAAAAAAAA",
                    title="Markov blankets explained",
                    content="Markov blankets explained",
                    metadata={"video_id": "AAAAAAAAAAA", "source": "takeout"},
                )
            ]
        )
    before = _item(test_db, "history:AAAAAAAAAAA")
    _read(test_db, tmp_path, NEWER, _csv([_row(OWN, "hello")]))
    after = _item(test_db, "history:AAAAAAAAAAA")
    assert after[:3] == before[:3] and after[6] == before[6]
    assert _item(test_db, f"comment:{OWN}")[3] == before[0]


def test_a_comment_on_a_community_post_is_under_the_posts_stub(test_db, tmp_path) -> None:
    """R-1.3: a post not held gets a stub; once the post is stored, the stub is merged."""
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())
    stub = _item(test_db, "stub:post:UgkxSyntheticPost1")
    assert stub is not None and stub[4] == 0
    assert _item(test_db, "comment:UgzPost1AaBbCc")[3] == stub[0]
    with get_connection(test_db) as conn:
        SyncStore(conn, "takeout").run(
            [
                ItemCreate(
                    source_type="youtube",
                    source_id="post:UgkxSyntheticPost1",
                    content="The post",
                    metadata={"post_id": "UgkxSyntheticPost1", "source_subtype": "post"},
                )
            ]
        )
    post = _item(test_db, "post:UgkxSyntheticPost1")
    assert _item(test_db, "stub:post:UgkxSyntheticPost1") is None
    assert _item(test_db, "comment:UgzPost1AaBbCc")[3] == post[0]
    commented = _count(
        test_db, "SELECT COUNT(*) FROM activities WHERE verb = 'commented' AND item_id = ?", post[0]
    )
    assert commented == 1


def test_a_reply_to_someone_elses_comment_links_to_its_stub(test_db, tmp_path) -> None:
    """R-2.1, R-2.2 (RepliesReach): the reply links in_reply_to a stub for that comment,
    and stays under its video."""
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())
    assert _links(test_db, f"comment:{OTHER_REPLY}") == [f"stub:comment:{OTHER}"]
    stub = _item(test_db, f"stub:comment:{OTHER}")
    assert stub[4] == 0 and json.loads(stub[6])["comment_id"] == OTHER
    assert _item(test_db, f"comment:{OTHER_REPLY}")[3] == _item(test_db, "history:BBBBBBBBBBB")[0]


def test_a_reply_read_before_its_comment_links_to_the_comment(test_db, tmp_path) -> None:
    """R-2.3 (NoStubForHeld, LinksToHeld): rows newest first, so the reply's row comes
    first and makes a stub; the comment's row merges it, and the link moves to it."""
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())
    assert _item(test_db, f"stub:comment:{OWN}") is None
    assert _links(test_db, f"comment:{OWN_REPLY}") == [f"comment:{OWN}"]
    # Also across exports: the reply in one, the comment it answers in a later one
    _read(test_db, tmp_path, OLDER, _csv([_row("UgzB.Az1", "a reply", parent="UgzB")]))
    assert _links(test_db, "comment:UgzB.Az1") == ["stub:comment:UgzB"]
    _read(test_db, tmp_path, NEWER, _csv([_row("UgzB", "the comment")]))
    assert _item(test_db, "stub:comment:UgzB") is None
    assert _links(test_db, "comment:UgzB.Az1") == ["comment:UgzB"]


def test_two_exports_of_an_edited_comment_make_one_item(test_db, tmp_path) -> None:
    """R-3.1, R-3.3 (OneItemPerComment): found by its comment id, not its text."""
    _read(test_db, tmp_path, OLDER, _csv([_row(OWN, "first text")]))
    _read(test_db, tmp_path, NEWER, _csv([_row(OWN, "edited text")]))
    assert _count(test_db, "SELECT COUNT(*) FROM items WHERE source_id LIKE 'comment:%'") == 1
    assert _item(test_db, f"comment:{OWN}")[2] == "edited text"


def test_reading_an_export_again_changes_nothing(test_db, tmp_path) -> None:
    """R-3.2 (RereadLeavesAlone)."""
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())

    def snapshot() -> tuple:
        with get_connection(test_db) as conn:
            return tuple(
                tuple(conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall())
                for table in ("items", "item_links", "activities", "item_history")
            )

    before = snapshot()
    _read(test_db, tmp_path, NEWER, FIXTURE.read_bytes())
    assert snapshot() == before


def test_an_older_export_read_after_a_newer_keeps_the_newer_text(test_db, tmp_path) -> None:
    """R-4.1, R-4.2 (NewestText)."""
    _read(test_db, tmp_path, NEWER, _csv([_row(OWN, "edited text")]))
    _read(test_db, tmp_path, OLDER, _csv([_row(OWN, "first text")]))
    row = _item(test_db, f"comment:{OWN}")
    assert row[2] == "edited text"
    assert json.loads(row[6])["export"] == NEWER


def test_an_edited_comments_earlier_text_is_in_its_history(test_db, tmp_path) -> None:
    """R-4.3 (HistoryKept)."""
    _read(test_db, tmp_path, OLDER, _csv([_row(OWN, "first text")]))
    _read(test_db, tmp_path, NEWER, _csv([_row(OWN, "edited text")]))
    item_id = _item(test_db, f"comment:{OWN}")[0]
    with get_connection(test_db) as conn:
        old = [
            r[0]
            for r in conn.execute(
                "SELECT content_old FROM item_history WHERE item_id = ?", (item_id,)
            )
        ]
    assert old == ["first text"]


def test_a_comment_a_newer_export_lacks_stays(test_db, tmp_path) -> None:
    """R-5.1 (NeverLost): left as it was, with no mark."""
    _read(test_db, tmp_path, OLDER, _csv([_row(OWN, "kept"), _row("UgzOther", "other")]))
    before = _item(test_db, f"comment:{OWN}")
    _read(test_db, tmp_path, NEWER, _csv([_row("UgzOther", "other")]))
    assert _item(test_db, f"comment:{OWN}") == before


def test_an_export_not_known_by_its_name_neither_replaces_nor_is_replaced(
    test_db, tmp_path
) -> None:
    """Review round 1: no export time, so neither text is known to be newer."""
    _read(test_db, tmp_path, "comments.zip", _csv([_row(OWN, "unnamed")]))
    _read(test_db, tmp_path, OLDER, _csv([_row(OWN, "named"), _row("UgzNew", "new")]))
    assert _item(test_db, f"comment:{OWN}")[2] == "unnamed"
    assert _item(test_db, "comment:UgzNew")[2] == "new"
    _read(test_db, tmp_path, "renamed.zip", _csv([_row("UgzNew", "renamed")]))
    assert _item(test_db, "comment:UgzNew")[2] == "new"


def test_a_reply_whose_link_fails_is_not_stored(test_db, tmp_path, monkeypatch) -> None:
    """Review round 1: a comment, its activity and its link stand or fall together."""

    def fail(conn, item, item_id):
        raise RuntimeError("link failed")

    monkeypatch.setattr(merge, "link_comment", fail)
    with pytest.raises(RuntimeError):
        _read(test_db, tmp_path, NEWER, _csv([_row(OWN, "hello", video="EEEEEEEEEEE")]))
    assert _item(test_db, f"comment:{OWN}") is None
    assert _item(test_db, "history:EEEEEEEEEEE") is None


def test_an_unreadable_comments_file_fails_the_zip_so_it_is_read_again(tmp_path) -> None:
    """R-1.4: a comments file that can't be decoded fails the zip, rather than letting it
    be marked imported without its comments."""
    path = tmp_path / "takeout-20261209T182356Z-1-001.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "Takeout/YouTube and YouTube Music/comments/comments.csv", b"Comment ID\n\xff\xfe\x00"
        )
    with pytest.raises(CorruptZip, match="comments"):
        parse_zip(path, path.name)
