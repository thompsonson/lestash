<!-- markdownlint-disable-file MD041 -->
<!-- Title: a Conventional Commit, e.g. `feat(kobo): ...` -->

## Summary

<!-- What changes and why, in a few bullets. -->

## Behaviours

<!-- The behaviours this change must meet; review rounds check the change against them.
Link the behaviour document by its path, e.g. docs/behaviours/kobo-reading.md, and list
the behaviours and rules it touches (B-n, R-n.m). Without a document, state each
behaviour: what is observed, and when it is done. Name any rule in CLAUDE.md it touches.
Add "Not in this PR:" for what it deliberately leaves out. A change with no behaviour
writes "None changed:" and why, e.g. "None changed: docs only". -->

## New terms

<!-- Each term this change introduces or changes, with its entry in docs/glossary.md,
added in this PR. Or `none`. -->

## Evidence

<!-- Tests run with counts, a measurement, and the facts the change relies on,
such as a data limit. -->

## Decisions taken

<!-- Decisions this PR applies: the issue, or the document section, where each was
decided. Not decided here. -->

## Questions raised

<!-- New questions for the owner: an issue for each, or `none`. -->

## Checks run

<!-- Each check run, with its result. Delete the lines that don't apply, and say why. -->

- Every change:
  - `uv run just check`: lint, format, types and every package's tests
  - `pre-commit run --all-files`
  - `review-round run`: each round's summary line
- A screen changed:
  - mock-ups the owner approved, and a review page of screenshots
    (docs/ux-object-model-design.md, "How a screen is built")
  - `uv run --with playwright==1.47.0 python scripts/check_redraws.py`
  - any other `scripts/check_*.py` for the screen changed
- A model changed: `bash docs/models/<name>/run.sh`, with its output in Evidence
- A database migration: its schema version, and the test that upgrades an older database
- The Android or desktop app changed: the CI build passed
