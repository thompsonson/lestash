"""PDFs asked for on the Kobo, copied at plug-in, and matched back (#338)."""

import hashlib
import shutil
from collections import namedtuple
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from lestash.core.collections import KOBO, add_item, kobo_books, kobo_status, set_shown
from lestash.core.database import get_connection
from lestash.core.item_places import item_place, on_kobo, set_wanted
from lestash.core.pdfs import add_pdf, link_revision
from lestash.core.sync import SyncStore
from lestash_kobo import KoboSource
from lestash_kobo.files_cli import file_name
from lestash_kobo.source import _store
from typer.testing import CliRunner


def _at(minute: int) -> datetime:
    return datetime(2026, 11, 14, 9, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
def copy_clock(test_db, monkeypatch):
    """A copy is made just after the newest snapshot, as at a plug-in: test snapshots
    are dated in the past, so the real clock would put every copy after them."""
    import lestash_kobo.files_cli as files

    def now() -> str:
        latest = _store({}, test_db).latest()
        when = latest.taken_at + timedelta(seconds=30) if latest else _at(0)
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")

    monkeypatch.setattr(files, "now_text", now)


def _cli(*args: str):
    result = CliRunner().invoke(KoboSource().get_commands(), list(args))
    # Rich wraps at the terminal's width: compare the words, not the lines
    return SimpleNamespace(exit_code=result.exit_code, output=" ".join(result.output.split()))


def _copy(device: Path, *args: str):
    return _cli("copy-files", "--root", str(device), *args)


def _pdf(test_db, data: bytes, name: str) -> int:
    with get_connection(test_db) as conn:
        added = add_pdf(conn, test_db, data, name, extract=False)
        conn.commit()
    return added.item_id


@pytest.fixture
def paper(test_db) -> int:
    item = _pdf(test_db, b"%PDF-1.4 typing v1", "Typing an Ontology.pdf")
    with get_connection(test_db) as conn:
        set_wanted(conn, item, KOBO, True)
        conn.commit()
    return item


def _import(device: Path, test_db, minute: int) -> None:
    _store({}, test_db).take(device, _at(minute))
    with get_connection(test_db) as conn:
        SyncStore(conn, "kobo").run(KoboSource().sync({}))


def test_file_names_are_safe_on_the_kobo() -> None:
    assert file_name('A: "B" / C?') == "A B C.pdf"
    assert file_name("...") == "Untitled.pdf"
    assert len(file_name("x" * 300)) == 124


def test_an_item_asked_for_is_copied_checked_and_recorded(device, test_db, paper) -> None:
    result = _copy(device)
    assert result.exit_code == 0, result.output
    copy = device / "LeStash" / "Typing an Ontology.pdf"
    assert copy.read_bytes() == b"%PDF-1.4 typing v1"
    assert not list((device / "LeStash").glob(".*"))
    with get_connection(test_db) as conn:
        place = item_place(conn, paper)
        (status,) = conn.execute(
            "SELECT status FROM sync_log WHERE source_type = 'kobo-files'"
        ).fetchone()
    assert place.path == "LeStash/Typing an Ontology.pdf" and place.copied_at
    assert place.text() == "Copied, waiting for the Kobo to import it"
    assert status == "completed"
    again = _copy(device)  # before the Kobo imports it: no second copy, by its record
    assert again.exit_code == 0 and "Nothing to copy" in again.output
    assert len(list((device / "LeStash").iterdir())) == 1


def test_once_imported_the_book_is_linked_and_shown_in_collections(device, test_db, paper) -> None:
    _copy(device)
    _import(device, test_db, 1)
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).text() == "On the Kobo"
        book = conn.execute(
            "SELECT from_id FROM item_links WHERE to_id = ? AND kind = 'alternate_of'",
            (paper,),
        ).fetchone()
        assert book is not None
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Learning')").lastrowid
        add_item(conn, cid, paper)
        set_shown(conn, cid, KOBO, True)
        conn.commit()
        assert set(kobo_books(conn, cid).values()) == {paper}
    assert "Nothing to copy" in _copy(device).output


