"""Reading on the Kobo, checked over random sequences of plug-ins and drawing (#471, #473).

A Hypothesis state machine: a paper asked for on the Kobo, perhaps later a second paper
of the same title, and a fake Kobo folder. Each step is a plug-in (snapshot, import,
``kobo annotated``, ``copy-files``, in the unit's order), a plug-in whose import fails,
drawing on a copy, taking one off, asking for the first paper again, or pinning the
second paper. After every step it checks the safety and invariant rules of
docs/behaviours/kobo-reading.md, for each paper; a ``settle`` step, two plug-ins with no
drawing, checks the liveness rules. What it can't show: the real Kobo is a fake folder
here, and the sequences are random and bounded.
"""

import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)
from lestash.core.blobs import media_file
from lestash.core.collections import KOBO
from lestash.core.config import Config, GeneralConfig
from lestash.core.database import get_connection, init_database
from lestash.core.item_places import on_kobo, pdf_of, set_wanted
from lestash.core.pdfs import add_pdf
from lestash.core.sync import SyncStore
from lestash_kobo import KoboSource
from lestash_kobo.annotated import apply_annotated_states
from lestash_kobo.source import _store
from typer.testing import CliRunner

from .conftest import write_kobo_db

CLEAN = b"%PDF-1.4 sagas, clean"
SECOND = b"%PDF-1.4 sagas, second edition"
FOREIGN = b"%PDF someone else's file"
START = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)


@dataclass
class Paper:
    """What the test knows of one paper, to check LeStash against."""

    item: int
    taken_off: bool = False  # its copy taken off, not requested since (R-1.5)
    requested: bool = False  # requested, and no plug-in has acted on it yet
    off_minute: int = 0
    received: list[bytes] = field(default_factory=list)  # copy bytes imports saw
    written: list[bytes] = field(default_factory=list)  # every content its copy had


