"""Tests for voice transcription module."""

from unittest.mock import MagicMock, patch

import pytest
from lestash_voice.transcribe import TranscriptionResult, transcribe_file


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


class TestSilence:
    """Silence gives no text, with the real model (#454). Skipped where it isn't downloaded."""

    def test_silence_invents_nothing(self, tmp_path, monkeypatch):
        import os
        import pwd
        import wave

        from lestash.core import paths
        from lestash_voice import transcribe
        from lestash_voice.transcribe import DEFAULT_MODEL

        # Tests run with HOME in a temporary folder; the model is under the real one,
        # wherever paths puts it there
        with monkeypatch.context() as real:
            real.setenv("HOME", pwd.getpwuid(os.getuid()).pw_dir)
            models = paths.whisper_models_dir()
        if not any(models.glob(f"*{DEFAULT_MODEL}")):
            pytest.skip(f"Whisper model {DEFAULT_MODEL} is not downloaded")
        monkeypatch.setattr(transcribe, "get_model_path", lambda: models)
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