def test_annotating_the_copy_keeps_the_link(device, test_db, paper) -> None:
    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Typing an Ontology.pdf").write_bytes(b"%PDF-1.4 typing v1 + ink")
    _import(device, test_db, 2)
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).on


def test_only_the_newest_version_is_copied(device, test_db, paper) -> None:
    newer = _pdf(test_db, b"%PDF-1.4 typing v2", "Typing an Ontology v2.pdf")
    with get_connection(test_db) as conn:
        link_revision(conn, newer, paper)
        conn.commit()
    assert _copy(device).exit_code == 0
    assert [p.name for p in (device / "LeStash").iterdir()] == ["Typing an Ontology v2.pdf"]


def test_a_file_already_on_the_kobo_is_never_overwritten(device, test_db, paper) -> None:
    taken = device / "LeStash" / "Typing an Ontology.pdf"
    taken.parent.mkdir()
    taken.write_bytes(b"%PDF someone else's")
    assert _copy(device).exit_code == 0
    assert taken.read_bytes() == b"%PDF someone else's"
    sha = hashlib.sha256(b"%PDF-1.4 typing v1").hexdigest()
    other = device / "LeStash" / f"Typing an Ontology ({sha[:8]}).pdf"
    assert other.read_bytes() == b"%PDF-1.4 typing v1"


def test_a_copy_sideloaded_another_way_is_not_copied_again(device, test_db, paper) -> None:
    research = device / "Research" / "Typing.pdf"
    research.parent.mkdir()
    research.write_bytes(b"%PDF-1.4 typing v1")
    _store({}, test_db).take(device, _at(1))
    result = _copy(device)
    assert result.exit_code == 0
    assert "on the Kobo as Research/Typing.pdf" in result.output
    assert not (device / "LeStash").exists()


def test_no_room_copies_nothing_and_says_why(device, test_db, paper, monkeypatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(100, 100, 0))
    result = _copy(device)
    assert result.exit_code == 1
    assert "not enough space" in result.output
    assert not (device / "LeStash").exists()
    with get_connection(test_db) as conn:
        assert "not enough space" in (item_place(conn, paper).error or "")


def test_dry_run_touches_nothing(device, test_db, paper) -> None:
    result = _copy(device, "--dry-run")
    assert result.exit_code == 0 and "to copy" in result.output
    assert not (device / "LeStash").exists()


def test_a_marked_item_without_a_pdf_is_reported(device, test_db) -> None:
    with get_connection(test_db) as conn:
        (item,) = conn.execute(
            "INSERT INTO items (source_type, source_id, content) VALUES ('note', 'n1', 'x')"
            " RETURNING id"
        ).fetchone()
        set_wanted(conn, item, KOBO, True)
        conn.commit()
    result = _copy(device)
    assert "has no PDF file" in result.output


def test_send_unsend_and_files(device, test_db) -> None:
    item = _pdf(test_db, b"%PDF-1.4 x", "X.pdf")
    assert "For the Kobo" in _cli("send", str(item)).output
    assert f"{item} X (you)" in _cli("files").output
    assert "Not on the Kobo" in _cli("unsend", str(item)).output
    assert "No item is asked for" in _cli("files").output
    assert _cli("send", "99999").exit_code == 1


def test_a_collection_of_an_older_version_shows_the_newest_copy(device, test_db, paper) -> None:
    newer = _pdf(test_db, b"%PDF-1.4 typing v2", "Typing an Ontology v2.pdf")
    with get_connection(test_db) as conn:
        link_revision(conn, newer, paper)
        set_wanted(conn, paper, KOBO, False)
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Learning')").lastrowid
        add_item(conn, cid, paper)  # the collection holds the first version
        set_shown(conn, cid, KOBO, True)
        conn.commit()
    _copy(device)
    _import(device, test_db, 1)
    with get_connection(test_db) as conn:
        books = kobo_books(conn, cid)
    assert list(books.values()) == [paper]
    assert next(iter(books)).endswith("LeStash/Typing an Ontology v2.pdf")


