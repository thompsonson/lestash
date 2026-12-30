"""Voice note endpoints — LLM refinement, audio upload, and transcription."""

import asyncio
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import APIRouter, Form, HTTPException, UploadFile
from lestash.core import paths
from lestash_voice.models import DEFAULT_MODEL, MODELS
from lestash_voice.source import SUPPORTED_EXTENSIONS

from lestash_server.models import (
    RefineRequest,
    RefineResponse,
    SpeechModels,
    TranscribeRecordingRequest,
    TranscribeResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/voice", tags=["voice"])

# What a browser plays each kept recording as. A phone's own name for a type (audio/m4a)
# and the system's guess (audio/mp4a-latm) are not always ones it knows.
AUDIO_MIME = {
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}

# A kept recording's own text: its transcripts are the notes under it
RECORDING_TEXT = "(audio recording)"

DEFAULT_PROMPT = (
    "Clean up this voice note transcript. Fix grammar, remove filler words "
    "(um, uh, like, you know), improve punctuation, and organize into clear "
    "paragraphs. Maintain the original meaning and tone. Return only the "
    "cleaned text, no commentary."
)


def _get_llm_url() -> str:
    return os.environ.get("LESTASH_LLM_URL", "http://localhost:4000")


@router.post("/refine", response_model=RefineResponse)
def refine_transcript(body: RefineRequest):
    """Refine a transcript using an LLM via OpenAI-compatible API."""
    llm_url = _get_llm_url()
    prompt = body.prompt or DEFAULT_PROMPT
    model = body.model or os.environ.get("LESTASH_LLM_MODEL", "claude-sonnet-4-20250514")

    try:
        resp = httpx.post(
            f"{llm_url}/chat/completions",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": body.text},
                ],
                "temperature": 0.3,
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        data = resp.json()

        refined = data["choices"][0]["message"]["content"]
        model_used = data.get("model", model)

        return RefineResponse(
            refined_text=refined,
            model_used=model_used,
            prompt_used=prompt,
        )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=503,
            detail=f"LLM proxy not reachable at {llm_url}. "
            "Configure LESTASH_LLM_URL or start LiteLLM proxy.",
        ) from None
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"LLM proxy error: {e.response.status_code} {e.response.text[:200]}",
        ) from None
    except (KeyError, IndexError) as e:
        raise HTTPException(
            status_code=502,
            detail=f"Unexpected LLM response format: {e}",
        ) from None


@router.post("/upload")
async def upload_audio(file: UploadFile):
    """Upload raw audio file to cache directory."""
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 50MB)")

    cache_dir = paths.voice_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)

    original = Path(file.filename or "recording.wav").name or "recording.wav"
    filename = f"voice-{uuid.uuid4().hex}-{original}"
    filepath = cache_dir / filename
    filepath.write_bytes(data)

    return {"path": f"voice/{filename}", "size": len(data)}


@router.get("/models", response_model=SpeechModels)
def speech_models(recording_id: int | None = None):
    """The speech models ``/transcribe`` accepts, and the one it uses if none is named.

    With ``recording_id``, also those that kept recording has a transcript from.
    """
    from lestash_server.deps import get_db

    used: list[str] = []
    if recording_id is not None:
        with get_db() as conn:
            used = [m for m in MODELS if m in _models_used(conn, recording_id)]
    return SpeechModels(default=DEFAULT_MODEL, models=list(MODELS), used=used)


@router.post("/transcribe", response_model=TranscribeResponse, status_code=201)
async def transcribe_audio(
    file: UploadFile,
    model: str = Form(DEFAULT_MODEL),
    title: str | None = Form(None),
    parent_id: int | None = Form(None),
    keep_recording: bool = Form(False),
):
    """Upload an audio file, transcribe via Whisper, and save as a voice note.

    Accepts aac, m4a, mp3, wav, ogg, flac, or webm files (max 50MB). With ``parent_id``
    the note goes under that item (#114). If the item is deleted while the audio is
    transcribed, the note is saved on its own, and the response's ``parent_id`` is None.
    ``model`` is one of ``GET /models``; any other name is refused before the upload is read.

    With ``keep_recording`` the recording is the item, with its audio, and the transcript
    is a note under it that names the model (#506). Both are saved once the transcript is
    ready, together: a failure saves neither. Without it, the audio is deleted.
    """
    from lestash.core.blobs import BlobStore, store_root
    from lestash.core.database import add_item_media, upsert_item, write_transaction
    from lestash.models.item import ItemCreate
    from lestash_voice.transcribe import transcribe_file

    from lestash_server.deps import get_config, get_db

    # Validate file extension
    original_filename = file.filename or "recording.wav"
    ext = Path(original_filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported format: {ext}. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )

    _check_model(model)

    # Read and size-check
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 50MB)")

    if parent_id is not None:
        with get_db() as conn:
            if not _item_exists(conn, parent_id):
                raise HTTPException(status_code=404, detail=f"Item {parent_id} not found")

    # Save to temp file for transcription
    cache_dir = paths.voice_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Its own name: another recording called the same may be waiting its turn
    temp_path = cache_dir / f"voice-{uuid.uuid4().hex}{ext}"
    temp_path.write_bytes(data)

    blob = None
    try:
        try:
            result = await asyncio.to_thread(transcribe_file, str(temp_path), model_name=model)
        except Exception as e:
            logger.exception("Transcription failed for %s", original_filename)
            raise HTTPException(status_code=500, detail=f"Transcription failed: {e}") from None
        if not result.text:
            raise HTTPException(status_code=422, detail="No speech detected in audio")
        if keep_recording:
            # Into the file store before the write opens: no slow work inside it (#401)
            store = BlobStore(store_root(get_config()))
            try:
                blob = await asyncio.to_thread(store.put_file, temp_path)
            except OSError as e:
                logger.exception("Could not keep the recording %s", original_filename)
                raise HTTPException(
                    status_code=500, detail=f"Could not keep the recording: {e}"
                ) from None
    finally:
        temp_path.unlink(missing_ok=True)

    # Save as item
    source_id = f"voice-file-{uuid.uuid4().hex[:8]}-{Path(original_filename).stem}"
    note_title = title or Path(original_filename).stem
    file_info = {
        "duration_seconds": result.duration_seconds,
        "original_filename": original_filename,
        "input_type": "file",
    }
    heard_by = {"model": result.model, "language": result.language}
    now = datetime.now(UTC)
    item = ItemCreate(
        source_type="voice",
        source_id=source_id,
        title=note_title,
        content=result.text if blob is None else RECORDING_TEXT,
        created_at=now,
        is_own_content=True,
        metadata=file_info | heard_by if blob is None else file_info,
    )

    transcript_id = None
    with get_db() as conn, write_transaction(conn):
        # Transcribing takes a while: the item may have been deleted since
        if parent_id is not None and _item_exists(conn, parent_id):
            item.parent_id = parent_id
        item_id = upsert_item(conn, item, _commit=False)
        if blob is not None:
            add_item_media(
                conn,
                item_id,
                media_type="audio",
                mime_type=AUDIO_MIME[ext],
                alt_text=original_filename,
                source_origin="upload",
                sha256=blob.sha256,
                size=blob.size,
                _commit=False,
            )
            transcript = ItemCreate(
                source_type="voice",
                source_id=f"{source_id}-transcript-{result.model}",
                title=f"{note_title} ({result.model})",
                content=result.text,
                created_at=now,
                is_own_content=True,
                parent_id=item_id,
                metadata=heard_by | {"input_type": "transcript"},
            )
            transcript_id = upsert_item(conn, transcript, _commit=False)

    return TranscribeResponse(
        text=result.text,
        language=result.language,
        duration_seconds=result.duration_seconds,
        model=result.model,
        item_id=item_id,
        title=note_title,
        parent_id=item.parent_id,
        transcript_id=transcript_id,
    )


