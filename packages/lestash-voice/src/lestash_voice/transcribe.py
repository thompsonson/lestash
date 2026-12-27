"""Whisper transcription using faster-whisper."""

import functools
import logging
from dataclasses import dataclass
from pathlib import Path

from faster_whisper import WhisperModel
from lestash.core import paths

from lestash_voice.models import DEFAULT_MODEL, MODELS

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionResult:
    """Result of a Whisper transcription."""

    text: str
    language: str
    duration_seconds: float
    model: str


def get_model_path() -> Path:
    """Return the model cache directory (``paths.whisper_models_dir()``), creating it."""
    model_dir = paths.whisper_models_dir()
    model_dir.mkdir(parents=True, exist_ok=True)
    return model_dir


# One at a time: large-v3-turbo alone holds more than 1 GB until another takes its place
@functools.lru_cache(maxsize=1)
def _get_model(model_name: str, device: str) -> WhisperModel:
    """Load and cache a WhisperModel instance."""
    logger.info("Loading whisper model '%s' (device=%s)", model_name, device)
    return WhisperModel(
        model_name,
        device=device,
        compute_type=MODELS.get(model_name, "default"),
        download_root=str(get_model_path()),
    )


def transcribe_file(
    file_path: str | Path,
    model_name: str = DEFAULT_MODEL,
    device: str = "auto",
) -> TranscriptionResult:
    """Transcribe an audio file using faster-whisper.

    Args:
        file_path: Path to audio file (m4a, mp3, wav, etc.).
        model_name: One of ``MODELS``, or another Whisper model's name.
        device: Compute device — "auto", "cpu", or "cuda".

    Returns:
        TranscriptionResult with text, language, duration, and model used.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        msg = f"Audio file not found: {file_path}"
        raise FileNotFoundError(msg)

    model = _get_model(model_name, device)

    logger.info("Transcribing %s", file_path.name)
    # Silent stretches are dropped before Whisper hears them: given silence, it
    # invents phrases such as "Thank you very much." (#454). The transcribe worker
    # does the same (core/transcribe_worker.py)
    segments, info = model.transcribe(str(file_path), vad_filter=True)

    text_parts = [segment.text for segment in segments]
    full_text = " ".join(text_parts).strip()

    logger.info(
        "Transcription complete: %.1fs audio, language=%s",
        info.duration,
        info.language,
    )

    return TranscriptionResult(
        text=full_text,
        language=info.language,
        duration_seconds=round(info.duration, 2),
        model=model_name,
    )