def test_a_copy_taken_off_the_kobo_stays_off_until_sent_again(device, test_db, paper) -> None:
    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _import(device, test_db, 2)
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).text().startswith("Taken off the Kobo")
    assert "Nothing to copy" in _copy(device).output
    assert "copied at the next plug-in" in _cli("send", str(paper)).output
    assert _copy(device).exit_code == 0
    assert (device / "LeStash" / "Typing an Ontology.pdf").is_file()


def test_a_request_before_the_removal_is_seen_returns_the_pdf(device, test_db, paper) -> None:
    """R-1.5: the request counts, even when LeStash hasn't yet seen the PDF leave."""
    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _cli("send", str(paper))  # requested before any plug-in has seen it gone
    _import(device, test_db, 2)
    assert _copy(device).exit_code == 0
    assert (device / "LeStash" / "Typing an Ontology.pdf").is_file()


def test_a_pdf_returned_unchanged_to_its_old_path_reads_as_on_the_kobo(
    device, test_db, paper
) -> None:
    """r5.1: the same bytes back at the same path leave the book no new version."""
    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _import(device, test_db, 2)
    _cli("send", str(paper))
    _copy(device)
    _import(device, test_db, 3)
    with get_connection(test_db) as conn:
        assert on_kobo(conn, paper)
        assert item_place(conn, paper).text() == "On the Kobo"
    assert "Nothing to copy" in _copy(device).output


def test_a_pdf_returned_while_an_import_failed_reads_as_on_the_kobo(device, test_db, paper) -> None:
    """r5.1, found again by the property test: removed and returned unchanged at a
    plug-in whose import failed, so no later import changes its book."""
    _copy(device)
    _import(device, test_db, 1)
    _cli("send", str(paper))
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _store({}, test_db).take(device, _at(2))  # the import fails
    _copy(device)
    _import(device, test_db, 3)
    with get_connection(test_db) as conn:
        assert on_kobo(conn, paper)


def test_a_request_while_the_pdf_is_there_is_done_with_at_the_plug_in(
    device, test_db, paper
) -> None:
    """R-1.3, R-1.5: no second copy; a later removal stays off until the next request."""
    _copy(device)
    _import(device, test_db, 1)
    _cli("send", str(paper))
    _import(device, test_db, 2)
    assert "Nothing to copy" in _copy(device).output
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _import(device, test_db, 3)
    assert "Nothing to copy" in _copy(device).output


def test_a_failed_copy_leaves_no_part_file(device, test_db, paper, monkeypatch) -> None:
    import lestash_kobo.files_cli as files

    monkeypatch.setattr(files, "_sha", lambda path: "0" * 64)
    result = _copy(device)
    assert result.exit_code == 1 and "doesn't match" in result.output
    assert list((device / "LeStash").iterdir()) == []


def test_a_copy_left_unfinished_by_a_stopped_run_is_replaced(device, test_db, paper) -> None:
    left = device / "LeStash" / ".Typing an Ontology.pdf.lestash-part"
    left.parent.mkdir()
    left.write_bytes(b"%PDF-1.4 typ")  # a run stopped mid-copy
    assert _copy(device).exit_code == 0
    assert [p.name for p in (device / "LeStash").iterdir()] == ["Typing an Ontology.pdf"]


def test_sent_again_after_being_taken_off_reads_as_copied(device, test_db, paper) -> None:
    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()
    _import(device, test_db, 2)
    _cli("send", str(paper))
    _copy(device)
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).text() == "Copied, waiting for the Kobo to import it"


