"""Reading on the Kobo over a sequence of plug-ins (#471): a copy is matched by its copy
record, each annotated state becomes its paper's next PDF version, and a paper is never
copied twice. Each test names the rule of docs/behaviours/kobo-reading.md it checks."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from lestash.core.collections import KOBO, add_item, kobo_books, set_shown
from lestash.core.database import get_connection
from lestash.core.item_places import item_place, pdf_of, record_copy, set_wanted
from lestash.core.pdfs import add_pdf
from lestash.core.sync import SyncStore
from lestash_kobo import KoboSource
from lestash_kobo.annotated import apply_annotated_states
from lestash_kobo.source import _store
from typer.testing import CliRunner

CLEAN = b"%PDF-1.4 sagas, clean"
INKED = b"%PDF-1.4 sagas, with ink"
MORE_INK = b"%PDF-1.4 sagas, with more ink"
COPY = "LeStash/Sagas.pdf"


def _at(minute: int) -> datetime:
    return datetime(2026, 12, 6, 6, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
def copy_clock(test_db, monkeypatch):
    """A copy is made just after the newest snapshot, as at a plug-in."""
    import lestash_kobo.files_cli as files

    def now() -> str:
        latest = _store({}, test_db).latest()
        when = latest.taken_at + timedelta(seconds=30) if latest else _at(0)
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")

    monkeypatch.setattr(files, "now_text", now)


@pytest.fixture
def paper(test_db) -> int:
    with get_connection(test_db) as conn:
        item = add_pdf(conn, test_db, CLEAN, "Sagas.pdf", extract=False).item_id
        set_wanted(conn, item, KOBO, True)
        conn.commit()
    return item


def _cli(*args: str):
    result = CliRunner().invoke(KoboSource().get_commands(), list(args))
    return SimpleNamespace(exit_code=result.exit_code, output=" ".join(result.output.split()))


def _plug_in(device: Path, test_db, minute: int) -> None:
    """One plug-in, in the unit's order: snapshot, import with annotated states, then
    copy files."""
    _store({}, test_db).take(device, _at(minute))
    with get_connection(test_db) as conn:
        SyncStore(conn, "kobo").run(KoboSource().sync({}))
        apply_annotated_states(conn, test_db)
    assert _cli("copy-files", "--root", str(device)).exit_code == 0


def _draw(device: Path, data: bytes) -> None:
    (device / COPY).write_bytes(data)


def _versions(conn, paper: int) -> list[str]:
    """The paper's PDF versions, oldest first, as their bytes."""
    rows = conn.execute(
        "SELECT media_type, sha256, local_path FROM item_media WHERE item_id = ?"
        " AND media_type IN ('source_pdf', 'source_pdf_version')"
        " ORDER BY media_type = 'source_pdf', position, id",
        (paper,),
    ).fetchall()
    media = Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent / "media"
    out = []
    for _, _, local in rows:
        out.append((media / local).read_bytes())
    return out


def _annotated(conn, paper: int) -> list[int]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT json_extract(details, '$.version') FROM activities"
            " WHERE item_id = ? AND verb = 'annotated' ORDER BY occurred_at",
            (paper,),
        )
    ]


def _files(device: Path) -> list[str]:
    return sorted(p.name for p in (device / "LeStash").iterdir())


def test_drawn_on_before_lestash_saw_it_is_still_its_papers_copy(device, test_db, paper) -> None:
    """R-1.3, R-1.6, R-2.2, R-2.5: the 6 Dec 2026 case. The copy is drawn on between
    plug-ins, so LeStash first sees it annotated."""
    _plug_in(device, test_db, 1)  # copied
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    _plug_in(device, test_db, 3)
    assert _files(device) == ["Sagas.pdf"]  # never copied again
    with get_connection(test_db) as conn:
        assert _versions(conn, paper) == [CLEAN, INKED]  # clean original kept as version 1
        assert pdf_of(conn, test_db, paper)[0].read_bytes() == INKED
        assert _annotated(conn, paper) == [2]


def test_each_new_annotated_state_is_the_next_version(device, test_db, paper) -> None:
    """R-2.3, R-2.6: seen clean first, then drawn on twice."""
    _plug_in(device, test_db, 1)
    _plug_in(device, test_db, 2)  # seen clean: no version
    _draw(device, INKED)
    _plug_in(device, test_db, 3)
    _draw(device, MORE_INK)
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert _versions(conn, paper) == [CLEAN, INKED, MORE_INK]
        assert _annotated(conn, paper) == [2, 3]


