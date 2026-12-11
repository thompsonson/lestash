"""A shared YouTube community post becomes a YouTube post item (#489).

Each test names the rule of docs/behaviours/youtube-post-shares.md it shows.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from lestash.core.activities import record_saved
from lestash.core.config import Config, GeneralConfig
from lestash.core.database import dump_metadata, get_connection, init_database
from lestash.core.enrichment import get_byline
from lestash.models.item import Item
from lestash.testing import forbid_default_config
from lestash_youtube import posts
from lestash_youtube.source import YouTubeSource
from typer.testing import CliRunner

PAGE = (Path(__file__).parent / "fixtures" / "post_page.html").read_text()
POST_ID = "UgkxTestPost0000000000000000000000001"
SHARED = f"https://youtube.com/post/{POST_ID}?si=KxO9tracking"
SHARED_AT = datetime(2026, 12, 11, 9, 30, tzinfo=UTC)
JPEG = b"\xff\xd8\xff\xe0" + b"jpeg"


@pytest.fixture
def config(tmp_path: Path, monkeypatch) -> Config:
    cfg = Config(general=GeneralConfig(database_path=str(tmp_path / "test.db")))
    init_database(cfg)
    forbid_default_config(monkeypatch, cfg)
    return cfg


def share(
    config: Config, url: str = SHARED, title: str | None = "Interesting repos", **meta
) -> int:
    """A share as the app's capture dialog saves it."""
    meta = {"shared_text": url, **meta}
    content = "\n\n---\n\n".join(t for t in (meta.get("notes"), url) if t)
    with get_connection(config) as conn:
        cur = conn.execute(
            "INSERT INTO items (source_type, source_id, url, title, content, created_at, "
            "is_own_content, metadata) VALUES ('share', ?, ?, ?, ?, ?, 0, ?)",
            (
                f"share-{url}-{title}",
                url,
                title,
                content,
                SHARED_AT.isoformat(),
                dump_metadata(meta),
            ),
        )
        item_id = int(cur.lastrowid or 0)
        record_saved(conn, item_id, SHARED_AT)
        conn.commit()
    return item_id


def row(config: Config, item_id: int) -> dict:
    with get_connection(config) as conn:
        r = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(r) if r else {}


def media(config: Config, item_id: int) -> list[dict]:
    with get_connection(config) as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM item_media WHERE item_id = ? ORDER BY position", (item_id,)
            )
        ]


class Calls:
    """Stand-ins for YouTube and Claude, counting what they were asked."""

    def __init__(self, page: str = PAGE, fail_images: set[int] | None = None) -> None:
        self.page = page
        self.fail_images = fail_images or set()
        self.pages: list[str] = []
        self.images: list[str] = []
        self.read: list[bytes] = []

    def get_page(self, post_id: str) -> str:
        self.pages.append(post_id)
        return self.page

    def download(self, url: str) -> bytes:
        self.images.append(url)
        n = int(url.split("post-")[1].split("=")[0])
        if n in self.fail_images:
            raise OSError("connection reset")
        return JPEG + str(n).encode()

    def transcribe(self, data: bytes, mime: str) -> str:
        assert mime == "image/jpeg"
        self.read.append(data)
        n = data[len(JPEG) :].decode()
        return "" if n == "3" else f"repo-{n} zanzibarquux"

    def kw(self) -> dict:
        return {"get_page": self.get_page, "download": self.download, "transcribe": self.transcribe}


# --- Reading the page ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (SHARED, POST_ID),
        (f"https://www.youtube.com/post/{POST_ID}", POST_ID),
        (f"https://m.youtube.com/post/{POST_ID}/", POST_ID),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", None),
        (f"https://youtube.com.evil.example/post/{POST_ID}", None),
        (None, None),
    ],
)
def test_the_post_id_comes_from_its_address_without_tracking(url, expected):
    assert posts.post_id_from_url(url) == expected


def test_the_page_gives_the_posts_text_channel_and_largest_images():
    post = posts.parse_post(PAGE, POST_ID)
    assert post is not None
    assert post.text == (
        "Five repos worth a look.\n\nSee github.com/example/repo for more.\n\n#GitHub"
    )
    assert post.channel_name == "Test Channel"
    assert post.channel_id == "UCtestchannel0000000000a"
    assert post.image_urls == tuple(f"https://images.example/post-{n}=s1080" for n in (1, 2, 3))


def test_a_post_with_one_image_gives_that_image():
    post = posts.parse_post(PAGE, "UgkxOtherPost000000000000000000000002")
    assert post is not None and post.image_urls == ("https://images.example/other=s640",)


