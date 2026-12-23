"""Two findings of the first run on a real recording (a public press conference, 2026-12-23)."""

import pytest

from scitex_audio._transcription._quality import assess_quality
from scitex_audio._transcription._transcribe import _open_model


class StoredModel:
    """Opens like faster-whisper's model, of which some are on this machine."""

    stored = {"small"}
    opened: list = []

    def __init__(self, name, device, compute_type, local_files_only=False):
        if local_files_only and name not in self.stored:
            raise FileNotFoundError(name)
        StoredModel.opened.append((name, "machine" if local_files_only else "host"))


@pytest.mark.parametrize(
    ("name", "source"), [("small", "machine"), ("large-v3-turbo", "host")]
)
def test_the_model_host_is_asked_only_for_a_model_that_is_not_here(name, source):
    # Arrange
    StoredModel.opened = []
    # Act
    _open_model(StoredModel, name, "cpu", "int8")
    # Assert
    assert StoredModel.opened == [(name, source)]


def test_waiting_music_is_no_loop():
    # Arrange
    texts = ["[音楽]"] * 14 + ["ただいまより会見を行います。", "はじめに発言がございます。"]
    # Act
    quality = assess_quality(texts, 600)
    # Assert
    assert (quality["status"] != "loop", quality["n_segments"]) == (True, 2)


def test_the_same_sentence_again_and_again_is_still_a_loop():
    # Arrange
    texts = ["ご視聴ありがとうございました"] * 14
    # Act
    quality = assess_quality(texts, 600)
    # Assert
    assert quality["status"] == "loop"


def test_a_recording_with_nothing_but_music_has_no_speech():
    # Arrange
    texts = ["[音楽]", " (拍手) ", "♪〜♪"]
    # Act
    quality = assess_quality(texts, 60)
    # Assert
    assert quality["status"] == "empty"
