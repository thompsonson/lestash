"""The plug-in units keep the order the tests replay (#471, #473): the import and the
annotated states finish before the collections are written and the files copied, and
Jelu never holds up the eject."""

from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"


def _exec_lines(unit: str) -> list[str]:
    text = (DEPLOY / unit).read_text()
    return [line for line in text.splitlines() if line.startswith("ExecStart=")]


def _first(lines: list[str], needle: str) -> tuple[int, int]:
    """Where a step first runs: its line, then its place in that line, as one shell
    line may run two steps in turn."""
    return next((n, line.index(needle)) for n, line in enumerate(lines) if needle in line)


def test_the_plug_in_waits_for_the_import_before_writing() -> None:
    lines = _exec_lines("lestash-kobo.service")
    sync = _first(lines, "lestash-kobo-sync@")
    assert "--no-block" not in lines[sync[0]]  # waited for
    assert sync < _first(lines, "write-collections")
    assert _first(lines, "write-collections") < _first(lines, "copy-files")
    assert _first(lines, "copy-files") < _first(lines, "kobo eject")


def test_jelu_runs_in_the_background() -> None:
    lines = _exec_lines("lestash-kobo.service")
    jelu = _first(lines, "lestash-kobo-jelu@")
    assert "--no-block" in lines[jelu[0]]
    assert not any("push-jelu" in line for line in _exec_lines("lestash-kobo-sync@.service"))
    assert any("push-jelu" in line for line in _exec_lines("lestash-kobo-jelu@.service"))


def test_the_import_unit_imports_then_applies_annotated_states() -> None:
    lines = _exec_lines("lestash-kobo-sync@.service")
    assert _first(lines, "sources sync kobo") < _first(lines, "kobo annotated")


def test_install_copies_every_kobo_unit() -> None:
    install = (DEPLOY / "install.sh").read_text()
    for unit in DEPLOY.glob("lestash-kobo*.service"):
        assert f'"$SCRIPT_DIR/{unit.name}"' in install, unit.name
