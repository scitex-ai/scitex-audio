#!/usr/bin/env python3
"""Passages leave a recording; the rest joins into one file and nothing else changes."""

import hashlib
import json

import numpy as np
import pytest
import soundfile as sf

from scitex_audio import cut_recording
from scitex_audio._transcription._cut_output import _publish_outputs

RATE = 16000
#: (start, end) of the sounds; between them silence.
SOUNDS = [(1.0, 3.0), (4.0, 6.0), (7.0, 9.0)]


@pytest.fixture
def recording(tmp_path):
    sound = np.zeros(10 * RATE, dtype=np.float32)
    for start, end in SOUNDS:
        times = np.arange(int(start * RATE), int(end * RATE))
        sound[times] = 0.5 * np.sin(2 * np.pi * 220 * times / RATE)
    path = tmp_path / "talk.wav"
    sf.write(path, sound, RATE, subtype="PCM_16")
    return path


@pytest.fixture
def middle_removed(recording, tmp_path):
    """The second sound asked away, with the boundaries in the middle of it."""
    out = tmp_path / "out" / "short.wav"
    report = cut_recording(recording, out, remove=[(4.5, 5.5)])
    return out, report


@pytest.mark.parametrize("bad_transcript", [[], {}, {"segments": None}])
def test_json_transcript_requires_a_segments_list(recording, tmp_path, bad_transcript):
    # Arrange
    transcript = tmp_path / "bad.json"
    transcript.write_text(json.dumps(bad_transcript), encoding="utf-8")
    output = tmp_path / "short.wav"

    # Act
    # Assert
    with pytest.raises(
        ValueError, match="JSON transcript must contain a 'segments' list"
    ):
        cut_recording(recording, output, keep=[(0, 3.5)], transcripts=[transcript])


@pytest.mark.parametrize(
    "invalid_segment",
    [None, {"start": 1}, {"start": "1", "end": 2}, {"start": True, "end": 2}],
)
def test_json_transcript_segment_requires_numeric_times(
    recording, tmp_path, invalid_segment
):
    # Arrange
    transcript = tmp_path / "bad.json"
    transcript.write_text(json.dumps({"segments": [invalid_segment]}), encoding="utf-8")
    output = tmp_path / "short.wav"

    # Act
    # Assert
    with pytest.raises(ValueError, match="JSON transcript segment 1 needs numeric"):
        cut_recording(recording, output, keep=[(0, 3.5)], transcripts=[transcript])


def test_a_boundary_inside_a_sound_moves_outward_into_silence(middle_removed):
    # Arrange
    _, report = middle_removed
    # Act
    ((start, end),) = report["removed"]
    # Assert
    assert 3.0 <= start <= 4.0 and 6.0 <= end <= 7.0


def test_the_new_length_is_the_sum_of_the_kept_passages(middle_removed):
    # Arrange
    out, report = middle_removed
    # Act
    frames = sf.info(str(out)).frames
    # Assert
    assert frames == sum(round((b - a) * RATE) for a, b in report["kept"])


def test_the_kept_sounds_are_unchanged(recording, middle_removed):
    # Arrange
    out, _ = middle_removed
    # Act
    first = sf.read(str(out), dtype="int16")[0][: 3 * RATE]
    # Assert
    assert np.array_equal(first, sf.read(str(recording), dtype="int16")[0][: 3 * RATE])


def test_the_original_is_not_changed(recording, tmp_path):
    # Arrange
    before = hashlib.sha256(recording.read_bytes()).hexdigest()
    # Act
    cut_recording(recording, tmp_path / "short.flac", keep=[(0, 3.5)])
    # Assert
    assert hashlib.sha256(recording.read_bytes()).hexdigest() == before


def test_the_list_beside_the_new_file_holds_the_report(middle_removed):
    # Arrange
    out, report = middle_removed
    # Act
    stored = json.loads(out.with_name("short.wav.cuts.json").read_text())
    # Assert
    assert stored == report


def test_nothing_is_overwritten(recording, middle_removed):
    # Arrange
    out, _ = middle_removed
    # Act
    # Assert
    with pytest.raises(FileExistsError):
        cut_recording(recording, out, remove=[(1, 2)])


def test_a_dry_run_writes_nothing(recording, tmp_path):
    # Arrange
    out = tmp_path / "none" / "short.wav"
    # Act
    cut_recording(recording, out, remove=[(4.5, 5.5)], dry_run=True)
    # Assert
    assert not out.parent.exists()


def test_a_cut_does_not_use_another_runs_temporary_file(recording, tmp_path):
    # Arrange
    other = tmp_path / ".short.part.wav"
    other.write_bytes(b"another cut")
    out = tmp_path / "short.wav"
    # Act
    cut_recording(recording, out, remove=[(4.5, 5.5)])
    # Assert
    assert other.read_bytes() == b"another cut"


