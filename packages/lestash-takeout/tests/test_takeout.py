"""Tests for the Takeout plugin: Drive listing, per-zip state committed with the items."""

import errno
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httplib2
import pytest
import typer
from googleapiclient.errors import HttpError
from lestash.cli import sources as sources_cli
from lestash.core import paths
from lestash.core.database import get_checkpoints, get_connection
from lestash.importers import IMPORTER_VERSION
from lestash_takeout import source

NB = "Takeout/NotebookLM/Planning"
NOTEBOOK = {
    f"{NB}/Planning.json": json.dumps({"title": "Planning"}),
    f"{NB}/Notes/Plan A.html": "<p>first plan</p>",
}


def _zip(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return path


class FakeDrive:
    """Just enough of the Drive v3 client for the plugin."""

    def __init__(self, files: list[dict[str, Any]], blobs: dict[str, Path]) -> None:
        self._files, self.blobs = files, blobs

    def files(self):
        return self

    def list(self, **kwargs):
        self.query = kwargs["q"]
        return _Exec({"files": self._files})


class _Exec:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


def _file(fid: str, name: str) -> dict[str, Any]:
    return {"id": fid, "name": name, "size": "10", "createdTime": "2026-03-01"}


@pytest.fixture
def drive(tmp_path, monkeypatch):
    """A fake Drive with a NotebookLM zip (f1) and a photos-only zip (f2)."""
    service = FakeDrive(
        [_file("f1", "takeout-1-001.zip"), _file("f2", "takeout-1-002.zip"), _file("f3", "x.tgz")],
        {
            "f1": _zip(tmp_path / "good.zip", NOTEBOOK),
            "f2": _zip(tmp_path / "junk.zip", {"Takeout/Photos/a.jpg": "x"}),
        },
    )
    service.downloaded = []

    def fake_download(svc, file_id, dest):
        dest.write_bytes(svc.blobs[file_id].read_bytes())
        svc.downloaded.append(dest)
        return dest

    monkeypatch.setattr(source, "download", fake_download)
    monkeypatch.setattr(source, "_drive_service", lambda: service)
    monkeypatch.setattr(sources_cli, "load_plugins", lambda: {"takeout": source.TakeoutSource()})
    return service


def _sync(fails: bool = False) -> None:
    """Run the CLI sync, which exits 1 when the sync failed (#209)."""
    if not fails:
        sources_cli.sync_source(source_name="takeout", all_sources=False)
        return
    with pytest.raises(typer.Exit) as exc:
        sources_cli.sync_source(source_name="takeout", all_sources=False)
    assert exc.value.exit_code == 1


def _items(test_db) -> list[str]:
    with get_connection(test_db) as conn:
        return [r[0] for r in conn.execute("SELECT source_id FROM items ORDER BY source_id")]


def _state(test_db) -> dict[str, dict]:
    with get_connection(test_db) as conn:
        return get_checkpoints(conn, "takeout")


def _last_sync(test_db) -> tuple[str, str | None]:
    with get_connection(test_db) as conn:
        return tuple(
            conn.execute(
                "SELECT status, error_message FROM sync_log ORDER BY id DESC LIMIT 1"
            ).fetchone()
        )


def test_sync_uses_the_callers_database_not_the_default(test_db, drive, monkeypatch) -> None:
    """The done-zip state and the file store come from the CLI's config (#231)."""
    from lestash.testing import forbid_default_config

    forbid_default_config(monkeypatch, test_db, allowed=1)  # the CLI's own load
    _sync()
    assert _items(test_db) == [NB, f"{NB}/Notes/Plan A.html"]
    # The second sync reads the state the first stored: nothing is downloaded again
    drive.downloaded.clear()
    forbid_default_config(monkeypatch, test_db, allowed=1)
    _sync()
    assert drive.downloaded == []
    assert not paths.legacy_dir().exists() and not paths.data_dir().exists()


def test_sync_imports_new_zips_once_and_deletes_downloads(test_db, drive) -> None:
    _sync()
    assert _items(test_db) == [NB, f"{NB}/Notes/Plan A.html"]
    assert "'me' in owners" in drive.query
    # .tgz ignored; both zips downloaded and their temp copies removed
    assert [p.name for p in drive.downloaded] == ["takeout-1-001.zip", "takeout-1-002.zip"]
    assert not any(p.exists() for p in drive.downloaded)

    state = _state(test_db)
    assert state["f1"]["status"] == "imported" and state["f1"]["items"] == 2
    assert state["f2"]["status"] == "unrecognized"
    assert state["f2"]["importer_version"] == IMPORTER_VERSION

    # Second sync: nothing new to download
    drive.downloaded.clear()
    _sync()
    assert drive.downloaded == []

    # Forget one: it's imported again
    assert source.forget("f1")
    _sync()
    assert [p.name for p in drive.downloaded] == ["takeout-1-001.zip"]


def test_kill_after_a_zip_keeps_its_items_and_its_record(test_db, drive, monkeypatch) -> None:
    def download(svc, file_id, dest):
        if file_id == "f2":
            raise KeyboardInterrupt("killed while downloading the next zip")
        dest.write_bytes(svc.blobs[file_id].read_bytes())
        return dest

    monkeypatch.setattr(source, "download", download)
    with pytest.raises(KeyboardInterrupt):
        _sync()
    # Zip 1's items and its record were committed together
    assert set(_state(test_db)) == {"f1"}
    assert NB in _items(test_db)


def test_kill_inside_a_zip_leaves_no_record(test_db, drive, monkeypatch) -> None:
    real_parse = source.parse_zip

    class Explode(list):
        def __iter__(self):
            yield self[0]
            raise KeyboardInterrupt("killed half-way through the zip's items")

    def parse(path):
        items, kind = real_parse(path)
        return Explode(items), kind

    monkeypatch.setattr(source, "parse_zip", parse)
    with pytest.raises(KeyboardInterrupt):
        _sync()
    # Items may be committed in chunks before the record; the zip is imported again
    assert _state(test_db) == {}
    assert _items(test_db) == []


def _http_error(status: int, content: bytes = b"{}") -> HttpError:
    return HttpError(httplib2.Response({"status": status}), content)


def test_a_zip_gone_from_drive_does_not_stop_the_others_but_fails_the_sync(
    test_db, drive, monkeypatch
) -> None:
    real = source.download

    def download(svc, file_id, dest):
        if file_id == "f1":
            raise _http_error(404)
        return real(svc, file_id, dest)

    monkeypatch.setattr(source, "download", download)
    _sync(fails=True)
    state = _state(test_db)
    assert state["f1"]["status"] == "failed" and state["f1"]["attempts"] == 1
    assert state["f2"]["status"] == "unrecognized"
    status, error = _last_sync(test_db)
    assert status == "failed"
    assert "takeout-1-001.zip" in error


@pytest.mark.parametrize(
    "error",
    [
        ConnectionError("connection reset"),
        OSError(errno.ENOSPC, "No space left on device"),
        _http_error(503),
        _http_error(403, b'{"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}'),
        _http_error(403, b'{"error": {"errors": [{"reason": "downloadQuotaExceeded"}]}}'),
    ],
    ids=["network", "disk-full", "drive-5xx", "rate-limit", "download-quota"],
)
def test_a_systemic_download_error_stops_the_sync_and_counts_no_attempt(
    test_db, drive, monkeypatch, error
) -> None:
    """Sign-in, network, Drive or disk errors would fail every zip: none uses up retries."""

    def download(svc, file_id, dest):
        svc.downloaded.append(dest)
        raise error

    monkeypatch.setattr(source, "download", download)
    for _ in range(source.MAX_ATTEMPTS):
        drive.downloaded.clear()
        _sync(fails=True)
        # Stopped at the first zip: the second isn't tried
        assert [p.name for p in drive.downloaded] == ["takeout-1-001.zip"]
        assert _state(test_db) == {}
        status, message = _last_sync(test_db)
        assert status == "failed" and "takeout-1-001.zip" in message

    assert [f["name"] for f in source.pending_zips(drive, _state(test_db))] == [
        "takeout-1-001.zip",
        "takeout-1-002.zip",
    ]


def test_a_systemic_error_after_a_bad_zip_reports_both(test_db, drive, monkeypatch) -> None:
    def download(svc, file_id, dest):
        raise _http_error(404) if file_id == "f1" else ConnectionError("offline")

    monkeypatch.setattr(source, "download", download)
    _sync(fails=True)
    assert set(_state(test_db)) == {"f1"}
    status, message = _last_sync(test_db)
    assert status == "failed" and "offline" in message and "takeout-1-001.zip" in message


def test_a_zip_that_fails_to_parse_is_retried_then_given_up(test_db, drive, monkeypatch) -> None:
    real_parse = source.parse_zip

    def parse(path):
        if path.name == "takeout-1-001.zip":
            raise KeyError("parser bug")
        return real_parse(path)

    monkeypatch.setattr(source, "parse_zip", parse)
    for attempt in range(1, source.MAX_ATTEMPTS + 1):
        drive.downloaded.clear()
        _sync(fails=True)
        assert "takeout-1-001.zip" in [p.name for p in drive.downloaded]
        assert _state(test_db)["f1"]["attempts"] == attempt
        assert _last_sync(test_db)[0] == "failed"

    # Given up: not downloaded again, and the sync completes
    drive.downloaded.clear()
    _sync()
    assert drive.downloaded == []
    assert _last_sync(test_db) == ("completed", None)
    assert "gave up" in source.describe_failure(_state(test_db)["f1"])

    # forget resets it
    monkeypatch.setattr(source, "parse_zip", real_parse)
    assert source.forget("f1")
    _sync()
    assert _state(test_db)["f1"]["status"] == "imported"
    assert _last_sync(test_db) == ("completed", None)


@pytest.mark.parametrize(
    ("record", "done"),
    [
        (None, False),
        ({"status": "imported", "importer_version": 1}, True),
        ({"status": "unrecognized", "importer_version": 1}, False),  # retried by a newer importer
        ({"status": "unrecognized", "importer_version": IMPORTER_VERSION}, True),
        ({"status": "failed", "attempts": 1, "importer_version": IMPORTER_VERSION}, False),
        ({"status": "failed", "attempts": 3, "importer_version": IMPORTER_VERSION}, True),
        ({"status": "failed", "attempts": 3, "importer_version": 1}, False),  # newer importer
    ],
)
def test_is_done(record, done) -> None:
    assert source.is_done(record) is done


def test_no_google_signin_yields_nothing(monkeypatch) -> None:
    def no_creds():
        raise ValueError("No valid Google credentials")

    monkeypatch.setattr(source, "_drive_service", no_creds)
    assert list(source.TakeoutSource().sync({})) == []


def test_a_truncated_download_is_a_failure_not_unrecognized(test_db, drive, monkeypatch) -> None:
    real = source.download

    def truncated(svc, file_id, dest):
        real(svc, file_id, dest)
        if file_id == "f1":
            data = dest.read_bytes()
            dest.write_bytes(data[: len(data) // 2])
        return dest

    monkeypatch.setattr(source, "download", truncated)
    _sync(fails=True)
    state = _state(test_db)
    assert state["f1"]["status"] == "failed"  # retried next time
    assert state["f2"]["status"] == "unrecognized"


def test_a_zip_too_big_for_the_disk_is_skipped_and_the_others_import(
    test_db, drive, monkeypatch
) -> None:
    drive._files[0]["size"] = str(50 * 10**9)  # f1: far more than is free
    monkeypatch.setattr(source.shutil, "disk_usage", lambda path: SimpleNamespace(free=10**9))
    _sync(fails=True)
    state = _state(test_db)
    assert "f1" not in state  # no attempt counted: retried once there is room
    assert drive.downloaded and all("001" not in p.name for p in drive.downloaded)
    assert state["f2"]["status"] == "unrecognized"  # the smaller zip still ran
    status, error = _last_sync(test_db)
    assert status == "failed"
    assert "takeout-1-001.zip" in error and "GB free" in error


ART = f"{NB}/Artifacts"


def datetime_now_iso() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


def _drive_of(monkeypatch, parts: dict[str, tuple[str, Path]]) -> FakeDrive:
    """A fake Drive holding ``parts``: {file id: (zip name, local zip)}."""
    service = FakeDrive(
        [_file(fid, name) for fid, (name, _) in parts.items()],
        {fid: path for fid, (_, path) in parts.items()},
    )
    service.downloaded = []

    def fake_download(svc, file_id, dest):
        dest.write_bytes(svc.blobs[file_id].read_bytes())
        svc.downloaded.append(dest)
        return dest

    monkeypatch.setattr(source, "download", fake_download)
    monkeypatch.setattr(source, "_drive_service", lambda: service)
    monkeypatch.setattr(sources_cli, "load_plugins", lambda: {"takeout": source.TakeoutSource()})
    return service


def _artifact_media(test_db) -> dict[str, list[str]]:
    with get_connection(test_db) as conn:
        rows = conn.execute(
            "SELECT i.title, m.alt_text FROM items i JOIN item_media m ON m.item_id = i.id "
            "WHERE json_extract(i.metadata, '$.type') = 'artifact' ORDER BY i.title, m.alt_text"
        ).fetchall()
    out: dict[str, list[str]] = {}
    for title, alt in rows:
        out.setdefault(title, []).append(alt)
    return out


def test_one_requests_parts_are_one_export() -> None:
    names = ["takeout-20260323T221713Z-001.zip", "takeout-20260323T221713Z-3-002.zip"]
    assert {source.export_key({"name": n}) for n in names} == {
        "notebooklm:takeout-20260323T221713Z"
    }
    assert source.export_key({"name": "takeout-9-001.zip"}) == "notebooklm:takeout-9"


def test_a_file_waits_for_its_own_description_in_a_later_part(
    test_db, tmp_path, monkeypatch
) -> None:
    """ "Talk 2.wav" fits "Talk" by its name's start; its own description is in part two.
    A media row once written stays, so the file waits for the last part."""
    talk = {"title": "Talk", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    talk2 = {"title": "Talk 2", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20260101T000000Z-001.zip",
                _zip(
                    tmp_path / "a.zip",
                    {
                        **NOTEBOOK,
                        f"{ART}/Talk metadata.json": json.dumps(talk),
                        f"{ART}/Talk.wav": "one",
                        f"{ART}/Talk 2.wav": "two",
                    },
                ),
            ),
            "b": (
                "takeout-20260101T000000Z-002.zip",
                _zip(tmp_path / "b.zip", {f"{ART}/Talk 2 metadata.json": json.dumps(talk2)}),
            ),
        },
    )
    _sync()
    assert _artifact_media(test_db) == {"Talk": ["Talk.wav"], "Talk 2": ["Talk 2.wav"]}


def test_a_last_part_with_nothing_else_completes_the_waiting_files(
    test_db, tmp_path, monkeypatch
) -> None:
    deck = {"title": "Deck", "type": "ARTIFACT_TYPE_SLIDES"}
    service = _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20260101T000000Z-001.zip",
                _zip(
                    tmp_path / "a.zip",
                    {
                        **NOTEBOOK,
                        f"{ART}/Deck metadata.json": json.dumps(deck),
                        f"{ART}/Deck shortened.pdf": "%PDF",  # matches only by its start
                    },
                ),
            ),
        },
    )
    later = ("takeout-20260101T000000Z-002.zip", _zip(tmp_path / "b.zip", {"Takeout/x.jpg": "x"}))
    service._files.append(_file("b", later[0]))
    service.blobs["b"] = later[1]
    _sync()
    assert _artifact_media(test_db) == {"Deck": ["Deck shortened.pdf"]}
    assert _state(test_db)["b"]["status"] == "unrecognized"