def test_a_page_without_the_post_gives_none():
    assert posts.parse_post(PAGE, "UgkxSomeoneElse00000000000000000000003") is None
    assert posts.parse_post("<html>consent page</html>", POST_ID) is None


# --- B-1: the share becomes the post -----------------------------------------------------


def test_r1_1_a_shared_post_becomes_a_youtube_post_with_its_text_and_channel(config):
    calls = Calls()
    share_id = share(config)
    outcome = posts.enrich_share(share_id, config=config, **calls.kw())
    assert outcome.item_id == share_id
    item = row(config, share_id)
    assert item["source_type"] == "youtube"
    assert item["source_id"] == f"post:{POST_ID}"
    assert item["kind"] == "post"
    assert item["url"] == f"https://www.youtube.com/post/{POST_ID}"
    assert item["author"] == "Test Channel"
    assert item["content"].startswith("Five repos worth a look.\n\nSee github.com/example/repo")
    meta = json.loads(item["metadata"])
    assert meta["source"] == "share"
    assert meta["channel_id"] == "UCtestchannel0000000000a"


def test_r1_2_the_shares_title_note_and_time_are_kept(config):
    share_id = share(config, notes="Look at repo 2")
    posts.enrich_share(share_id, config=config, **Calls().kw())
    item = row(config, share_id)
    assert item["title"] == "Interesting repos"
    assert item["content"].startswith("Look at repo 2\n\n---\n\nFive repos worth a look.")
    assert datetime.fromisoformat(str(item["created_at"])).replace(tzinfo=UTC) == SHARED_AT
    meta = json.loads(item["metadata"])
    assert meta["notes"] == "Look at repo 2"
    with get_connection(config) as conn:
        saved = conn.execute(
            "SELECT COUNT(*) FROM activities WHERE item_id = ? AND verb = 'saved'", (share_id,)
        ).fetchone()[0]
    assert saved == 1


def test_r1_2_an_untitled_share_takes_the_posts_first_line(config):
    share_id = share(config, title=None)
    posts.enrich_share(share_id, config=config, **Calls().kw())
    assert row(config, share_id)["title"] == "Five repos worth a look."


def test_r1_3_the_channel_is_a_person_named_as_the_posts_author(config):
    share_id = share(config)
    posts.enrich_share(share_id, config=config, **Calls().kw())
    with get_connection(config) as conn:
        item = Item.from_row(
            conn.execute("SELECT * FROM items WHERE id = ?", (share_id,)).fetchone()
        )
        byline = get_byline(conn, item, "post")
    assert byline is not None and byline.name == "Test Channel"


def test_r1_4_a_post_already_held_takes_the_share_in(config):
    with get_connection(config) as conn:
        cur = conn.execute(
            "INSERT INTO items (source_type, source_id, url, title, content, author, created_at, "
            "is_own_content, metadata) VALUES ('youtube', ?, ?, 'Five repos', 'Five repos', "
            "'Test Channel', ?, 0, ?)",
            (
                f"post:{POST_ID}",
                f"https://www.youtube.com/post/{POST_ID}",
                datetime(2026, 12, 8, tzinfo=UTC).isoformat(),
                dump_metadata({"source_subtype": "post", "source": "takeout"}),
            ),
        )
        held = int(cur.lastrowid or 0)
        conn.commit()
    share_id = share(config)
    outcome = posts.enrich_share(share_id, config=config, **Calls().kw())
    assert outcome.item_id == held
    assert row(config, share_id) == {}
    item = row(config, held)
    assert item["title"] == "Five repos"  # the held item's title stays
    assert json.loads(item["metadata"])["shared_title"] == "Interesting repos"
    assert item["content"].startswith("Five repos worth a look.")
    with get_connection(config) as conn:
        saved = conn.execute(
            "SELECT COUNT(*) FROM activities WHERE item_id = ? AND verb = 'saved'", (held,)
        ).fetchone()[0]
    assert saved == 1  # the share's time moved to the post


def test_r1_5_a_stub_for_the_post_is_merged_into_it(config):
    from lestash.core.stubs import make_stub

    with get_connection(config) as conn:
        stub = make_stub(
            conn, "youtube", f"post:{POST_ID}", url=posts.POST_URL + POST_ID, metadata={}
        )
        cur = conn.execute(
            "INSERT INTO items (source_type, source_id, content, created_at, is_own_content, "
            "parent_id) VALUES ('youtube', 'comment:c1', 'Nice list', ?, 1, ?)",
            (SHARED_AT.isoformat(), stub),
        )
        comment = int(cur.lastrowid or 0)
        conn.commit()
    share_id = share(config)
    posts.enrich_share(share_id, config=config, **Calls().kw())
    assert row(config, stub) == {}
    assert row(config, comment)["parent_id"] == share_id


