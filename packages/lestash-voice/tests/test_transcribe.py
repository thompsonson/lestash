"""Tests for voice transcription module."""

import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

import pytest
from lestash.core import paths
from lestash_voice import transcribe
from lestash_voice.transcribe import TranscriptionResult, _get_model, transcribe_file

# Read at import, before the test environment moves HOME and clears XDG_*: where the
# real Whisper models are
REAL_WHISPER_MODELS = paths.whisper_models_dir()


def _make_mock_model(segments, info):
    """Create a mock WhisperModel that returns the given segments and info."""
    mock_model = MagicMock()
    mock_model.transcribe.return_value = (segments, info)
    return mock_model


class TestTranscribeFile:
    """Test transcribe_file function."""

    def test_file_not_found(self, tmp_path):
        """Should raise FileNotFoundError for missing file."""
        with pytest.raises(FileNotFoundError, match="Audio file not found"):
            transcribe_file(tmp_path / "nonexistent.mp3")

    def test_transcribe_success(self, tmp_path):
        """Should return transcription result from Whisper."""
        audio_file = tmp_path / "test.mp3"
        audio_file.write_bytes(b"fake audio")

        mock_segment_1 = MagicMock()
        mock_segment_1.text = "Hello world."
        mock_segment_2 = MagicMock()
        mock_segment_2.text = "This is a test."

        mock_info = MagicMock()
        mock_info.duration = 5.5
        mock_info.language = "en"

        mock_model = _make_mock_model([mock_segment_1, mock_segment_2], mock_info)

        with patch("lestash_voice.transcribe._get_model", return_value=mock_model):
            result = transcribe_file(audio_file, model_name="base.en")

        assert isinstance(result, TranscriptionResult)
        assert result.text == "Hello world. This is a test."
        assert result.language == "en"
        assert result.duration_seconds == 5.5
        assert result.model == "base.en"
        mock_model.transcribe.assert_called_once_with(str(audio_file), vad_filter=True)

    def test_transcribe_empty(self, tmp_path):
        """Should return empty text when no speech detected."""
        audio_file = tmp_path / "silence.wav"
        audio_file.write_bytes(b"fake silence")

        mock_info = MagicMock()
        mock_info.duration = 2.0
        mock_info.language = "en"

        mock_model = _make_mock_model([], mock_info)

        with patch("lestash_voice.transcribe._get_model", return_value=mock_model):
            result = transcribe_file(audio_file)

        assert result.text == ""
        assert result.duration_seconds == 2.0


class TestGetModel:
    """How each model is loaded (#506)."""

    @pytest.fixture(autouse=True)
    def _none_held(self, monkeypatch):
        monkeypatch.setattr(transcribe, "_held", None)

    @pytest.mark.parametrize(
        ("name", "compute_type"),
        [
            ("base.en", "default"),
            ("base", "int8"),
            ("small", "int8"),
            ("large-v3-turbo", "int8"),
            ("tiny", "default"),  # not in the list: the command line takes any
        ],
    )
    def test_number_format(self, name, compute_type):
        with patch("lestash_voice.transcribe.WhisperModel") as whisper:
            _get_model(name, "cpu")
        assert whisper.call_args.args == (name,)
        assert whisper.call_args.kwargs["compute_type"] == compute_type

    def test_the_old_model_goes_before_the_new_one_loads(self):
        """Two models are never in memory together."""
        loaded = weakref.WeakSet()
        loads = []

        class Model:
            def __init__(self, name, **_kwargs):
                loads.append((name, len(loaded)))
                loaded.add(self)

        with patch("lestash_voice.transcribe.WhisperModel", Model):
            for name in ("small", "small", "large-v3-turbo", "small"):
                _get_model(name, "cpu")
        assert loads == [("small", 0), ("large-v3-turbo", 0), ("small", 0)]

    def test_a_model_that_fails_to_load_is_not_held(self):
        with (
            patch("lestash_voice.transcribe.WhisperModel", side_effect=RuntimeError("no disk")),
            pytest.raises(RuntimeError),
        ):
            _get_model("small", "cpu")
        with patch("lestash_voice.transcribe.WhisperModel") as whisper:
            assert _get_model("small", "cpu") is whisper.return_value

    def test_recordings_take_turns(self, tmp_path):
        """A second recording waits until the first has been read to its end."""
        audio_file = tmp_path / "memo.wav"
        audio_file.write_bytes(b"fake audio")
        busy, most = 0, 0

        class Model:
            def __init__(self, *_args, **_kwargs):
                pass

            def transcribe(self, *_args, **_kwargs):
                def segments():
                    nonlocal busy, most
                    busy += 1
                    most = max(most, busy)
                    time.sleep(0.05)
                    busy -= 1
                    yield MagicMock(text="Bonjour.")

                return segments(), MagicMock(duration=1.0, language="fr")

        names = ["small", "large-v3-turbo", "small", "base"]
        with (
            patch("lestash_voice.transcribe.WhisperModel", Model),
            ThreadPoolExecutor(4) as pool,
        ):
            results = list(pool.map(lambda n: transcribe_file(audio_file, model_name=n), names))
        assert most == 1
        assert [r.model for r in results] == names


class TestSilence:
    """Silence gives no text, with the real model (#454). Skipped where it isn't downloaded."""

    def test_silence_invents_nothing(self, tmp_path, monkeypatch):
        import wave

        from lestash_voice.transcribe import DEFAULT_MODEL

        if not any(REAL_WHISPER_MODELS.glob(f"*{DEFAULT_MODEL}")):
            pytest.skip(f"Whisper model {DEFAULT_MODEL} is not downloaded")
        monkeypatch.setattr(transcribe, "get_model_path", lambda: REAL_WHISPER_MODELS)
        audio_file = tmp_path / "pause.wav"
        with wave.open(str(audio_file), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 16000 * 20)  # 20 s of silence

        result = transcribe_file(audio_file)

        assert result.text == ""


class TestVoiceSource:
    """Test VoiceSource plugin."""

    def test_plugin_attributes(self):
        from lestash_voice.source import VoiceSource

        plugin = VoiceSource()
        assert plugin.name == "voice"
        assert plugin.description

    def test_sync_yields_nothing(self):
        from lestash_voice.source import VoiceSource

        plugin = VoiceSource()
        items = list(plugin.sync({}))
        assert items == []

    def test_get_commands_returns_typer(self):
        from lestash_voice.source import VoiceSource

        plugin = VoiceSource()
        app = plugin.get_commands()
        assert app is not None