def test_a_file_store_that_cannot_be_written_stops_the_sync_and_records_nothing(
    test_db, tmp_path, monkeypatch
) -> None:
    from lestash.core.blobs import BlobStore

    deck = {"title": "Deck", "type": "ARTIFACT_TYPE_SLIDES"}
    _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20260101T000000Z-001.zip",
                _zip(
                    tmp_path / "a.zip",
                    {
                        **NOTEBOOK,
                        f"{ART}/Deck metadata.json": json.dumps(deck),
                        f"{ART}/D.png": "x",
                    },
                ),
            )
        },
    )

    def full(self, stream):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(BlobStore, "put_stream", full)
    _sync(fails=True)
    assert "a" not in _state(test_db)  # no attempt counted
    assert "file store" in (_last_sync(test_db)[1] or "")


def test_artifacts_spread_over_parts_are_completed_by_the_last_part(
    test_db, tmp_path, monkeypatch
) -> None:
    """A notebook's artifact files span the export's parts, and the sync has one part on
    disk at a time: the kept index carries what the first part held (#217)."""
    deck = {"title": "Deck", "type": "ARTIFACT_TYPE_SLIDES"}
    audio = {"title": "Talk", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    service = FakeDrive(
        [_file("p1", "takeout-9-001.zip"), _file("p2", "takeout-9-002.zip")],
        {
            "p1": _zip(
                tmp_path / "one.zip",
                {
                    **NOTEBOOK,
                    f"{ART}/Deck metadata.json": json.dumps(deck),
                    f"{ART}/Deck/Deck_-_Slide_1": "slide one",
                    f"{ART}/Talk.wav": "RIFF talk",  # its description is in part two
                },
            ),
            "p2": _zip(
                tmp_path / "two.zip",
                {
                    f"{ART}/Deck/Deck_-_Slide_2": "slide two",
                    f"{ART}/Talk metadata.json": json.dumps(audio),
                },
            ),
        },
    )
    service.downloaded = []

    def fake_download(svc, file_id, dest):
        dest.write_bytes(svc.blobs[file_id].read_bytes())
        svc.downloaded.append(dest)
        return dest

    monkeypatch.setattr(source, "download", fake_download)
    monkeypatch.setattr(source, "_drive_service", lambda: service)
    monkeypatch.setattr(sources_cli, "load_plugins", lambda: {"takeout": source.TakeoutSource()})
    _sync()

    def artifacts() -> dict[str, tuple]:
        with get_connection(test_db) as conn:
            rows = conn.execute(
                "SELECT i.title, p.source_id, count(m.id) FROM items i "
                "LEFT JOIN items p ON p.id = i.parent_id "
                "LEFT JOIN item_media m ON m.item_id = i.id "
                "WHERE json_extract(i.metadata, '$.type') = 'artifact' GROUP BY i.id"
            ).fetchall()
        return {r[0]: (r[1], r[2]) for r in rows}

    assert artifacts() == {"Deck": (NB, 2), "Talk": (NB, 1)}
    state = _state(test_db)
    assert set(state["notebooklm:takeout-9"]["files"]) == {
        f"{ART}/Deck/Deck_-_Slide_1",
        f"{ART}/Deck/Deck_-_Slide_2",
        f"{ART}/Talk.wav",
    }
    assert state["p1"]["status"] == state["p2"]["status"] == "imported"
    # The next sync downloads nothing and changes nothing
    service.downloaded.clear()
    _sync()
    assert service.downloaded == [] and artifacts() == {"Deck": (NB, 2), "Talk": (NB, 1)}
    # A later sync of a part alone (forgotten) still has the other part's files
    source.forget("p2")
    _sync()
    assert artifacts() == {"Deck": (NB, 2), "Talk": (NB, 1)}


def _long_titled_parts(tmp_path) -> tuple[dict, Path, str]:
    """A description cut a byte shorter than its file: they never match exactly."""
    title = "Continual Learning Without Forgetting Old Tasks Ever"
    desc = {"title": title, "type": "ARTIFACT_TYPE_INFOGRAPHIC"}
    one = _zip(
        tmp_path / "a.zip",
        {
            **NOTEBOOK,
            f"{ART}/Continual Learning Without Forgetting Old Ta.json": json.dumps(desc),
            f"{ART}/Continual Learning Without Forgetting Old Tas.png": "png",
        },
    )
    return desc, one, title


def test_an_export_whose_last_part_is_given_up_is_completed_from_its_index(
    test_db, tmp_path, monkeypatch
) -> None:
    _, one, title = _long_titled_parts(tmp_path)
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    _drive_of(
        monkeypatch,
        {
            "a": ("takeout-20260101T000000Z-001.zip", one),
            "b": ("takeout-20260101T000000Z-002.zip", bad),
        },
    )
    for _ in range(source.MAX_ATTEMPTS - 1):
        _sync(fails=True)
        assert _artifact_media(test_db) == {}  # the png waits for part two
    _sync(fails=True)  # part two is given up: the export is completed without it
    assert _artifact_media(test_db) == {
        title: ["Continual Learning Without Forgetting Old Tas.png"]
    }
    assert _state(test_db)["notebooklm:takeout-20260101T000000Z"]["final"] is True


def test_a_part_imported_before_artifacts_were_indexed_keeps_files_waiting(
    test_db, tmp_path, monkeypatch
) -> None:
    """Its descriptions are in no index, so a file must not take a near name."""
    from lestash.core.database import save_checkpoint

    _, one, _ = _long_titled_parts(tmp_path)
    _drive_of(
        monkeypatch,
        {
            "old": ("takeout-20260101T000000Z-001.zip", _zip(tmp_path / "o.zip", NOTEBOOK)),
            "a": ("takeout-20260101T000000Z-002.zip", one),
        },
    )
    with get_connection(test_db) as conn:
        record = {
            "name": "x",
            "status": "imported",
            "items": 2,
            "source_type": "notebooklm",
            "importer_version": IMPORTER_VERSION,
            "imported_at": "2026-03-30T00:00:00",
        }
        save_checkpoint(conn, "takeout", "old", record)
        conn.commit()
    _sync()
    assert _artifact_media(test_db) == {}
    assert _state(test_db)["notebooklm:takeout-20260101T000000Z"]["final"] is False


def test_a_damaged_artifact_file_counts_an_attempt(test_db, tmp_path, monkeypatch) -> None:
    import zlib

    from lestash.core.blobs import BlobStore

    _, one, _ = _long_titled_parts(tmp_path)
    _drive_of(monkeypatch, {"a": ("takeout-20260101T000000Z-001.zip", one)})

    def damaged(self, stream):
        raise zlib.error("Error -3 while decompressing data")

    monkeypatch.setattr(BlobStore, "put_stream", damaged)
    _sync(fails=True)
    record = _state(test_db)["a"]
    assert record["status"] == "failed" and record["attempts"] == 1


def test_an_export_still_uploading_is_not_complete(test_db, tmp_path, monkeypatch) -> None:
    """Part one alone, just uploaded: its near-named file waits, as part two may hold its
    own description. Part two arrives later, still uploading: nothing is written until
    the export is complete, then the file goes to its own description."""
    from datetime import UTC, datetime, timedelta

    talk = {"title": "Talk", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    talk2 = {"title": "Talk 2", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    one = _zip(
        tmp_path / "a.zip",
        {**NOTEBOOK, f"{ART}/Talk metadata.json": json.dumps(talk), f"{ART}/Talk 2.wav": "two"},
    )
    service = _drive_of(monkeypatch, {"a": ("takeout-20260101T000000Z-001.zip", one)})
    just_now = datetime.now(UTC).isoformat()
    service._files[0]["createdTime"] = just_now
    _sync()
    assert _artifact_media(test_db) == {}
    two = _zip(tmp_path / "b.zip", {f"{ART}/Talk 2 metadata.json": json.dumps(talk2)})
    service._files.append(
        {**_file("b", "takeout-20260101T000000Z-002.zip"), "createdTime": just_now}
    )
    service.blobs["b"] = two
    _sync()
    assert _artifact_media(test_db) == {}  # another part may still come
    assert _state(test_db)["notebooklm:takeout-20260101T000000Z"]["final"] is False
    # Once the upload is long done, the export is completed with no zip read
    later = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    for f in service._files:
        f["createdTime"] = later
    service.downloaded.clear()
    _sync()
    assert service.downloaded == []
    assert _state(test_db)["notebooklm:takeout-20260101T000000Z"]["final"] is True
    assert _artifact_media(test_db) == {"Talk 2": ["Talk 2.wav"]}


def test_an_export_whose_parts_left_drive_is_completed_once(test_db, tmp_path, monkeypatch) -> None:
    _, one, title = _long_titled_parts(tmp_path)
    service = _drive_of(
        monkeypatch,
        {
            "a": ("takeout-20260101T000000Z-001.zip", one),
            "b": ("takeout-20260101T000000Z-002.zip", _zip(tmp_path / "b.zip", NOTEBOOK)),
        },
    )
    service._files[1]["createdTime"] = datetime_now_iso()  # part two still uploading
    _sync()
    assert _artifact_media(test_db) == {}
    service._files.clear()  # both parts deleted from Drive
    _sync()
    assert list(_artifact_media(test_db)) == [title]


def test_one_requests_parts_a_second_apart_are_one_export() -> None:
    """#378: Takeout can name one request's parts a second apart."""
    listed = [
        {"id": "a", "name": "takeout-20261106T100906Z-001.zip"},
        {"id": "b", "name": "takeout-20261106T100907Z-1-001.zip"},
        {"id": "c", "name": "takeout-20261106T100907Z-1-002.zip"},
        {"id": "d", "name": "takeout-20261113T024919Z-001.zip"},
    ]
    assert source.export_keys(listed) == {
        "a": "notebooklm:takeout-20261106T100907Z",
        "b": "notebooklm:takeout-20261106T100907Z",
        "c": "notebooklm:takeout-20261106T100907Z",
        "d": "notebooklm:takeout-20261113T024919Z",  # another request
    }
    # An index kept under the earlier time already: the parts listed later join it
    kept = {"notebooklm:takeout-20261106T100906Z": {"final": False}}
    assert set(source.export_keys(listed[:3], kept).values()) == {
        "notebooklm:takeout-20261106T100906Z"
    }


def test_parts_a_second_apart_complete_one_export(test_db, tmp_path, monkeypatch) -> None:
    deck = {"title": "Deck", "type": "ARTIFACT_TYPE_SLIDES"}
    _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20261106T100906Z-001.zip",
                _zip(tmp_path / "a.zip", {f"{ART}/Deck metadata.json": json.dumps(deck)}),
            ),
            "b": (
                "takeout-20261106T100907Z-1-001.zip",
                _zip(tmp_path / "b.zip", {**NOTEBOOK, f"{ART}/Deck/Deck.pdf": "%PDF"}),
            ),
        },
    )
    _sync()
    assert _artifact_media(test_db) == {"Deck": ["Deck.pdf"]}
    assert [k for k in _state(test_db) if k.startswith("notebooklm:")] == [
        "notebooklm:takeout-20261106T100907Z"
    ]


