# Media files: mechanism

How LeStash handles [media files](media-files.md), B-1 to B-4, today, and the alternatives
for #430. The owner chooses an alternative; this document then records the choice.

## How it works today

### Writing a file

- A writer saves a file with `save_media_file` (`core/database.py`). It is named
  `<item id>/<first 12 hex of its SHA-256><ext>` in the media folder.
- When that name already exists, `save_media_file` writes nothing and returns the name.
  The file keeps its old modification time.
- The writer then records a media row naming it, with `add_item_media`. Under #401 the
  file is saved first, with no write open, and the row is written after. The gap can be
  long, for example while a large PDF is enriched.
- `adopt_media` (`core/blobs.py`) copies each unadopted file into the file store and sets
  its row's `sha256`. Each `lestash sources sync` runs it, as do uploads and YouTube post
  shares, for their own rows.
- `BlobStore.put_file` and `put_stream` also skip the copy when the blob is already
  stored.
- Other namers of stored files: an item's `metadata.content_blocks` (Claude message
  blocks, #443), Kobo snapshot manifests (`kobo/snapshots/*/manifest.json`), and the
  NotebookLM Takeout checkpoints in `sync_checkpoints`, which name files before their
  rows exist.

### Reading a file

- `media_file` (`core/blobs.py`) returns the row's blob in the file store, else its file in
  the media folder, else nothing.
- `/api/media/{id}` serves that file, else redirects to the row's `url`.

### Removing media-folder copies: `prune_media`

`prune_media` (`core/blobs.py`) runs after `adopt_media` in each sync, and by hand as
`lestash media prune [--delete]` (`cli/media.py`). Its guards are the source of B-2 and B-3:

- **Shared database:** it removes nothing when another `*.db` is in the database's folder.
  Managed backups (`BACKUP_GLOB`) don't count. It returns `shared_with`, and the sync and
  the command print it (R-3.1, R-3.2, R-3.3).
- **Named and stored:** a file goes only when every row naming it points at one blob, that
  blob is stored, and both hash the same.
- **Not yet recorded:** a file no row names is kept, "a writer between saving and
  recording it" (R-2.2).
- **Checked again under the lock:** each removal reads the rows again inside
  `write_transaction` (R-2.3).
- **Busy lock:** a busy lock stops the prune; the next sync carries on.
- **Writer race:** a writer that found the file just before it went records a row naming
  a missing file. The next adopt points it at the blob another row names (`_stored_sha_for`).
- Empty item folders are removed.

It never removes a file from the file store.

### What drops a media row

