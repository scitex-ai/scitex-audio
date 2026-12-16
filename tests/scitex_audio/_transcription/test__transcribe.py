"""transcribe_audio: decode settings, Transcript shape, loop guard, audio IO."""

import numpy as np
import pytest
import soundfile as sf

from scitex_audio import TranscriptQualityError, transcribe_audio
from scitex_audio._transcription._audio import load_audio
from scitex_audio._transcription._transcribe import FASTER_WHISPER_OPTIONS

from ._synthetic import RecordingWhisper

SILENCE = np.zeros(16000 * 10, dtype=np.float32)
TEXTS = [f"会議の発言その{i}です" for i in range(12)]


def test_segments_are_stripped_and_timed():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    tr = transcribe_audio(SILENCE, language="ja", model=model)
    # Assert
    assert (tr.segments[1].start, tr.segments[1].end, tr.segments[1].text) == (
        2.0, 4.0, "会議の発言その1です",
    )  # fmt: skip


def test_validated_decode_settings_are_passed_to_the_model():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    transcribe_audio(SILENCE, language="ja", model=model)
    call = model.calls[0]
    # Assert
    assert {k: call[k] for k in FASTER_WHISPER_OPTIONS} == FASTER_WHISPER_OPTIONS


def test_vad_filter_is_on_by_default():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    transcribe_audio(SILENCE, model=model)
    # Assert
    assert model.calls[0]["vad_filter"] is True


def test_vad_off_drops_vad_parameters():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    transcribe_audio(SILENCE, model=model, vad=False)
    # Assert
    assert "vad_parameters" not in model.calls[0]


def test_decode_options_override_defaults():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    transcribe_audio(SILENCE, model=model, decode_options={"beam_size": 1})
    # Assert
    assert model.calls[0]["beam_size"] == 1


def test_quality_report_is_attached():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    tr = transcribe_audio(SILENCE, model=model)
    # Assert
    assert (tr.quality["status"], tr.quality["n_segments"]) == ("ok", 12)


def test_duration_comes_from_the_decoded_audio():
    # Arrange
    model = RecordingWhisper(TEXTS)
    # Act
    tr = transcribe_audio(SILENCE, model=model)
    # Assert
    assert tr.duration == 10.0


def test_looping_output_raises_by_default():
    # Arrange
    model = RecordingWhisper(["ご視聴ありがとうございました"] * 30)
    # Act
    # Assert
    with pytest.raises(TranscriptQualityError):
        transcribe_audio(SILENCE, model=model)


def test_looping_output_can_be_kept_with_warn():
    # Arrange
    model = RecordingWhisper(["ご視聴ありがとうございました"] * 30)
    # Act
    tr = transcribe_audio(SILENCE, model=model, on_loop="warn")
    # Assert
    assert tr.quality["status"] == "loop"


def test_unknown_backend_is_rejected():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        transcribe_audio(SILENCE, backend="cloud")


def test_whisper_cpp_backend_needs_a_file():
    # Arrange
    # Act
    # Assert
    with pytest.raises(TypeError):
        transcribe_audio(SILENCE, backend="whisper.cpp", model="tiny")


def test_load_audio_resamples_files_to_16k(tmp_path):
    # Arrange: 1 s at 8 kHz
    path = tmp_path / "tone.wav"
    sf.write(path, np.sin(np.arange(8000) / 8000 * 2 * np.pi * 440) * 0.3, 8000)
    # Act
    x = load_audio(path)
    # Assert
    assert (x.dtype, abs(x.size - 16000) <= 32) == (np.float32, True)


def test_load_audio_rejects_missing_file(tmp_path):
    # Arrange
    # Act
    # Assert
    with pytest.raises(FileNotFoundError):
        load_audio(tmp_path / "missing.mp3")


def test_load_audio_reports_undecodable_file(tmp_path):
    # Arrange
    path = tmp_path / "broken.mp3"
    path.write_bytes(b"not audio")
    # Act
    # Assert
    with pytest.raises(RuntimeError):
        load_audio(path)


def test_load_audio_rejects_stereo_arrays():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        load_audio(np.zeros((2, 100), dtype=np.float32))


def test_progress_reaches_one_as_segments_decode():
    # Arrange: 5 segments x 2 s over 10 s of audio
    model = RecordingWhisper(TEXTS[:5])
    seen = []
    # Act
    transcribe_audio(SILENCE, model=model, progress=seen.append)
    # Assert
    assert seen == [0.2, 0.4, 0.6, 0.8, 1.0]