def test_a_plug_in_with_no_change_adds_no_version(device, test_db, paper) -> None:
    """R-2.4."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    _plug_in(device, test_db, 3)
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert len(_versions(conn, paper)) == 2
        assert _annotated(conn, paper) == [2]
        again = apply_annotated_states(conn, test_db)
    assert again.states == 0 and again.versions == 0


def test_a_paper_is_in_its_collection_at_the_second_plug_in(device, test_db, paper) -> None:
    """R-1.1: copied at the first plug-in, imported at its eject, listed at the second,
    as the import runs before the collections are written."""
    with get_connection(test_db) as conn:
        cid = conn.execute("INSERT INTO collections (name) VALUES ('Saga reading set')").lastrowid
        add_item(conn, cid, paper)
        set_shown(conn, cid, KOBO, True)
        conn.commit()
    _plug_in(device, test_db, 1)
    with get_connection(test_db) as conn:
        assert kobo_books(conn, cid) == {}
    _draw(device, INKED)
    _store({}, test_db).take(device, _at(2))
    with get_connection(test_db) as conn:
        SyncStore(conn, "kobo").run(KoboSource().sync({}))
        assert set(kobo_books(conn, cid).values()) == {paper}


def test_the_kobo_gets_the_latest_version(device, test_db, paper) -> None:
    """R-2.7: a copy taken off and asked for again goes as the annotated version."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    (device / COPY).unlink()
    _plug_in(device, test_db, 3)  # seen gone
    with get_connection(test_db) as conn:
        set_wanted(conn, paper, KOBO, False)
        set_wanted(conn, paper, KOBO, True)
        conn.commit()
    assert _cli("copy-files", "--root", str(device)).exit_code == 0
    assert (device / COPY).read_bytes() == INKED


def test_no_item_per_mark(device, test_db, paper) -> None:
    """R-2.8."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    with get_connection(test_db) as conn:
        (marks,) = conn.execute(
            "SELECT COUNT(*) FROM items WHERE source_type = 'pdf_annotation'"
        ).fetchone()
    assert marks == 0


def test_the_cli_reports_versions(device, test_db, paper) -> None:
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _store({}, test_db).take(device, _at(2))
    with get_connection(test_db) as conn:
        SyncStore(conn, "kobo").run(KoboSource().sync({}))
    result = _cli("annotated")
    assert result.exit_code == 0, result.output
    assert "1 new PDF versions on 1 papers" in result.output


def test_asking_again_while_the_copy_is_there_keeps_its_record(device, test_db, paper) -> None:
    """R-1.3: found by the property test. Stopping and starting to ask for a paper whose
    copy is still on the Kobo used to forget the copy, so a drawn-on copy was copied again."""
    _plug_in(device, test_db, 1)
    with get_connection(test_db) as conn:
        set_wanted(conn, paper, KOBO, False)
        set_wanted(conn, paper, KOBO, True)
        conn.commit()
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    _plug_in(device, test_db, 3)
    assert _files(device) == ["Sagas.pdf"]


def test_a_state_missing_from_the_store_waits_for_its_file(device, test_db, paper) -> None:
    """R-2.1, R-2.3: a state whose file is gone stops that book's states until it is back,
    so none is lost and none comes out of order."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _store({}, test_db).take(device, _at(2))
    with get_connection(test_db) as conn:
        SyncStore(conn, "kobo").run(KoboSource().sync({}))
    blob = _store({}, test_db).blob_path(hashlib.sha256(INKED).hexdigest())
    held = blob.read_bytes()
    blob.unlink()
    with get_connection(test_db) as conn:
        waiting = apply_annotated_states(conn, test_db)
        assert waiting.missing and waiting.versions == 0
        blob.write_bytes(held)
        back = apply_annotated_states(conn, test_db)
        assert back.versions == 1
        assert _versions(conn, paper) == [CLEAN, INKED]


def test_a_book_linked_to_two_items_goes_to_the_one_it_was_copied_from(device, test_db) -> None:
    """A copy also linked to another item, here one with a lower id, gives its versions to
    the item LeStash copied, by its copy record."""
    with get_connection(test_db) as conn:
        other = add_pdf(conn, test_db, b"%PDF-1.4 another paper", "Other.pdf", extract=False)
        paper = add_pdf(conn, test_db, CLEAN, "Sagas.pdf", extract=False).item_id
        set_wanted(conn, paper, KOBO, True)
        conn.commit()
    assert other.item_id < paper
    _plug_in(device, test_db, 1)
    _plug_in(device, test_db, 2)
    with get_connection(test_db) as conn:
        book = conn.execute(
            "SELECT from_id FROM item_links WHERE to_id = ? AND kind = 'alternate_of'", (paper,)
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO item_links (from_id, to_id, kind, origin, status)"
            " VALUES (?, ?, 'alternate_of', 'linker:sha256', 'confirmed')",
            (book, other.item_id),
        )
        conn.commit()
    _draw(device, INKED)
    _plug_in(device, test_db, 3)
    with get_connection(test_db) as conn:
        assert _versions(conn, paper) == [CLEAN, INKED]
        assert _versions(conn, other.item_id) == [b"%PDF-1.4 another paper"]