| Where | What it drops | Its file |
|---|---|---|
| `_delete_stale_enricher_media`, `core/pdf_enrich/persistence.py` | enricher images a rerun no longer finds | stays |
| `_write`, `core/doc_pictures.py` (#394) | document pictures a re-sync no longer has | stays; `_remove_unrecorded` deletes only files this run created and left unrecorded |
| `set_source_pdf`, `core/pdf_enrich/persistence.py` | extra source PDF rows folded into one | kept as a `source_pdf_version` row when its file is there |
| `refile_stored_exports`, `importers/notebooklm_artifacts.py` | Takeout rows filed in the wrong place | stays; the right row is added |
| `merge_link`, `lestash_arxiv/merge.py` | the merged item's source PDF row | stays |
| `delete_item_media`, `DELETE /api/media/{id}` | the row the owner removes | stays |
| `ON DELETE CASCADE` on `items` | an item's rows, when the item is deleted, as `merge_item` (`core/stubs.py`) does to a stub | stays |
| `download_linkedin_media`, `lestash_linkedin/source.py` | renames the row's `local_path` to a new file | old file stays |

### The data, 13 Dec 2026

Read-only, from the live database and folders:

- Media folder: 0 files. All 2,325 media rows with a `local_path` are adopted.
- `item_media`: 6,235 rows; 3,840 with a `sha256`, naming 3,625 blobs.
- `blobs`: 23,095 rows, 7.4 GB.
- Named by no media row: 19,470 blobs. 19,436 are Claude message blocks.
- Named by nothing: 34 blobs, 6.0 MB: 31 images and 3 HTML pages.
- File store files with no `blobs` row: 771; 770 named by a Kobo snapshot; 1 (12.6 KB)
  named by nothing.
- 8 SQLite side files (`<sha256>-wal`, `-shm`) beside 4 stored Kobo databases.

## Where it breaks

- **B-1:** nothing removes a leftover file.
  - R-1.1: `prune_media` keeps every file no row names, by design.
  - R-1.2: nothing removes a file from the file store. A row dropped after its sync's
    prune leaves a blob, which is where all 34 live leftovers are.
  - R-1.5: `lestash media prune` counts leftovers as "kept", with files still waiting
    for a row.
- **B-2:** met today, because nothing deletes a leftover. A fix must keep it met:
  - `save_media_file` and `put_file` reuse an existing file without touching it. A writer
    can take a file that is about to be deleted. Its age shows when it was first
    written, not when it was last taken (R-2.4).
  - Namers outside `item_media`: content blocks, Kobo manifests, Takeout checkpoints.
    A clean-up that reads only `item_media` would delete 19,436 message blocks and 770
    Kobo files (R-2.1).
  - Takeout checkpoints name files for up to 12 hours or more before the export's last
    part writes their rows (R-2.2).
- **B-3:** met by `prune_media` for the media folder. Nothing checks it for the file store,
  since nothing deletes there.
- **B-4:** met today. Once files are deleted, a restore from an older backup may name a
  file that is gone. See [Backups and sysbak](#backups-and-sysbak).

## Backups and sysbak

- Managed backups hold the database only, never media (backups.md). sysbak copies
  `~/.local`, which holds the media folder and the file store, for weeks.
- Today a restored database finds every file its rows name, because no file is ever
  deleted. `_stored_sha_for` finds a pruned media-folder file by the start of its hash.
- After any of the fixes, a backup taken before a row was dropped names a file that may
  be gone. Unlabelled backups are kept 3 days. Labelled ones are kept until
  `prune --labelled`; the oldest on pop-mini is from 21 Nov 2026.
- The choices for R-4.2, for the owner:
  - a waiting time longer than any kept backup;
  - a waiting time of days, with sysbak as the way back for an older restore;
  - a check of the kept backups' rows before removal, which reads each compressed copy.

## Alternatives

### A — Delete the file when its row is dropped

Each place that drops a row deletes its file after the commit, only if no other namer
names it.

- **For:**
  - The file goes at once; no leftovers build up.
  - The dropping code knows which file it dropped, so nothing is guessed from a scan.
  - `doc_pictures._remove_unrecorded` already does this for its own new files.
- **Against:**
  - Eight places drop rows today (see the table), and each new one must remember to.
  - It removes no leftover made before the fix: the 34 blobs and the 1 store file stay.
  - A crash between the commit and the delete leaves a leftover for good.
  - The file is often already a blob by then, so it deletes from the file store at once.
    A restore from any backup taken before the drop loses that file (R-4.2).
  - It must make the shared-database check in eight places, or one helper all call.
- **Work at once:** the dropping writer, after its commit, against every other writer.
  Another writer may reuse the same file (`save_media_file`, `put_file`) between the
  check and the delete.
- **A model must check:** R-2.1 to R-2.5 with two writers on one file, one dropping its
  row and one reusing the file; a crash after the commit; every namer, not only
  `item_media`.

### B — A prune pass for leftover files older than a waiting time

`prune_media`, or `lestash media prune`, gains a pass that removes files no namer names,
once they are older than a waiting time. It keeps the shared-database check.

- **For:**
  - One place, beside the guards that already exist.
  - It cleans every leftover, whatever dropped its row, and those made before the fix.
  - A crash anywhere leaves only a leftover, which the next pass removes.
  - The waiting time gives a writer time to record, and backups time to age out (R-4.2).
- **Against:**
  - It must know every namer: `item_media`, content blocks, Kobo manifests, Takeout
    checkpoints, and any new one later. A namer it doesn't know loses its files.
  - A file's age is when it was first written. A writer reusing an old file is not seen
    as young (R-2.4). Writers that reuse a file must touch it, or the pass must recheck
    under the lock, as `prune_media` does.
  - It lists the whole file store, 23,874 files today, on each run.
  - Space comes back only after the waiting time.
- **Work at once:** the pass against every writer: writers saving with no write open,
  writers holding a blob they have not recorded, the Takeout sync between parts, and a
  Kobo snapshot being written.
- **A model must check:** R-2.1 to R-2.5 with a writer at every step between save and
  record; a file reused at the moment it is checked; a namer added under the lock; the
  shared-database check (R-3.1); the waiting time against the oldest kept backup (R-4.2).

### C — Both

The dropping code deletes the file at once, as in A, and the pass of B removes whatever
remains.

- **For:**
  - Space comes back at once in the common case, and the pass catches the rest.
  - Old leftovers are cleaned.
- **Against:**
  - The work and the risks of both: eight places to change, and every namer to know.
  - The quick delete in A gives up the waiting time that protects backups (R-4.2).
  - Two removal paths to model, and to keep in step with each new namer.
- **Work at once:** everything in A and B, and A's delete racing B's pass on one file.
- **A model must check:** all of A and B's checks, with both removal paths running.

### D — Record the dropped file, and remove it later

Each place that drops a row also records the file it named, with the time, in the same
transaction. A pass removes each recorded file once it is older than the waiting time,
and only if no namer names it then.

- **For:**
  - Nothing is guessed from a scan: only files a drop recorded are candidates.
  - The record commits with the drop, so a crash leaves no leftover.
  - The waiting time protects writers and backups, as in B.
- **Against:**
  - It needs a new table and a migration.
  - The eight drop places must each record, as in A.
  - It does not clean the leftovers made before the fix; a one-off run of B's scan would.
  - The removal check still needs every namer, as in B, though on far fewer files.
- **Work at once:** the pass against writers that reuse a recorded file; a drop and a
  new row for the same file in one sync.
- **A model must check:** R-2.1 to R-2.5 for a recorded file a writer reuses before the
  pass; that every drop records its file (R-1.1, R-1.2); the shared-database check.

## Model

Each alternative deletes files while writers run, so it is modelled before any code,
in `docs/models/media-files/`. #430 waits on the model, under the model gate.
