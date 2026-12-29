"""Media API endpoints."""

import logging
import mimetypes
import sqlite3
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from lestash.core.blobs import adopt_media, media_file
from lestash.core.database import (
    add_item_media,
    delete_item_media,
    save_media_file,
)
from lestash.core.exif import taken_at

from lestash_server.deps import get_config, get_db
from lestash_server.models import MediaResponse
from lestash_server.routes.voice import AUDIO_MIME

logger = logging.getLogger(__name__)

router = APIRouter(tags=["media"])


@router.get("/api/media/{media_id}")
def serve_media(media_id: int):
    """Serve a media file by ID.

    Returns the local file if available, otherwise redirects to the remote URL.
    """
    with get_db() as conn:
        row = conn.execute("SELECT * FROM item_media WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Media not found")

        media = dict(row)

    # Prefer the file: from the store, else the media folder
    file_path = media_file(media, get_config())
    if file_path is not None:
        content_type = (
            media["mime_type"]
            or mimetypes.guess_type(str(media["local_path"] or file_path))[0]
            or "application/octet-stream"
        )
        # Only types a browser shows safely stay inline: an HTML page (a NotebookLM app)
        # would run its scripts in this app's origin, so it is a download
        inline = content_type.startswith(("image/", "audio/", "video/")) or (
            content_type == "application/pdf"
        )
        if content_type == "image/svg+xml":
            inline = True  # as before; an <img> runs no scripts
        return FileResponse(
            file_path,
            media_type=content_type,
            content_disposition_type="inline" if inline else "attachment",
            # A stored file is named by its hash: the name it was saved under is kept
            filename=(
                (media["alt_text"] or Path(media["local_path"] or file_path).name)
                if not inline
                else None
            ),
        )

    # Fall back to remote URL (only if it's an actual HTTP URL)
    if media["url"] and media["url"].startswith("http"):
        return RedirectResponse(url=media["url"])

    raise HTTPException(status_code=404, detail="Media file not available")


@router.post("/api/items/{item_id}/media", response_model=MediaResponse, status_code=201)
def upload_media(item_id: int, file: UploadFile):
    """Upload a media attachment to an item."""
    with get_db() as conn:
        row = conn.execute("SELECT source_type FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

        data = file.file.read()
        filename = file.filename or "upload.bin"
        mime = file.content_type
        if not mime or mime == "application/octet-stream":  # the sender doesn't know: ask the name
            # Recordings first: Python calls .webm a video, and the app records in it
            mime = (
                AUDIO_MIME.get(Path(filename).suffix.lower())
                or mimetypes.guess_type(filename)[0]
                or mime
            )

        rel_path = save_media_file(item_id, data, filename, get_config())

        if mime and mime.startswith("image/"):
            media_type = "image"
        elif mime == "application/pdf":
            media_type = "pdf"
        elif mime and mime.startswith("audio/"):
            media_type = "audio"
        else:
            media_type = "image"
        media_id = add_item_media(
            conn,
            item_id,
            media_type=media_type,
            local_path=rel_path,
            mime_type=mime,
            source_origin="upload",
        )
        # An image item is dated when the picture was taken, so images added together
        # sort in the order they were taken, not the order their uploads finished
        if row[0] == "image" and media_type == "image" and (taken := taken_at(data)):
            conn.execute("UPDATE items SET created_at = ? WHERE id = ?", (taken, item_id))
        conn.commit()
        try:
            adopt_media(conn, get_config(), ids=[media_id])  # into the file store
        except sqlite3.Error as e:
            # The upload is saved; the next sync or `lestash media adopt` stores it
            logger.warning("Upload %s not yet in the file store: %s", media_id, e)

    return MediaResponse(
        id=media_id,
        media_type=media_type,
        serve_url=f"/api/media/{media_id}",
    )


@router.delete("/api/media/{media_id}", status_code=204)
def remove_media(media_id: int):
    """Delete a media attachment."""
    with get_db() as conn:
        if not delete_item_media(conn, media_id):
            raise HTTPException(status_code=404, detail="Media not found")
