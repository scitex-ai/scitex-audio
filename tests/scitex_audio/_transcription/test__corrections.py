import json

import pytest

from scitex_audio import Segment
from scitex_audio._transcription._corrections import CORRECTIONS_FILE
from scitex_audio.recording_review import (
    CorrectionConflict,
    latest_corrections,
    save_correction,
    sentence_key,
)


def test_sentence_key_changes_when_machine_text_changes():
    # Arrange
    original = Segment(0.0, 1.0, "First")
    revised = Segment(0.0, 1.0, "Second")
    # Act
    before = sentence_key("recording", 0, original)
    after = sentence_key("recording", 0, revised)
    # Assert
    assert before != after


def test_save_correction_preserves_previous_edits(tmp_path):
    # Arrange
    save_correction(tmp_path, "one", expected_revision=0, text="First", editor="alice")
    # Act
    save_correction(tmp_path, "one", expected_revision=1, text="Second", editor="bob")
    history = json.loads((tmp_path / CORRECTIONS_FILE).read_text())["corrections"]
    # Assert
    assert [(edit["editor"], edit["text"]) for edit in history] == [
        ("alice", "First"),
        ("bob", "Second"),
    ]


def test_save_correction_rejects_an_outdated_revision(tmp_path):
    # Arrange
    save_correction(tmp_path, "one", expected_revision=0, text="First", editor="alice")

    # Act
    def save_outdated():
        save_correction(
            tmp_path, "one", expected_revision=0, text="Second", editor="bob"
        )

    # Assert
    with pytest.raises(CorrectionConflict):
        save_outdated()


def test_latest_corrections_returns_the_latest_edit_by_sentence(tmp_path):
    # Arrange
    save_correction(tmp_path, "one", expected_revision=0, text="First", editor="alice")
    newest = save_correction(
        tmp_path, "one", expected_revision=1, text="Second", editor="bob"
    )
    # Act
    corrections = latest_corrections(tmp_path)
    # Assert
    assert corrections == {"one": newest}