def test_a_part_with_only_artifacts_is_imported_not_nothing_to_import(
    test_db, tmp_path, monkeypatch, capsys
) -> None:
    """#378: a part holding only artifact files was recorded "unrecognized", and
    `takeout list` showed it as "nothing to import"."""
    talk = {"title": "Talk", "type": "ARTIFACT_TYPE_AUDIO_OVERVIEW"}
    service = _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20260101T000000Z-001.zip",
                _zip(
                    tmp_path / "a.zip", {**NOTEBOOK, f"{ART}/Talk metadata.json": json.dumps(talk)}
                ),
            ),
            # Only an artifact's file: nothing else the importer reads
            "b": (
                "takeout-20260101T000000Z-002.zip",
                _zip(tmp_path / "b.zip", {f"{ART}/Talk.wav": "one"}),
            ),
        },
    )
    _sync()
    record = _state(test_db)["b"]
    assert (record["status"], record["items"], record["artifact_files"]) == ("imported", 0, 1)
    # Review rounds 3 and 4: each part counts the artifact files it held, not their
    # descriptions: part a held only one
    assert "artifact_files" not in _state(test_db)["a"]
    assert source.is_done(record)
    monkeypatch.setattr(source, "list_takeout_zips", lambda svc: service._files)
    from rich.console import Console

    monkeypatch.setattr(source, "console", Console(width=250))  # no wrapped cells
    commands = typer.main.get_command(source.TakeoutSource().get_commands())
    commands.main(["list"], standalone_mode=False)
    out = capsys.readouterr().out
    assert "nothing to import" not in out and "0 items, 1 artifact files" in out


