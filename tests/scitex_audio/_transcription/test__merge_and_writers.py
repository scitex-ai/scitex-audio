"""merge_diarization, transcribe_and_diarize and the txt/srt/json writers."""

import json
import stat

import numpy as np
import pytest

from scitex_audio import (
    Segment,
    Transcript,
    diarize,
    format_transcript,
    merge_diarization,
    save_transcript,
    transcribe_and_diarize,
)

from ._synthetic import RecordingWhisper, ToneEngine, make_audio

SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 14, 0)]
AUDIO = make_audio(SCHEDULE)


def _transcript():
    segs = [Segment(0, 4, "おはようございます"), Segment(4, 10, "本日の議題です"),
            Segment(10, 14, "了解しました")]  # fmt: skip
    return Transcript(segs, language="ja", duration=14.0)


def test_positional_merge_sets_speakers():
    # Arrange
    tr = _transcript()
    d = diarize(AUDIO, num_speakers=2, segments=tr.segments, engine=ToneEngine())
    # Act
    out = merge_diarization(tr, d)
    # Assert
    assert [s.speaker for s in out.segments] == ["人A", "人B", "人A"]


def test_positional_merge_trims_silent_lead_in():
    # Arrange
    tr = _transcript()
    d = diarize(AUDIO, num_speakers=2, segments=tr.segments, engine=ToneEngine())
    # Act
    out = merge_diarization(tr, d)
    # Assert
    assert (out.segments[1].start, out.meta["diarization"]["n_trimmed_to_speech"]) == (6.0, 1)


def test_merge_does_not_mutate_input():
    # Arrange
    tr = _transcript()
    d = diarize(AUDIO, num_speakers=2, segments=tr.segments, engine=ToneEngine())
    # Act
    merge_diarization(tr, d)
    # Assert
    assert tr.segments[0].speaker is None


def test_overlap_merge_when_diarized_without_segments():
    # Arrange
    tr = _transcript()
    d = diarize(AUDIO, num_speakers=2, engine=ToneEngine())
    # Act
    out = merge_diarization(tr, d)
    # Assert
    assert ([s.speaker for s in out.segments], out.meta["diarization"]["match"]) == (
        ["人A", "人B", "人A"], "max-overlap",
    )  # fmt: skip


def test_transcribe_and_diarize_pipeline():
    # Arrange
    texts = ["おはようございます", "本日の議題です", "了解しました"]
    model = RecordingWhisper(texts, step=4.0)
    # Act: segments 0-4, 4-8, 8-12 against speakers 0 | gap+1 | 1->0
    tr = transcribe_and_diarize(
        AUDIO, num_speakers=2, transcribe_options={"model": model},
        diarize_options={"engine": ToneEngine()},
    )  # fmt: skip
    # Assert
    assert [s.speaker for s in tr.segments][:2] == ["人A", "人B"]


def test_transcribe_and_diarize_can_skip_speakers():
    # Arrange
    model = RecordingWhisper(["一", "二"])
    # Act
    tr = transcribe_and_diarize(AUDIO, speakers=False, transcribe_options={"model": model})
    # Assert
    assert tr.segments[0].speaker is None


def _labelled():
    tr = _transcript()
    d = diarize(AUDIO, num_speakers=2, segments=tr.segments, engine=ToneEngine())
    out = merge_diarization(tr, d)
    out.segments[2].low_confidence = True
    return out


def test_txt_line_format():
    # Arrange
    out = _labelled()
    p = out.segments[0].confidence
    # Act
    lines = format_transcript(out, "txt").splitlines()
    # Assert
    assert lines[1] == f"[00:00:00] 人A({p:.2f}): おはようございます"


def test_txt_marks_low_confidence_with_question_mark():
    # Arrange
    out = _labelled()
    # Act
    last = format_transcript(out, "txt").splitlines()[-1]
    # Assert
    assert "?): 了解しました" in last


def test_txt_without_speakers_has_no_header():
    # Arrange
    # Act
    text = format_transcript(_transcript(), "txt")
    # Assert
    assert text.splitlines()[0] == "[00:00:00] おはようございます"


def test_srt_block_has_index_times_and_speaker():
    # Arrange
    # Act
    srt = format_transcript(_labelled(), "srt")
    # Assert
    assert srt.split("\n\n")[1] == "2\n00:00:06,000 --> 00:00:10,000\n人B: 本日の議題です"


def test_json_round_trip():
    # Arrange
    out = _labelled()
    # Act
    back = Transcript.from_dict(json.loads(format_transcript(out, "json")))
    # Assert
    assert [(s.speaker, s.posterior) for s in back.segments] == [
        (s.speaker, s.posterior) for s in out.segments
    ]


def test_save_writes_private_files(tmp_path):
    # Arrange
    out = _labelled()
    # Act
    paths = save_transcript(out, tmp_path / "out", stem="meeting")
    modes = {k: stat.S_IMODE(p.stat().st_mode) for k, p in paths.items()}
    # Assert
    assert (sorted(p.name for p in paths.values()), set(modes.values())) == (
        ["meeting.json", "meeting.srt", "meeting.txt"], {0o600},
    )  # fmt: skip


def test_save_to_file_path_uses_its_stem(tmp_path):
    # Arrange
    # Act
    paths = save_transcript(_transcript(), tmp_path / "x.txt", formats=["txt"])
    # Assert
    assert paths["txt"] == tmp_path / "x.txt"


def test_unknown_format_is_rejected():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError, match="docx"):
        format_transcript(_transcript(), "docx")


def test_transcript_text_joins_segments():
    # Arrange
    # Act
    # Assert
    assert _transcript().text == "おはようございます 本日の議題です 了解しました"


def test_audio_array_is_reused_not_re_decoded():
    # Arrange
    model = RecordingWhisper(["一"])
    # Act
    transcribe_and_diarize(AUDIO, speakers=False, transcribe_options={"model": model})
    # Assert
    assert model.calls[0]["n_samples"] == np.asarray(AUDIO).size