# --- B-2: the images are the item's files ------------------------------------------------


def test_r2_1_the_posts_images_are_stored_in_order(config):
    share_id = share(config)
    outcome = posts.enrich_share(share_id, config=config, **Calls().kw())
    assert outcome.images == 3
    stored = media(config, share_id)
    assert [m["position"] for m in stored] == [0, 1, 2]
    assert [m["alt_text"] for m in stored] == [f"Image {n} of the post" for n in (1, 2, 3)]
    assert all(m["media_type"] == "image" and m["sha256"] for m in stored)
    assert [m["url"] for m in stored] == [
        f"https://images.example/post-{n}=s1080" for n in (1, 2, 3)
    ]


def test_r2_2_an_image_that_failed_is_fetched_later_and_the_rest_not_again(config):
    share_id = share(config)
    posts.enrich_share(share_id, config=config, **Calls(fail_images={2}).kw())
    assert len(media(config, share_id)) == 2
    with get_connection(config) as conn:
        missing = posts.posts_missing_images(conn)
    assert [item_id for item_id, _ in missing] == [share_id]
    later = Calls()
    assert posts.attach_images(share_id, missing[0][1], config=config, download=later.download) == 1
    assert later.images == ["https://images.example/post-2=s1080"]
    assert [m["position"] for m in media(config, share_id)] == [0, 1, 2]
    with get_connection(config) as conn:
        assert posts.posts_missing_images(conn) == []


# --- B-3: the text in the images, read once ----------------------------------------------


def test_r3_1_the_text_in_each_image_is_kept_with_the_item(config):
    share_id = share(config)
    outcome = posts.enrich_share(share_id, config=config, **Calls().kw())
    assert outcome.image_text == "read"
    item = row(config, share_id)
    meta = json.loads(item["metadata"])
    assert [(e["image"], e["text"]) for e in meta["image_text"]] == [
        (1, "repo-1 zanzibarquux"),
        (2, "repo-2 zanzibarquux"),
        (3, ""),
    ]
    assert meta["image_text_read_at"]
    body, section = item["content"].split(posts.IMAGE_TEXT_MARKER)
    assert body.strip().endswith("#GitHub")
    assert section.strip() == "Image 1: repo-1 zanzibarquux\n\nImage 2: repo-2 zanzibarquux"


def test_r3_2_search_finds_the_text_in_the_images(config):
    share_id = share(config)
    posts.enrich_share(share_id, config=config, **Calls().kw())
    with get_connection(config) as conn:
        found = [
            r[0]
            for r in conn.execute(
                "SELECT rowid FROM items_fts WHERE items_fts MATCH 'zanzibarquux'"
            )
        ]
    assert found == [share_id]


def test_r3_3_images_already_read_are_not_sent_again(config):
    share_id = share(config)
    first = Calls()
    posts.enrich_share(share_id, config=config, **first.kw())
    assert len(first.read) == 3
    again = Calls()
    assert posts.read_image_text(share_id, config=config, transcribe=again.transcribe) == "held"
    assert again.read == []
    with get_connection(config) as conn:
        assert posts.posts_with_unread_images(conn) == []


