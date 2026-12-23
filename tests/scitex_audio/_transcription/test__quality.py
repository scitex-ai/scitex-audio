"""Hallucination-loop guard: segment count, unique ratio, chars/min."""

import pytest

from scitex_audio._transcription._models import Segment, Transcript
from scitex_audio._transcription._quality import (
    TranscriptQualityError,
    assess_quality,
    check_quality,
)

VARIED = [f"今日は議題{i}について話します" for i in range(40)]


def test_whisper_cpp_style_loop_is_classified_as_loop():
    # Arrange: 165 identical lines + 1, as whisper.cpp small -bs 1 produced
    texts = ["ご視聴ありがとうございました"] * 165 + ["はい"]
    # Act
    q = assess_quality(texts, duration=74 * 60)
    # Assert
    assert q["status"] == "loop"


def test_loop_report_counts_unique_segments():
    # Arrange
    texts = ["同じ文です"] * 165 + ["違う文です"]
    # Act
    q = assess_quality(texts, duration=600)
    # Assert
    assert (q["n_segments"], q["n_unique"]) == (166, 2)


def test_varied_transcript_is_ok():
    # Arrange
    # Act
    q = assess_quality(VARIED, duration=600)
    # Assert
    assert q["status"] == "ok"


def test_chars_per_min_counts_text_without_whitespace():
    # Arrange: 60 chars over 2 minutes
    texts = ["あ" * 30, "い " * 30]
    # Act
    q = assess_quality(texts, duration=120)
    # Assert
    assert q["chars_per_min"] == 30.0


def test_repeated_short_backchannels_do_not_count_as_a_run():
    # Arrange: "はい" ten times in a row amid varied speech
    texts = VARIED[:20] + ["はい"] * 10 + VARIED[20:]
    # Act
    q = assess_quality(texts, duration=600)
    # Assert
    assert q["max_repeat_run"] == 1


def test_eight_identical_long_segments_in_a_row_is_a_loop():
    # Arrange
    texts = VARIED[:30] + ["これは繰り返される文章です"] * 8
    # Act
    q = assess_quality(texts, duration=600)
    # Assert
    assert q["status"] == "loop"


def test_no_segments_is_empty():
    # Arrange
    # Act
    q = assess_quality([], duration=60)
    # Assert
    assert q["status"] == "empty"


def test_thresholds_are_overridable():
    # Arrange
    texts = VARIED[:30] + ["これは繰り返される文章です"] * 8
    # Act
    q = assess_quality(texts, duration=600, thresholds={"loop_repeat_run": 100})
    # Assert
    assert q["status"] == "warn"


def _transcript(texts):
    segs = [Segment(i, i + 1, t) for i, t in enumerate(texts)]
    return Transcript(segs, duration=len(texts), quality=assess_quality(texts, len(texts)))


def _raised(fn):
    try:
        fn()
    except TranscriptQualityError as e:
        return e
    return None


def test_check_quality_raise_carries_the_transcript():
    # Arrange
    tr = _transcript(["ループしている文章"] * 20)
    # Act
    err = _raised(lambda: check_quality(tr, on_loop="raise"))
    # Assert
    assert getattr(err, "transcript", None) is tr


def test_check_quality_warn_does_not_raise(caplog):
    # Arrange
    tr = _transcript(["ループしている文章"] * 20)
    # Act
    check_quality(tr, on_loop="warn")
    # Assert
    assert "loop" in caplog.text


def test_check_quality_rejects_unknown_policy():
    # Arrange
    tr = _transcript(VARIED)
    # Act
    # Assert
    with pytest.raises(ValueError):
        check_quality(tr, on_loop="explode")