def test_a_path_used_again_belongs_to_the_new_copy(device, test_db, paper) -> None:
    """Review round 1 (r2.1): a copy taken off, then another item of the same title copied
    to the same path. The new copy's states go to the new item, and only states seen
    since it was copied."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)  # Sagas v1 annotated: its version 2
    (device / COPY).unlink()
    with get_connection(test_db) as conn:
        set_wanted(conn, paper, KOBO, False)
        second = add_pdf(
            conn, test_db, b"%PDF-1.4 sagas, second edition", "Sagas.pdf", extract=False
        )
        set_wanted(conn, second.item_id, KOBO, True)
        conn.commit()
    _plug_in(device, test_db, 3)  # seen gone; the second edition copied to the same path
    assert (device / COPY).read_bytes() == b"%PDF-1.4 sagas, second edition"
    _draw(device, b"%PDF-1.4 sagas, second edition, with ink")
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert _versions(conn, second.item_id) == [
            b"%PDF-1.4 sagas, second edition",
            b"%PDF-1.4 sagas, second edition, with ink",
        ]
        assert _versions(conn, paper) == [CLEAN, INKED]
        # r3.1: the first paper no longer reads as on the Kobo, and asked for again it is
        # copied again, beside the second edition
        assert not item_place(conn, paper).on
        set_wanted(conn, paper, KOBO, True)
        conn.commit()
    assert _cli("copy-files", "--root", str(device)).exit_code == 0
    assert len(_files(device)) == 2


def test_a_path_used_again_after_a_clean_copy_links_only_the_new_copy(
    device, test_db, paper
) -> None:
    """Review round 4 (r4.1): the first copy was seen clean, so its bytes stay among the
    book's files. Only the copy record links a file LeStash copied, so later imports
    don't link the first paper back."""
    _plug_in(device, test_db, 1)
    _plug_in(device, test_db, 2)  # seen clean
    (device / COPY).unlink()
    with get_connection(test_db) as conn:
        set_wanted(conn, paper, KOBO, False)
        second = add_pdf(
            conn, test_db, b"%PDF-1.4 sagas, second edition", "Sagas.pdf", extract=False
        )
        set_wanted(conn, second.item_id, KOBO, True)
        conn.commit()
    for minute in (3, 4, 5):  # seen gone and copied; imported; imported again
        _plug_in(device, test_db, minute)
    with get_connection(test_db) as conn:
        linked = {
            r[0]
            for r in conn.execute(
                "SELECT to_id FROM item_links WHERE kind = 'alternate_of' AND status = 'confirmed'"
            )
        }
        assert linked == {second.item_id}
        assert not item_place(conn, paper).on


SECOND = "LeStash/Sagas (10b1467d).pdf"


def _second_clean_copy(device: Path, test_db, paper: int, minute: int) -> None:
    """The 8 Dec 2026 case (#491): code from before #473 copies the paper again, clean,
    beside the annotated copy. Its copy record names the second file."""
    (device / SECOND).write_bytes(CLEAN)
    when = (_at(minute) + timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(test_db) as conn:
        record_copy(conn, paper, KOBO, SECOND, hashlib.sha256(CLEAN).hexdigest(), when)
        conn.commit()


def _books_of(conn, paper: int) -> int:
    (n,) = conn.execute(
        "SELECT COUNT(*) FROM item_links WHERE to_id = ? AND kind = 'alternate_of'"
        " AND status = 'confirmed'",
        (paper,),
    ).fetchone()
    return n


def test_a_second_clean_copy_adds_no_version(device, test_db, paper) -> None:
    """R-2.1, R-2.3, R-2.4 (#491): a second copy's state with the bytes LeStash copied to
    it, by its copy record, was never drawn on. It adds no version and no activity, and
    the annotated PDF stays current."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)  # version 2, annotated
    _second_clean_copy(device, test_db, paper, 2)
    _plug_in(device, test_db, 3)  # the second copy is seen, clean
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert _books_of(conn, paper) == 2
        assert _versions(conn, paper) == [CLEAN, INKED]
        assert pdf_of(conn, test_db, paper)[0].read_bytes() == INKED
        assert _annotated(conn, paper) == [2]
        again = apply_annotated_states(conn, test_db)
    assert again.states == 0 and again.versions == 0


def test_pen_notes_on_the_second_copy_are_the_next_version(device, test_db, paper) -> None:
    """R-2.3 (#491): the second copy, drawn on later, gives the paper its next version."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    _second_clean_copy(device, test_db, paper, 2)
    _plug_in(device, test_db, 3)
    (device / SECOND).write_bytes(MORE_INK)
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert _versions(conn, paper) == [CLEAN, INKED, MORE_INK]
        assert pdf_of(conn, test_db, paper)[0].read_bytes() == MORE_INK
        assert _annotated(conn, paper) == [2, 3]


def test_a_copy_back_to_an_earlier_annotated_state_is_the_next_version(
    device, test_db, paper
) -> None:
    """R-2.3 (#491 review round 1): bytes equal to an earlier annotated version, not the
    current one, are a newer annotated state, so they become the current PDF."""
    _plug_in(device, test_db, 1)
    _draw(device, INKED)
    _plug_in(device, test_db, 2)
    _draw(device, MORE_INK)
    _plug_in(device, test_db, 3)
    _draw(device, INKED)
    _plug_in(device, test_db, 4)
    with get_connection(test_db) as conn:
        assert _versions(conn, paper) == [CLEAN, INKED, MORE_INK, INKED]
        assert pdf_of(conn, test_db, paper)[0].read_bytes() == INKED
        assert _annotated(conn, paper) == [2, 3, 4]
