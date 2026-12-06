"""Reading on the Kobo, checked over random sequences of plug-ins and drawing (#471, #473).

A Hypothesis state machine: one paper asked for on the Kobo, and a fake Kobo folder.
Each step is a plug-in (snapshot, import, ``kobo annotated``, ``copy-files``, in the
unit's order), a plug-in whose import fails, drawing on the copy, taking it off, or
asking for the paper again. After every step it checks the safety and invariant rules
of docs/behaviours/kobo-reading.md; a ``settle`` step, two plug-ins with no drawing,
checks the liveness rules. What it can't show: the real Kobo is a fake folder here, the
sequences are random and bounded, and there is one paper.
"""

import tempfile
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
from lestash.core.item_places import pdf_of, set_wanted
from lestash.core.pdfs import add_pdf
from lestash.core.sync import SyncStore
from lestash_kobo import KoboSource
from lestash_kobo.annotated import apply_annotated_states
from lestash_kobo.source import _store
from typer.testing import CliRunner

from .conftest import write_kobo_db

CLEAN = b"%PDF-1.4 sagas, clean"
FOREIGN = b"%PDF someone else's file"
START = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)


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
        with get_connection(self.config) as conn:
            self.paper = add_pdf(conn, self.config, CLEAN, "Sagas.pdf", extract=False).item_id
            set_wanted(conn, self.paper, KOBO, True)
            conn.commit()
        self.minute = 0
        self.inks = 0
        self.taken_off = False  # taken off, not asked for again since (R-1.5)
        self.off_minute = 0
        self.received: list[bytes] = []  # copy bytes each successful import saw
        self.written: list[bytes] = [CLEAN]  # every content the copy has had, in order

    def teardown(self) -> None:
        for p in getattr(self, "patches", []):
            p.stop()
        if hasattr(self, "tmp"):
            self.tmp.cleanup()

    # ── The world ─────────────────────────────────────────────────────────────────

    def _copy_time(self) -> str:
        """A copy is made just after the newest snapshot, as at a plug-in."""
        when = START + timedelta(minutes=self.minute, seconds=30)
        return when.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _copies(self) -> dict[str, bytes]:
        """LeStash's copies on the Kobo: files in LeStash/ that aren't someone else's."""
        folder = self.device / "LeStash"
        if not folder.exists():
            return {}
        return {
            f"LeStash/{p.name}": p.read_bytes()
            for p in folder.iterdir()
            if p.is_file() and f"LeStash/{p.name}" not in self.foreign
        }

    def _versions(self) -> list[bytes]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                "SELECT sha256, local_path FROM item_media WHERE item_id = ?"
                " AND media_type IN ('source_pdf', 'source_pdf_version')"
                " ORDER BY media_type = 'source_pdf', position, id",
                (self.paper,),
            ).fetchall()
        return [
            media_file({"sha256": s, "local_path": p}, self.config).read_bytes() for s, p in rows
        ]

    def _current(self) -> bytes:
        with get_connection(self.config) as conn:
            return pdf_of(conn, self.config, self.paper)[0].read_bytes()

    def _plug_in(self, import_ok: bool = True) -> None:
        self.minute += 1
        _store({}, self.config).take(self.device, START + timedelta(minutes=self.minute))
        if import_ok:
            copies = list(self._copies().values())
            with get_connection(self.config) as conn:
                SyncStore(conn, "kobo").run(KoboSource().sync({}))
                apply_annotated_states(conn, self.config)
            self.received += copies
        before = set(self._copies())
        current = self._current()
        result = CliRunner().invoke(
            KoboSource().get_commands(), ["copy-files", "--root", str(self.device)]
        )
        assert result.exit_code == 0, result.output
        for rel in set(self._copies()) - before:
            # R-2.7: a copy LeStash puts on the Kobo is the paper's latest version
            assert self._copies()[rel] == current
            self.written.append(current)

    # ── Steps ─────────────────────────────────────────────────────────────────────

    @rule()
    def plug_in(self) -> None:
        self._plug_in()

    @rule()
    def plug_in_import_fails(self) -> None:
        self._plug_in(import_ok=False)

    @precondition(lambda self: len(self._copies()) == 1)
    @rule()
    def draw(self) -> None:
        self.inks += 1
        ((rel, data),) = self._copies().items()
        inked = data + f" ink {self.inks}".encode()
        (self.device / rel).write_bytes(inked)
        self.written.append(inked)

    @precondition(lambda self: len(self._copies()) == 1)
    @rule()
    def take_off(self) -> None:
        ((rel, _),) = self._copies().items()
        (self.device / rel).unlink()
        self.taken_off = True
        self.off_minute = self.minute

    @rule()
    def ask_again(self) -> None:
        with get_connection(self.config) as conn:
            set_wanted(conn, self.paper, KOBO, False)
            set_wanted(conn, self.paper, KOBO, True)
            conn.commit()
        self.taken_off = False

    @rule()
    def settle(self) -> None:
        """Two plug-ins with no drawing: the liveness rules hold by then."""
        self._plug_in()
        self._plug_in()
        copies = self._copies()
        if not self.taken_off:
            # R-1.4: a paper asked for, with a PDF, is on the Kobo
            assert len(copies) == 1
            # R-2.2: every annotated state reaches its paper: the copy's bytes are current
            assert self._current() == next(iter(copies.values()))

    # ── Rules after every step ────────────────────────────────────────────────────

    @invariant()
    def at_most_one_copy(self) -> None:
        if hasattr(self, "device"):  # R-1.3
            assert len(self._copies()) <= 1, sorted(self._copies())

    @invariant()
    def nothing_foreign_touched(self) -> None:
        for rel, data in getattr(self, "foreign", {}).items():  # R-1.2
            assert (self.device / rel).read_bytes() == data

    @invariant()
    def taken_off_stays_off(self) -> None:
        # R-1.5: once a plug-in has seen it gone, it stays off until asked for again
        if getattr(self, "taken_off", False) and self.minute > self.off_minute:
            assert not self._copies(), sorted(self._copies())

    @invariant()
    def versions_follow_the_copy(self) -> None:
        if not hasattr(self, "paper"):
            return
        versions = self._versions()
        # R-2.1: the clean original is never lost; every state received is kept
        assert versions[0] == CLEAN
        assert set(self.received) <= set(versions)
        # R-2.4: no version without a change
        assert all(a != b for a, b in zip(versions, versions[1:], strict=False))
        # R-2.3: versions in the order the copy had them
        order = {data: n for n, data in enumerate(self.written)}
        assert [order[v] for v in versions] == sorted(order[v] for v in versions)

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
