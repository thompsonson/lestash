# Media files

**Status:** proposed, for the owner's review. Every behaviour is `evolving` until the
owner settles it.

## Problem

LeStash keeps each item's images, PDFs and other files as media: a row in `item_media`
that names a file. Some writers drop rows they no longer need. The PDF enricher drops the
rows of pictures a rerun no longer finds. Drive document pictures (#394) drop the rows of
pictures a document no longer has. A dropped row's file stays on disk, and nothing ever
removes it. The space it takes is never given back. Tracked in #430.

Issue #430 names the media folder. On the live data, 13 Dec 2026, the leftover files are in the
file store instead:

- The media folder holds no files. Every row that names a media-folder file has been
  adopted, and the sync's prune removed each copy once its stored copy checked.
- So a row is dropped after its file has moved to the file store. The file is then a
  blob that no row names.
- `blobs` has 23,095 rows. 19,470 of them are named by no media row.
- 19,436 of those are Claude message blocks, which an item's metadata names (#443).
- The other 34 blobs (6.0 MB) are named by nothing: no media row, no item, no sync
  checkpoint.
  - 31 images (2.6 MB), first stored on 9 Nov 2026, the first adopt (#217 step 1).
  - 3 HTML pages (3.4 MB), first stored on 10 Nov 2026.
- The file store holds 771 files with no `blobs` row. 770 of them are named by a Kobo
  snapshot, as `file-store.md` says they should be. One (12.6 KB) is named by nothing.
- The file store also holds 8 SQLite `-wal` and `-shm` side files beside 4 stored Kobo
  databases. Their stored databases still hash correctly.

The waste is small today, but it grows with each rerun that drops rows. Nothing marks
which files are waste, so it can't be cleaned by hand with confidence either.

## Terms

The shared terms are in the [glossary](../glossary.md): item, source, history. And:

- **Media row:** one row of `item_media`, naming a file by `local_path` (in the media
  folder), by `sha256` (in the file store), or both.
- **Media folder:** `~/.local/share/lestash/media`, where writers save new files with
  `save_media_file`.
- **File store:** `~/.local/share/lestash/blobs`, each file named by its SHA-256. See
  [file store](../file-store.md).
- **Namer:** anything that keeps a file alive: a media row, an item's `content_blocks`,
  a Kobo snapshot's manifest, a sync checkpoint.
- **Leftover file:** a file in the media folder or the file store that no namer names.
- **Writer:** code that saves a file and then records the row that names it.

## Behaviours

### B-1 — A leftover file does not stay forever

- **Observed behaviour:** a file whose last media row was dropped is removed, in time,
  from wherever it is.
- **Done when:** after a rerun drops a row, and the waiting time passes, the next clean-up
  removes the file, and the space is free.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Where it breaks](media-files-mechanism.md#where-it-breaks).
- **Rules:**
  - R-1.1 (liveness): A media-folder file that no namer names is eventually removed.
  - R-1.2 (liveness): A file-store file that no namer names is eventually removed.
  - R-1.3 (example): The PDF enricher reruns on a paper and no longer finds the picture on
    page 3. Its row is dropped. After the waiting time, the picture's file is gone.
  - R-1.4 (example): A Drive document is synced again with one picture fewer. That
    picture's row is dropped, and its file goes after the waiting time.
  - R-1.5 (experience): `lestash media prune` without `--delete` counts the leftover files
    and their size, apart from the media-folder copies it removes.
- **Open:** whether R-1.2 is in scope. #430 names the media folder only, but the live
  leftovers are all in the file store.
- **Open:** how long the waiting time is. See B-4.

### B-2 — A file something still needs is never deleted

- **Observed behaviour:** removing leftover files never removes a file a row, an item or
  a writer still needs.
- **Done when:** after any clean-up, every media row's file is still served, and every
  writer's row names a file that is there.
- **Settled in:** `evolving`. The guards are those `prune_media` has today
  ([file store, #217 step 4](../file-store.md#as-built-217-step-4-media-folder-copies-removed)).
- **Mechanism lives in:** [mechanism, How it works today](media-files-mechanism.md#how-it-works-today).
- **Rules:**
  - R-2.1 (safety): A file any namer names is never deleted.
  - R-2.2 (safety): A file a writer has saved, but not yet recorded, is never deleted.
  - R-2.3 (safety): A row recorded while a clean-up runs keeps its file. The clean-up
    checks the namers again under the write lock before each removal.
  - R-2.4 (safety): A writer that reuses a file already on disk never ends with a row
    naming a file the clean-up removed.
  - R-2.5 (invariant): Every media row with a `local_path` or a `sha256` names a file
    that is in the media folder or the file store.
  - R-2.6 (example): Two rows name one picture. One row is dropped. The file stays.
  - R-2.7 (example): An older version of a source PDF has `superseded_at` set. Its file
    stays.

### B-3 — Another database sharing the folder is respected

- **Observed behaviour:** when another database shares LeStash's folder, LeStash removes
  nothing, and says why.
- **Done when:** with a second `*.db` beside `lestash.db`, a clean-up removes no file and
  names that database.
- **Settled in:** `evolving`. As `prune_media` does today.
- **Mechanism lives in:** [mechanism, How it works today](media-files-mechanism.md#how-it-works-today).
- **Rules:**
  - R-3.1 (safety): No file is removed while another database shares the media folder or
    the file store.
  - R-3.2 (experience): The sync and `lestash media prune` say which database shares the
    folder, as they do today.
  - R-3.3 (example): Managed backups (`lestash-backup-*.db`, `.db.zst`) are older copies
    of this database, not another database. They do not stop a clean-up.

### B-4 — Backups and sysbak are unaffected

- **Observed behaviour:** a clean-up changes nothing about how backups are made, kept or
  restored, and sysbak needs no new settings.
- **Done when:** after a clean-up, `lestash db backup verify` passes, the backups folder is
  unchanged, and a restore from a recent backup serves every file its rows name.
- **Settled in:** `evolving`.
- **Mechanism lives in:** [mechanism, Backups and sysbak](media-files-mechanism.md#backups-and-sysbak).
- **Rules:**
  - R-4.1 (safety): A clean-up never touches `backups/`, nor the live `lestash.db`, `-wal`
    or `-shm`.
  - R-4.2 (safety): A database restored from a backup younger than the waiting time finds
    every file its rows name.
  - R-4.3 (invariant): sysbak's settings in [backups](../backups.md#sysbak) stay as they
    are; the media folder and the file store stay in what it copies.
- **Open:** a labelled backup is kept until pruned by hand, often for weeks. A restore
  from one older than the waiting time may name a file a clean-up removed. Either the
  waiting time outlasts every kept backup, or such a restore takes the file from sysbak,
  or it goes without. The owner decides.

## Not in scope

- Where writers save new files. They save into the media folder, and the next sync moves
  them to the file store (#217).
- The 8 SQLite side files in the file store. Something opened stored Kobo databases in
  place; `lestash_kobo.reader` opens them `immutable`, which writes no side files.
- Files on the Kobo itself. LeStash never deletes a file there.