def test_a_request_kept_as_two_exports_before_378_is_merged(test_db, tmp_path, monkeypatch) -> None:
    """Review round 1: a sync before #378 kept the two names' indexes apart, so the
    deck's description and its file were never put together. The next sync merges
    them and completes the export."""
    from lestash.core.blobs import BlobStore, store_root
    from lestash.core.database import save_checkpoint
    from lestash.importers.notebooklm_artifacts import index_zip

    deck = {"title": "Deck", "type": "ARTIFACT_TYPE_SLIDES"}
    a = _zip(tmp_path / "a.zip", {**NOTEBOOK, f"{ART}/Deck metadata.json": json.dumps(deck)})
    b = _zip(tmp_path / "b.zip", {f"{ART}/Deck/Deck.pdf": "%PDF"})
    names = {"a": "takeout-20261106T100906Z-001.zip", "b": "takeout-20261106T100907Z-1-001.zip"}
    store = BlobStore(store_root(test_db))
    with get_connection(test_db) as conn:
        for fid, path in (("a", a), ("b", b)):
            key = source.export_key({"name": names[fid]})
            save_checkpoint(
                conn, "takeout", key, {**index_zip(path, store).to_json(), "final": True}
            )
            record = source._record({"name": names[fid]}, "imported", 0, None)
            save_checkpoint(conn, "takeout", fid, record)
        conn.commit()
    _drive_of(monkeypatch, {fid: (names[fid], p) for fid, p in (("a", a), ("b", b))})
    _sync()
    exports = [k for k in _state(test_db) if k.startswith("notebooklm:")]
    assert exports == ["notebooklm:takeout-20261106T100907Z"]
    assert _state(test_db)[exports[0]]["final"] is True
    assert _artifact_media(test_db) == {"Deck": ["Deck.pdf"]}