@router.post(
    "/recordings/{item_id}/transcripts", response_model=TranscribeResponse, status_code=201
)
async def transcribe_recording(item_id: int, body: TranscribeRecordingRequest):
    """Transcribe a kept recording with another model, as one more note under it (#506).

    One transcript for each model: a second is refused with a 409 while the first is
    under the recording. Nothing is saved if it fails, or if the recording is deleted meanwhile.
    """
    from lestash.core.blobs import media_file
    from lestash.core.database import upsert_item, write_transaction
    from lestash.models.item import ItemCreate
    from lestash_voice.transcribe import transcribe_file

    from lestash_server.deps import get_config, get_db

    model = body.model
    _check_model(model)
    used = HTTPException(
        status_code=409, detail=f"This recording already has a transcript from {model}"
    )
    with get_db() as conn:
        if not _item_exists(conn, item_id):
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        media = conn.execute(
            """
            SELECT m.* FROM item_media m JOIN items i ON i.id = m.item_id
            WHERE i.id = ? AND i.source_type = 'voice' AND m.media_type = 'audio'
              AND m.superseded_at IS NULL
            ORDER BY m.position, m.id LIMIT 1
            """,
            (item_id,),
        ).fetchone()
        audio = media_file(dict(media), get_config()) if media else None
        if audio is None:
            raise HTTPException(status_code=400, detail="This item has no recording kept")
        if model in _models_used(conn, item_id):
            raise used

    try:
        result = await asyncio.to_thread(transcribe_file, str(audio), model_name=model)
    except Exception as e:
        logger.exception("Transcription failed for item %s", item_id)
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}") from None
    if not result.text:
        raise HTTPException(status_code=422, detail="No speech detected in audio")

    # Transcribing takes a while: look again at what there is now
    with get_db() as conn, write_transaction(conn):
        recording = conn.execute("SELECT title FROM items WHERE id = ?", (item_id,)).fetchone()
        if recording is None:
            raise HTTPException(status_code=404, detail="The recording was deleted meanwhile")
        if model in _models_used(conn, item_id):
            raise used
        title = f"{recording['title'] or 'Recording'} ({model})"
        transcript = ItemCreate(
            source_type="voice",
            # Its own id: an earlier transcript may have been moved to another item
            source_id=f"voice-transcript-{uuid.uuid4().hex}",
            title=title,
            content=result.text,
            created_at=datetime.now(UTC),
            is_own_content=True,
            parent_id=item_id,
            metadata={"model": model, "language": result.language, "input_type": "transcript"},
        )
        transcript_id = upsert_item(conn, transcript, _commit=False)

    return TranscribeResponse(
        text=result.text,
        language=result.language,
        duration_seconds=result.duration_seconds,
        model=model,
        item_id=item_id,
        title=title,
        parent_id=item_id,
        transcript_id=transcript_id,
    )


def _check_model(model: str) -> None:
    """Any other name would be looked for, and downloaded, as someone's model."""
    if model not in MODELS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown model: {model}. Models: {', '.join(MODELS)}",
        )


def _models_used(conn, item_id: int) -> set[str]:
    """The models the transcripts under a recording name."""
    rows = conn.execute(
        """
        SELECT json_extract(metadata, '$.model') FROM items
        WHERE parent_id = ? AND source_type = 'voice'
          AND json_extract(metadata, '$.input_type') = 'transcript'
        """,
        (item_id,),
    )
    return {row[0] for row in rows}


def _item_exists(conn, item_id: int) -> bool:
    return conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone() is not None
