import shutil
import struct
import wave

import pytest

from scitex_audio.recording_review import waveform_peaks


@pytest.fixture
def sample_audio(tmp_path):
    path = tmp_path / "samples.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(struct.pack("<h", 8192) * 4000)
        audio.writeframes(struct.pack("<h", 24576) * 4000)
    yield path


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="waveform needs ffmpeg")
@pytest.mark.parametrize(("duration", "expected_peak"), [(0.5, 0.25), (1.0, 0.75)])
def test_waveform_peaks_uses_only_the_requested_audio(
    sample_audio, duration, expected_peak
):
    # Arrange
    # Act
    peaks = waveform_peaks(sample_audio, duration)
    # Assert
    assert max(peaks) == pytest.approx(expected_peak)


@pytest.mark.parametrize("duration", [0, -1, float("nan"), float("inf")])
def test_waveform_peaks_rejects_invalid_duration(duration):
    # Arrange
    path = "unused.wav"
    # Act
    # Assert
    with pytest.raises(ValueError, match="finite and positive"):
        waveform_peaks(path, duration)