def test_r3_4_without_a_key_nothing_is_written_and_it_is_read_later(config, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    share_id = share(config)
    calls = Calls()
    outcome = posts.enrich_share(
        share_id, config=config, get_page=calls.get_page, download=calls.download
    )
    assert outcome.image_text == "unavailable"
    item = row(config, share_id)
    assert posts.IMAGE_TEXT_MARKER not in item["content"]
    assert "image_text" not in json.loads(item["metadata"])
    with get_connection(config) as conn:
        assert posts.posts_with_unread_images(conn) == [share_id]
    assert posts.read_image_text(share_id, config=config, transcribe=calls.transcribe) == "read"


def test_r3_5_a_reread_replaces_the_section_not_adds_to_it(config, monkeypatch):
    share_id = share(config)
    posts.enrich_share(share_id, config=config, **Calls().kw())
    monkeypatch.setattr(posts, "IMAGE_TEXT_VERSION", posts.IMAGE_TEXT_VERSION + 1)
    assert posts.read_image_text(share_id, config=config, transcribe=Calls().transcribe) == "read"
    assert row(config, share_id)["content"].count(posts.IMAGE_TEXT_MARKER) == 1


# --- B-5: a post that can't be fetched leaves the share ----------------------------------


@pytest.mark.parametrize("page", [None, "<html>Before you continue to YouTube</html>"])
def test_r5_1_a_post_not_fetched_leaves_the_share_as_it_was(config, page):
    share_id = share(config, notes="for later")
    before = row(config, share_id)

    def get_page(post_id: str) -> str:
        if page is None:
            raise OSError("network unreachable")
        return page

    outcome = posts.enrich_share(share_id, config=config, get_page=get_page)
    assert outcome.item_id is None
    assert row(config, share_id) == before
    assert media(config, share_id) == []
    with get_connection(config) as conn:
        assert [s.item_id for s in posts.shares_of_posts(conn)] == [share_id]


def test_r5_2_a_share_of_another_link_is_left_alone(config):
    share_id = share(config, url="https://example.com/page")
    before = row(config, share_id)
    calls = Calls()
    assert posts.enrich_share(share_id, config=config, **calls.kw()).item_id is None
    assert calls.pages == []
    assert row(config, share_id) == before


# --- B-6: the shares already held are fetched once ---------------------------------------


def test_r6_1_the_command_fetches_each_held_share_once(config, monkeypatch):
    other_id = "UgkxOtherPost000000000000000000000002"
    first = share(config)
    second = share(config, url=f"https://www.youtube.com/post/{other_id}", title="Other")
    share(config, url="https://example.com/page", title="Not a post")
    calls = Calls()
    monkeypatch.setattr(posts, "fetch_page", calls.get_page)
    monkeypatch.setattr(posts, "download_image", lambda url: JPEG + b"1")
    monkeypatch.setattr(posts, "transcribe_image", calls.transcribe)
    forbid_default_config(monkeypatch, config, allowed=2)
    app = YouTubeSource().get_commands()
    result = CliRunner().invoke(app, ["fetch-posts"])
    assert result.exit_code == 0, result.output
    assert calls.pages == [POST_ID, other_id]
    assert row(config, first)["source_type"] == row(config, second)["source_type"] == "youtube"
    with get_connection(config) as conn:
        assert posts.shares_of_posts(conn) == []

    forbid_default_config(monkeypatch, config, allowed=2)
    result = CliRunner().invoke(app, ["fetch-posts"])
    assert result.exit_code == 0, result.output
    assert calls.pages == [POST_ID, other_id]  # nothing fetched again


def test_r6_2_a_dry_run_lists_and_changes_nothing(config, monkeypatch):
    share_id = share(config)
    before = row(config, share_id)

    def no_fetch(post_id: str) -> str:
        raise AssertionError("a dry run fetches nothing")

    monkeypatch.setattr(posts, "fetch_page", no_fetch)
    forbid_default_config(monkeypatch, config, allowed=1)
    result = CliRunner().invoke(YouTubeSource().get_commands(), ["fetch-posts", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert f"would fetch post {POST_ID} for share {share_id}" in result.output
    assert row(config, share_id) == before


def test_r3_5_a_share_joining_a_post_keeps_the_text_read_from_its_images(config):
    first = share(config)
    posts.enrich_share(first, config=config, **Calls().kw())
    again = share(config, title="Shared again")
    calls = Calls()
    assert posts.enrich_share(again, config=config, **calls.kw()).item_id == first
    assert calls.read == []  # nothing read again
    content = row(config, first)["content"]
    assert content.count(posts.IMAGE_TEXT_MARKER) == 1
    assert "Image 2: repo-2 zanzibarquux" in content
    with get_connection(config) as conn:
        found = [
            r[0]
            for r in conn.execute(
                "SELECT rowid FROM items_fts WHERE items_fts MATCH 'zanzibarquux'"
            )
        ]
    assert found == [first]


def test_r1_4_a_second_share_keeps_the_first_shares_title_and_note(config):
    first = share(config, notes="First note")
    posts.enrich_share(first, config=config, **Calls().kw())
    again = share(config, title="Second title", notes="Second note")
    posts.enrich_share(again, config=config, **Calls().kw())
    item = row(config, first)
    meta = json.loads(item["metadata"])
    assert item["title"] == "Interesting repos"
    assert meta["shared_title"] == "Second title"
    assert meta["notes"] == "First note\n\nSecond note"
    assert item["content"].startswith("First note\n\nSecond note\n\n---\n\nFive repos")


@pytest.mark.parametrize(
    ("held", "new", "kept"),
    [
        ("Read this first", "first", "Read this first\n\nfirst"),
        ("One\n\nTwo", "Two", "One\n\nTwo"),
        ("Same", "Same", "Same"),
        (None, "New", "New"),
    ],
)
def test_r1_4_a_note_is_added_unless_held_as_a_whole_paragraph(held, new, kept):
    meta = {"notes": held} if held else {}
    posts._add_text(meta, "notes", new)
    assert meta["notes"] == kept