def test_same_titled_artifacts_in_two_parts_are_written_once_named(
    test_db, tmp_path, monkeypatch
) -> None:
    """Review round 2: the first part holds one "Board" with its image, the second the
    other "Board" (Takeout's "(1)"). Nothing is written until the second is read, so
    no item or file stands for the wrong one, even for a while."""
    one = {"title": "Board", "type": "ARTIFACT_TYPE_INFOGRAPHIC", "sources": [{}]}
    five = {"title": "Board", "type": "ARTIFACT_TYPE_INFOGRAPHIC", "sources": [{}] * 5}
    _drive_of(
        monkeypatch,
        {
            "a": (
                "takeout-20260101T000000Z-001.zip",
                _zip(
                    tmp_path / "a.zip",
                    {
                        **NOTEBOOK,
                        f"{ART}/Board metadata.json": json.dumps(five),
                        f"{ART}/Board.png": "five",
                    },
                ),
            ),
            "b": (
                "takeout-20260101T000000Z-002.zip",
                _zip(
                    tmp_path / "b.zip",
                    {
                        f"{ART}/Board metadata(1).json": json.dumps(one),
                        f"{ART}/Board.png(1)": "one",
                    },
                ),
            ),
        },
    )
    _sync()
    with get_connection(test_db) as conn:
        rows = conn.execute(
            "SELECT i.source_id, json_array_length(i.metadata, '$.notebook_sources'), b.size "
            "FROM items i JOIN item_media m ON m.item_id = i.id JOIN blobs b USING (sha256) "
            "ORDER BY i.source_id"
        ).fetchall()
    # The one-source infographic is named first, and each has only its own image
    assert [tuple(r) for r in rows] == [
        (f"{ART}/Board metadata", 1, 3),
        (f"{ART}/Board metadata(1)", 5, 4),
    ]