@pytest.fixture
def shifted(recording, tmp_path):
    """A transcript with clock times, one line per sound, the middle one removed."""
    text = tmp_path / "talk.txt"
    text.write_text(
        "# times are local time\n## about alpha\n[09:30:01-09:30:02] alpha\n"
        "[09:30:04-09:30:05] bravo\n[09:30:07-09:30:08] charlie\n"
    )
    out = tmp_path / "short.wav"
    report = cut_recording(
        recording,
        out,
        remove=[(4.5, 5.5)],
        transcripts=[text],
        transcript_start="9:30:00",
    )
    return out.with_name("short.wav.txt").read_text(), report


@pytest.mark.parametrize(
    "word, there", [("alpha", True), ("bravo", False), ("charlie", True)]
)
def test_lines_of_a_removed_passage_are_dropped(shifted, word, there):
    # Arrange
    text, _ = shifted
    # Act
    found = f"] {word}" in text
    # Assert
    assert found is there


def test_later_lines_move_up_by_what_was_removed(shifted):
    # Arrange
    text, report = shifted
    # Act
    start = int(7 - report["removed_total_s"])
    # Assert
    assert f"[00:00:{start:02d}-" in text


def test_headings_do_not_go_into_the_new_transcript(shifted):
    # Arrange
    text, _ = shifted
    # Act
    headings = [line for line in text.splitlines() if line.startswith("##")]
    # Assert
    assert headings == []


def test_clock_times_without_the_start_are_refused(recording, tmp_path):
    # Arrange
    text = tmp_path / "talk.txt"
    text.write_text("# times are local time\n[09:30:01-09:30:02] alpha\n")
    # Act
    # Assert
    with pytest.raises(ValueError, match="starts"):
        cut_recording(
            recording, tmp_path / "short.wav", remove=[(4, 5)], transcripts=[text]
        )


def test_a_wrong_start_time_is_refused_rather_than_keeping_removed_words(
    recording, tmp_path
):
    # Arrange
    text = tmp_path / "talk.txt"
    text.write_text("# times are local time\n[09:30:04-09:30:05] bravo\n")
    # Act
    # Assert
    with pytest.raises(ValueError, match="past the end"):
        cut_recording(
            recording,
            tmp_path / "short.wav",
            remove=[(4.5, 5.5)],
            transcripts=[text],
            transcript_start="9:00:00",
        )


SRT = "1\n00:00:01,000 --> 00:00:02,000\nalpha\n\n2\n00:00:04,000 --> 00:00:05,000\nbravo\n"
JSON = '{"text": "alpha bravo", "segments": [{"start": 1, "end": 2, "text": "alpha"}, {"start": 4, "end": 5, "text": "bravo"}]}'


@pytest.mark.parametrize("suffix, content", [(".srt", SRT), (".json", JSON)])
def test_subtitles_and_json_lose_the_removed_words_too(
    recording, tmp_path, suffix, content
):
    # Arrange
    text = tmp_path / f"talk{suffix}"
    text.write_text(content)
    # Act
    cut_recording(
        recording, tmp_path / "short.wav", remove=[(4.5, 5.5)], transcripts=[text]
    )
    # Assert
    assert "bravo" not in (tmp_path / f"short.wav{suffix}").read_text()


def test_subtitle_inside_first_five_milliseconds_of_cut_is_dropped(recording, tmp_path):
    # Arrange
    output = tmp_path / "short.wav"
    dry = cut_recording(recording, output, remove=[(4.5, 5.5)], dry_run=True)
    cut_start = dry["removed"][0][0]
    text = tmp_path / "talk.srt"
    times = f"00:00:{cut_start:06.3f} --> 00:00:{cut_start + 0.005:06.3f}"
    text.write_text(f"1\n{times.replace('.', ',')}\ndrop this cue\n")
    # Act
    cut_recording(recording, output, remove=[(4.5, 5.5)], transcripts=[text])
    # Assert
    assert not output.with_name("short.wav.srt").read_text()


def test_reversed_transcript_interval_is_rejected(recording, tmp_path):
    # Arrange
    text = tmp_path / "talk.json"
    text.write_text('{"segments":[{"start":6,"end":4,"text":"drop this cue"}]}')
    # Act
    # Assert
    with pytest.raises(ValueError, match="transcript"):
        cut_recording(
            recording, tmp_path / "short.wav", remove=[(4.5, 5.5)], transcripts=[text]
        )


def test_publish_collision_rolls_back_only_the_current_cuts_files(tmp_path):
    # Arrange
    stage = tmp_path / "stage"
    stage.mkdir()
    output = tmp_path / "short.wav"
    report = tmp_path / "short.wav.cuts.json"
    output.write_bytes(b"another cut")
    for path in (output, report):
        (stage / path.name).write_bytes(b"this cut")
    # Act
    collided = False
    try:
        _publish_outputs(stage, [report, output])
    except FileExistsError:
        collided = True
    # Assert
    assert (collided, report.exists(), output.read_bytes()) == (
        True,
        False,
        b"another cut",
    )
