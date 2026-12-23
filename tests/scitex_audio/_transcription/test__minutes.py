"""Speaker naming and Markdown / Word minutes."""

import io
import stat

import pytest

from scitex_audio import (
    Segment,
    Transcript,
    apply_speaker_names,
    format_minutes,
    save_minutes,
)
from scitex_audio._transcription._minutes import minutes_bytes, speaker_minutes


def _transcript():
    segs = [
        Segment(0, 4, "おはようございます", "人A", [("人A", 0.9), ("人B", 0.1)]),
        Segment(4, 6, "本日の議題です", "人A", [("人A", 0.8), ("人B", 0.2)]),
        Segment(70, 75, "了解しました", "人B", [("人B", 0.5), ("人A", 0.5)], True),
    ]
    return Transcript(segs, language="ja", duration=75.0,
                      quality={"status": "ok", "n_segments": 3})  # fmt: skip


def test_names_replace_labels_in_segments():
    # Arrange
    tr = _transcript()
    # Act
    named = apply_speaker_names(tr, {"人A": "渡辺"})
    # Assert
    assert [s.speaker for s in named.segments] == ["渡辺", "渡辺", "人B"]


def test_names_replace_labels_in_posteriors():
    # Arrange
    tr = _transcript()
    # Act
    named = apply_speaker_names(tr, {"人B": "新井"})
    # Assert
    assert named.segments[0].posterior == [("人A", 0.9), ("新井", 0.1)]


def test_naming_does_not_mutate_input():
    # Arrange
    tr = _transcript()
    # Act
    apply_speaker_names(tr, {"人A": "渡辺"})
    # Assert
    assert tr.segments[0].speaker == "人A"


def test_speaker_minutes_sorted_by_talk_time():
    # Arrange
    tr = _transcript()
    # Act
    mins = speaker_minutes(tr)
    # Assert
    assert list(mins.items()) == [("人A", 0.1), ("人B", 0.1)]


def test_minutes_merge_consecutive_turns_of_one_speaker():
    # Arrange
    tr = apply_speaker_names(_transcript(), {"人A": "渡辺"})
    # Act
    md = format_minutes(tr, title="定例会議")
    # Assert
    assert "**[00:00:00] 渡辺:** おはようございます 本日の議題です" in md


def test_minutes_mark_low_confidence_turns():
    # Arrange
    tr = _transcript()
    # Act
    md = format_minutes(tr)
    # Assert
    assert "**[00:01:10] 人B?:** 了解しました" in md


def test_minutes_header_lists_duration_and_speakers():
    # Arrange
    tr = _transcript()
    # Act
    md = format_minutes(tr, title="定例会議", date="2026-12-16")
    # Assert
    assert ("# 定例会議" in md, "- **Duration:** 00:01:15" in md,
            "- **Date:** 2026-12-16" in md) == (True, True, True)  # fmt: skip


def test_save_minutes_md_is_private(tmp_path):
    # Arrange
    out = tmp_path / "minutes.md"
    # Act
    save_minutes(_transcript(), out)
    # Assert
    assert stat.S_IMODE(out.stat().st_mode) == 0o600


def test_docx_minutes_contain_the_transcript():
    # Arrange
    docx = pytest.importorskip("docx")
    tr = apply_speaker_names(_transcript(), {"人A": "渡辺"})
    # Act
    doc = docx.Document(io.BytesIO(minutes_bytes(tr, "docx", title="定例会議")))
    text = "\n".join(p.text for p in doc.paragraphs)
    # Assert
    assert "[00:00:00] 渡辺: おはようございます 本日の議題です" in text


def test_unknown_minutes_suffix_is_rejected(tmp_path):
    # Arrange
    out = tmp_path / "minutes.pdf"
    # Act
    # Assert
    with pytest.raises(ValueError):
        save_minutes(_transcript(), out)