def test_an_older_version_with_its_own_copy_shows_the_newest(device, test_db, paper) -> None:
    with get_connection(test_db) as conn:
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Learning')").lastrowid
        add_item(conn, cid, paper)
        set_shown(conn, cid, KOBO, True)
        conn.commit()
    _copy(device)  # the first version's copy
    _import(device, test_db, 1)
    newer = _pdf(test_db, b"%PDF-1.4 typing v2", "Typing an Ontology v2.pdf")
    with get_connection(test_db) as conn:
        link_revision(conn, newer, paper)
        conn.commit()
    _copy(device)
    _import(device, test_db, 2)
    with get_connection(test_db) as conn:
        books = kobo_books(conn, cid)
    assert list(books.values()) == [paper]
    assert next(iter(books)).endswith("LeStash/Typing an Ontology v2.pdf")


def test_a_copy_deleted_before_the_kobo_imported_it_stays_off(device, test_db, paper) -> None:
    _copy(device)
    (device / "LeStash" / "Typing an Ontology.pdf").unlink()  # deleted on the desktop
    _store({}, test_db).take(device, _at(5))
    result = _copy(device)
    assert "Nothing to copy" in result.output
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).text().startswith("Taken off the Kobo")
    _cli("unsend", str(paper))
    _cli("send", str(paper))
    assert _copy(device).exit_code == 0
    assert (device / "LeStash" / "Typing an Ontology.pdf").is_file()


def test_sending_twice_keeps_the_copy_record(device, test_db, paper) -> None:
    _copy(device)
    _cli("send", str(paper))  # already asked for: nothing forgotten
    with get_connection(test_db) as conn:
        assert item_place(conn, paper).copied_at


def test_a_collection_counts_its_pdfs_to_copy_then_copied_then_on_the_kobo(device, test_db) -> None:
    item = _pdf(test_db, b"%PDF-1.4 sagas", "Sagas.pdf")
    with get_connection(test_db) as conn:
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Saga reading set')").lastrowid
        assert cid is not None
        add_item(conn, cid, item)
        set_shown(conn, cid, KOBO, True)
        conn.commit()

    def status():
        with get_connection(test_db) as conn:
            st = kobo_status(conn, cid, test_db)
        assert st is not None
        return st.on_kobo, st.to_copy, st.copied, st.text()

    assert status() == (0, 1, 0, "0 on the Kobo · 1 to copy at the next plug-in")
    _copy(device)  # 0 to copy as soon as the copy is made (#468)
    assert status() == (0, 0, 1, "0 on the Kobo · 1 copied, imported when you eject")
    _import(device, test_db, 1)  # linked: it now counts on the Kobo once the list is written
    assert status()[1:3] == (0, 0)


def test_a_pdf_whose_file_is_lost_is_not_counted_to_copy(device, test_db) -> None:
    """The plug-in can't copy it, so the count would never go down (#468 review r1.1)."""
    from lestash.core.item_places import pdf_of

    item = _pdf(test_db, b"%PDF-1.4 lost", "Lost.pdf")
    with get_connection(test_db) as conn:
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Lost')").lastrowid
        assert cid is not None
        add_item(conn, cid, item)
        set_shown(conn, cid, KOBO, True)
        conn.commit()
        found = pdf_of(conn, test_db, item)
        assert found is not None
        found[0].unlink()
        st = kobo_status(conn, cid, test_db)
    assert st is not None and (st.to_copy, st.copied) == (0, 0)


def test_a_collection_counts_a_removed_pdf_to_copy_once_requested(device, test_db) -> None:
    """R-1.5 (#473): a removed PDF counts to copy only after you request it again."""
    item = _pdf(test_db, b"%PDF-1.4 sagas", "Sagas.pdf")
    with get_connection(test_db) as conn:
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Saga reading set')").lastrowid
        assert cid is not None
        add_item(conn, cid, item)
        set_shown(conn, cid, KOBO, True)
        conn.commit()

    def counts():
        with get_connection(test_db) as conn:
            st = kobo_status(conn, cid, test_db)
        assert st is not None
        return st.to_copy, st.copied

    _copy(device)
    _import(device, test_db, 1)
    (device / "LeStash" / "Sagas.pdf").unlink()
    _import(device, test_db, 2)
    _copy(device)  # sees it gone: it stays off
    assert counts() == (0, 0)
    _cli("send", str(item))
    assert counts() == (1, 0)