class PlugIns(RuleBasedStateMachine):
    """The Kobo and LeStash, as you plug in, draw, take copies off and ask again."""

    @initialize(foreign_at_copy_path=st.booleans())
    def setup(self, foreign_at_copy_path: bool) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config = Config(general=GeneralConfig(database_path=str(root / "test.db")))
        init_database(self.config)
        self.patches = [
            mock.patch.object(Config, "load", classmethod(lambda cls: self.config)),
            mock.patch("lestash_kobo.files_cli.now_text", self._copy_time),
        ]
        for p in self.patches:
            p.start()
        self.device = root / "device"
        write_kobo_db(self.device / ".kobo" / "KoboReader.sqlite")
        # Files that aren't LeStash's: never overwritten or deleted (R-1.2)
        self.foreign = {"LeStash/Other.pdf": FOREIGN}
        if foreign_at_copy_path:
            self.foreign["LeStash/Sagas.pdf"] = FOREIGN + b" at the copy's path"
        for rel, data in self.foreign.items():
            (self.device / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.device / rel).write_bytes(data)
        self.minute = 0
        self.inks = 0
        self.papers: list[Paper] = []
        self._add(CLEAN)

    def teardown(self) -> None:
        for p in getattr(self, "patches", []):
            p.stop()
        if hasattr(self, "tmp"):
            self.tmp.cleanup()

    # ── The world ─────────────────────────────────────────────────────────────────

    def _add(self, data: bytes) -> None:
        with get_connection(self.config) as conn:
            item = add_pdf(conn, self.config, data, "Sagas.pdf", extract=False).item_id
            set_wanted(conn, item, KOBO, True)
            conn.commit()
        self.papers.append(Paper(item, written=[data]))

    def _copy_time(self) -> str:
        """A copy is made just after the newest snapshot, as at a plug-in."""
        when = START + timedelta(minutes=self.minute, seconds=30)
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _files(self) -> dict[str, bytes]:
        """LeStash's files on the Kobo: those in LeStash/ that aren't someone else's."""
        folder = self.device / "LeStash"
        if not folder.exists():
            return {}
        return {
            f"LeStash/{p.name}": p.read_bytes()
            for p in folder.iterdir()
            if p.is_file() and f"LeStash/{p.name}" not in self.foreign
        }

    def _owner(self) -> dict[str, Paper]:
        """Each path to the paper whose copy LeStash made there, by its copy record."""
        with get_connection(self.config) as conn:
            rows = conn.execute(
                "SELECT item_id, path FROM item_places WHERE place = 'kobo'"
                " AND copied_at IS NOT NULL AND removed_at IS NULL"
            ).fetchall()
        by_item = {p.item: p for p in self.papers}
        return {path: by_item[item] for item, path in rows if item in by_item}

    def _copies_of(self, paper: Paper) -> dict[str, bytes]:
        owner = self._owner()
        return {rel: data for rel, data in self._files().items() if owner.get(rel) is paper}

    def _versions(self, paper: Paper) -> list[bytes]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                "SELECT sha256, local_path FROM item_media WHERE item_id = ?"
                " AND media_type IN ('source_pdf', 'source_pdf_version')"
                " ORDER BY media_type = 'source_pdf', position, id",
                (paper.item,),
            ).fetchall()
        return [
            media_file({"sha256": s, "local_path": p}, self.config).read_bytes() for s, p in rows
        ]

    def _current(self, paper: Paper) -> bytes:
        with get_connection(self.config) as conn:
            return pdf_of(conn, self.config, paper.item)[0].read_bytes()

    def _plug_in(self, import_ok: bool = True) -> None:
        self.minute += 1
        _store({}, self.config).take(self.device, START + timedelta(minutes=self.minute))
        if import_ok:
            seen = {p.item: list(self._copies_of(p).values()) for p in self.papers}
            with get_connection(self.config) as conn:
                SyncStore(conn, "kobo").run(KoboSource().sync({}))
                apply_annotated_states(conn, self.config)
            for p in self.papers:
                p.received += seen[p.item]
        before = set(self._files())
        current = {p.item: self._current(p) for p in self.papers}
        result = CliRunner().invoke(
            KoboSource().get_commands(), ["copy-files", "--root", str(self.device)]
        )
        assert result.exit_code == 0, result.output
        for p in self.papers:
            p.requested = False  # this plug-in acted on every request
        owner = self._owner()
        for rel in set(self._files()) - before:
            paper = owner[rel]
            # R-2.7: a copy LeStash puts on the Kobo is the paper's latest version
            assert self._files()[rel] == current[paper.item]
            paper.written.append(current[paper.item])

    # ── Steps ─────────────────────────────────────────────────────────────────────

    @rule()
    def plug_in(self) -> None:
        self._plug_in()

    @rule()
    def plug_in_import_fails(self) -> None:
        self._plug_in(import_ok=False)

    @precondition(lambda self: self._files())
    @rule(data=st.data())
    def draw(self, data) -> None:
        rel = data.draw(st.sampled_from(sorted(self._files())))
        self.inks += 1
        inked = self._files()[rel] + f" ink {self.inks}".encode()
        (self.device / rel).write_bytes(inked)
        if (paper := self._owner().get(rel)) is not None:
            paper.written.append(inked)

    @precondition(lambda self: self._files())
    @rule(data=st.data())
    def take_off(self, data) -> None:
        rel = data.draw(st.sampled_from(sorted(self._files())))
        paper = self._owner().get(rel)
        (self.device / rel).unlink()
        if paper is not None and not paper.requested:
            # A request not yet acted on brings it back at the next plug-in (R-1.5)
            paper.taken_off = True
            paper.off_minute = self.minute

    @rule()
    def ask_again(self) -> None:
        first = self.papers[0]
        with get_connection(self.config) as conn:
            set_wanted(conn, first.item, KOBO, False)
            set_wanted(conn, first.item, KOBO, True)
            conn.commit()
        first.taken_off = False
        first.requested = True

    @precondition(lambda self: len(self.papers) == 1)
    @rule()
    def send_same_title(self) -> None:
        """Another paper of the same title: it may go to the path the first copy used."""
        self._add(SECOND)

    @rule()
    def settle(self) -> None:
        """Two plug-ins with no drawing: the liveness rules hold by then."""
        self._plug_in()
        self._plug_in()
        for paper in self.papers:
            if paper.taken_off:
                continue
            copies = self._copies_of(paper)
            # R-1.4: a paper asked for, with a PDF, is on the Kobo
            assert len(copies) == 1, (paper.item, sorted(copies))
            with get_connection(self.config) as conn:
                assert on_kobo(conn, paper.item)  # r5.1: it reads as on the Kobo
            # R-2.2: every annotated state reaches its paper: the copy's bytes are current
            assert self._current(paper) == next(iter(copies.values()))

    # ── Rules after every step ────────────────────────────────────────────────────

    @invariant()
    def at_most_one_copy_each(self) -> None:
        if not hasattr(self, "papers"):
            return
        # R-1.3: no file of LeStash's that isn't a paper's current copy
        assert len(self._files()) <= len(self.papers), sorted(self._files())
        for paper in self.papers:
            assert len(self._copies_of(paper)) <= 1

    @invariant()
    def nothing_foreign_touched(self) -> None:
        for rel, data in getattr(self, "foreign", {}).items():  # R-1.2
            assert (self.device / rel).read_bytes() == data

    @invariant()
    def taken_off_stays_off(self) -> None:
        # R-1.5: once a plug-in has seen it gone, it stays off until asked for again
        for paper in getattr(self, "papers", []):
            if paper.taken_off and self.minute > paper.off_minute:
                assert not self._copies_of(paper), sorted(self._copies_of(paper))

    @invariant()
    def versions_follow_each_copy(self) -> None:
        for paper in getattr(self, "papers", []):
            versions = self._versions(paper)
            # R-2.1: the clean original is never lost; every state received is kept
            assert versions[0] == paper.written[0]
            assert set(paper.received) <= set(versions)
            # R-2.4: no version without a change
            assert all(a != b for a, b in zip(versions, versions[1:], strict=False))
            # R-2.3: versions in the order the copy had them
            order = {data: n for n, data in enumerate(paper.written)}
            assert [order[v] for v in versions] == sorted(order[v] for v in versions)

    @invariant()
    def taken_off_reads_off(self) -> None:
        # R-1.5, r4.1: a copy seen gone stops reading as on the Kobo, even after another
        # paper's copy is put at the same path and imported
        for paper in getattr(self, "papers", []):
            if paper.taken_off and self.minute > paper.off_minute:
                with get_connection(self.config) as conn:
                    assert not on_kobo(conn, paper.item)

    @invariant()
    def no_item_per_mark(self) -> None:
        if hasattr(self, "config"):  # R-2.8
            with get_connection(self.config) as conn:
                (marks,) = conn.execute(
                    "SELECT COUNT(*) FROM items WHERE source_type = 'pdf_annotation'"
                ).fetchone()
            assert marks == 0


PlugIns.TestCase.settings = settings(
    max_examples=25,
    stateful_step_count=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
TestPlugIns = PlugIns.TestCase