# --- YouTube comments (#478) ---------------------------------------------------------------

COMMENTS_CSV = (
    "﻿Comment ID,Channel ID,Comment create timestamp,Price,Parent comment ID,Post ID,"
    "Video ID,Comment text,Top-level comment ID\n"
    'UgzA.Az1,UCx,2026-12-09T10:00:00.123456+00:00,,UgzA,,AAAAAAAAAAA,"{""text"":""a reply""}",'
    "UgzA\n"
    'UgzA,UCx,2026-12-01T10:00:00+00:00,,,,AAAAAAAAAAA,"{""text"":""a comment""}",UgzA\n'
)
COMMENTS = {"Takeout/YouTube and YouTube Music/comments/comments.csv": COMMENTS_CSV}


def test_a_zip_an_older_importer_found_nothing_in_is_read_for_its_comments(
    test_db, tmp_path, monkeypatch
) -> None:
    """The bump to IMPORTER_VERSION 5 reads again the part with comments.csv that version
    4 recorded as unrecognized; an imported part is not read again."""
    from lestash.core.database import save_checkpoint

    name = "takeout-20261209T182356Z-1-001.zip"
    drive = _drive_of(
        monkeypatch,
        {
            "c": (name, _zip(tmp_path / "c.zip", COMMENTS)),
            "n": ("takeout-20261209T182356Z-1-002.zip", _zip(tmp_path / "n.zip", NOTEBOOK)),
        },
    )
    with get_connection(test_db) as conn:
        save_checkpoint(conn, "takeout", "c", {"status": "unrecognized", "importer_version": 4})
        save_checkpoint(conn, "takeout", "n", {"status": "imported", "importer_version": 4})
        conn.commit()
    _sync()
    assert [p.name for p in drive.downloaded] == [name]
    assert _state(test_db)["c"]["status"] == "imported"
    assert {"comment:UgzA", "comment:UgzA.Az1", "history:AAAAAAAAAAA"} <= set(_items(test_db))


def test_a_kill_partway_through_a_zip_leaves_no_mark_and_it_is_read_again(
    test_db, tmp_path, monkeypatch
) -> None:
    """R-3.4: each comment is written whole in its own savepoint, and the zip's mark comes
    in the sync's last write, so a kill partway leaves no half-written comment and no
    mark, and the zip is read again in full."""
    _drive_of(
        monkeypatch,
        {"c": ("takeout-20261209T182356Z-1-001.zip", _zip(tmp_path / "c.zip", COMMENTS))},
    )
    real_parse = source.parse_zip

    class Explode(list):
        def __iter__(self):
            yield self[0]
            raise KeyboardInterrupt("killed between two comments")

    monkeypatch.setattr(source, "parse_zip", lambda path: (Explode(real_parse(path)[0]), "youtube"))
    with pytest.raises(KeyboardInterrupt):
        _sync()
    assert _state(test_db) == {}
    # Here the kill comes before the sync's first write, so nothing is held yet
    assert _items(test_db) == []
    monkeypatch.setattr(source, "parse_zip", real_parse)
    _sync()
    assert {"comment:UgzA", "comment:UgzA.Az1"} <= set(_items(test_db))
