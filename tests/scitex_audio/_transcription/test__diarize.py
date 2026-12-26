"""diarize: labels, top-k posteriors, speech-only embedding, small-speaker merge."""

import pytest

from scitex_audio import Segment, diarize
from scitex_audio._transcription._diarize import speaker_labels

from ._synthetic import ToneEngine, make_audio

# 0-4 s spk0, 4-6 s silence, 6-10 s spk1, 10-13 s spk0, 13-16 s spk2
SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 13, 0), (13, 16, 2)]
AUDIO = make_audio(SCHEDULE)
SEGMENTS = [Segment(0, 4, "a"), Segment(4, 10, "b"), Segment(10, 13, "c"), Segment(13, 16, "d")]


@pytest.fixture(scope="module")
def result():
    return diarize(AUDIO, num_speakers=3, segments=SEGMENTS, engine=ToneEngine())


def test_one_label_per_segment_in_order(result):
    # Arrange
    # Act
    speakers = [t.speaker for t in result.labels]
    # Assert
    assert speakers == ["人A", "人B", "人A", "人C"]


def test_labels_follow_first_appearance(result):
    # Arrange
    # Act
    # Assert
    assert result.speakers == ["人A", "人B", "人C"]


def test_posterior_is_top_k_sorted_and_normalised(result):
    # Arrange
    post = result.labels[0].posterior
    probs = [p for _, p in post]
    # Act
    # Assert
    assert (len(post), probs == sorted(probs, reverse=True), abs(sum(probs) - 1) < 0.01) == (
        3, True, True,
    )  # fmt: skip


def test_clear_speakers_are_confident(result):
    # Arrange
    # Act
    flags = [t.low_confidence for t in result.labels]
    # Assert
    assert not any(flags)


def test_silent_lead_in_is_trimmed_to_speech(result):
    # Arrange
    # Act
    lab = result.labels[1]
    # Assert
    assert (lab.start, lab.end) == (6.0, 10.0)


def test_hard_overlap_label_agrees(result):
    # Arrange
    # Act
    # Assert
    assert result.summary["top1_agrees_with_overlap"] == 1.0


def test_talk_time_per_speaker(result):
    # Arrange
    # Act
    # Assert
    assert result.summary["speaker_talk_seconds"] == {"人A": 7.0, "人B": 4.0, "人C": 3.0}


def test_without_segments_turns_are_labelled():
    # Arrange
    # Act
    d = diarize(AUDIO, num_speakers=3, engine=ToneEngine(), labels="en")
    # Assert
    assert [t.speaker for t in d.labels] == ["Speaker A", "Speaker B", "Speaker A", "Speaker C"]


def test_top_k_limits_posterior_length():
    # Arrange
    # Act
    d = diarize(AUDIO, num_speakers=3, segments=SEGMENTS, engine=ToneEngine(), top_k=1)
    # Assert
    assert len(d.labels[0].posterior) == 1


def test_high_threshold_flags_low_confidence():
    # Arrange
    # Act
    d = diarize(AUDIO, segments=SEGMENTS, engine=ToneEngine(), low_confidence=1.01,
                min_speaker_seconds=0)  # fmt: skip
    # Assert
    assert all(t.low_confidence for t in d.labels)


def test_short_speaker_is_merged_when_count_unknown():
    # Arrange: spk2 talks only 1 s
    audio = make_audio([(0, 5, 0), (5, 10, 1), (10, 11, 2), (11, 15, 0)])
    # Act
    d = diarize(audio, engine=ToneEngine(), min_speaker_seconds=2.0)
    # Assert
    assert (len(d.speakers), len(d.summary["merged_small_speakers"])) == (2, 1)


def test_default_merge_threshold_is_relative_for_short_clips():
    # Arrange: 15 s of speech -> threshold 0.75 s, so the 1 s speaker stays
    audio = make_audio([(0, 5, 0), (5, 10, 1), (10, 11, 2), (11, 15, 0)])
    # Act
    d = diarize(audio, engine=ToneEngine())
    # Assert
    assert (len(d.speakers), d.summary["min_speaker_seconds"]) == (3, 0.8)


def test_chained_merges_report_the_surviving_speaker():
    # Arrange: two short speakers fold away; both end in a surviving label
    audio = make_audio([(0, 6, 0), (6, 7, 1), (7, 8, 2), (8, 14, 0)])
    # Act
    d = diarize(audio, engine=ToneEngine(), min_speaker_seconds=2.0)
    # Assert
    assert {m["into"] for m in d.summary["merged_small_speakers"]} == {"人A"}


def test_known_speaker_count_disables_merge_by_default():
    # Arrange
    audio = make_audio([(0, 5, 0), (5, 10, 1), (10, 11, 2), (11, 15, 0)])
    # Act
    d = diarize(audio, num_speakers=3, engine=ToneEngine())
    # Assert
    assert len(d.speakers) == 3


def test_silence_only_audio_yields_no_labels():
    # Arrange
    audio = make_audio([(0, 3, None)])
    # Act
    d = diarize(audio, engine=ToneEngine())
    # Assert
    assert (d.labels, d.summary["issues"]) == ([], ["no speech found"])


def test_segment_without_speech_is_still_labelled_and_counted():
    # Arrange: segment entirely inside the silent gap
    segs = [Segment(4.2, 5.8, "?")]
    # Act
    d = diarize(AUDIO, num_speakers=3, segments=segs, engine=ToneEngine())
    # Assert
    assert (len(d.labels), d.summary["n_no_speech_overlap"]) == (1, 1)


def test_segments_may_be_dicts_or_tuples():
    # Arrange
    segs = [{"start": 0, "end": 4}, (6, 10)]
    # Act
    d = diarize(AUDIO, num_speakers=3, segments=segs, engine=ToneEngine())
    # Assert
    assert [t.speaker for t in d.labels] == ["人A", "人B"]


@pytest.mark.parametrize("kwargs", [{"top_k": 0}, {"num_speakers": 0}])
def test_invalid_arguments_are_rejected(kwargs):
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        diarize(AUDIO, engine=ToneEngine(), **kwargs)


def test_speaker_labels_styles():
    # Arrange
    # Act
    # Assert
    assert (speaker_labels(2, "ja"), speaker_labels(2, "en"), speaker_labels(2, "P{index}")) == (
        ["人A", "人B"], ["Speaker A", "Speaker B"], ["P1", "P2"],
    )  # fmt: skip


def test_speaker_labels_list_must_cover_all_speakers():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        speaker_labels(3, ["田中", "佐藤"])


def test_speaker_labels_rejects_unknown_style():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        speaker_labels(2, "klingon")


def test_progress_is_monotonic_and_ends_at_one():
    # Arrange
    seen = []
    # Act
    diarize(AUDIO, num_speakers=3, segments=SEGMENTS, engine=ToneEngine(), progress=seen.append)
    # Assert
    assert (seen == sorted(seen), seen[-1]) == (True, 1.0)


def test_known_count_joins_an_odd_noise_and_keeps_both_people_apart():
    # Arrange: two people and a 1 s noise; the engine finds three voices
    audio = make_audio([(0, 8, 0), (8, 9, 2), (9, 17, 1), (17, 25, 0)])
    segs = [Segment(0, 8, "a"), Segment(9, 17, "b"), Segment(17, 25, "c")]
    # Act
    d = diarize(audio, num_speakers=2, segments=segs, engine=ToneEngine())
    # Assert
    assert (len(d.speakers), [t.speaker for t in d.labels]) == (2, ["人A", "人B", "人A"])


class CountingEngine(ToneEngine):
    """Records the speaker count that each pass was asked for."""

    def __init__(self):
        super().__init__()
        self.asked = []

    def diarize(self, samples, num_speakers=None):
        self.asked.append(num_speakers)
        return super().diarize(samples, num_speakers)


def test_engine_counts_freely_when_it_finds_enough_voices():
    # Arrange
    engine = CountingEngine()
    # Act
    diarize(AUDIO, num_speakers=2, engine=engine)
    # Assert
    assert engine.asked == [None]


def test_engine_is_asked_for_the_count_when_it_finds_too_few_voices():
    # Arrange: one voice only, two speakers requested
    engine = CountingEngine()
    # Act
    diarize(make_audio([(0, 6, 0)]), num_speakers=2, engine=engine)
    # Assert
    assert engine.asked == [None, 2]


def test_lopsided_result_is_reported():
    # Arrange: the second speaker has 1 s of 41 s
    audio = make_audio([(0, 20, 0), (20, 21, 1), (21, 41, 0)])
    # Act
    d = diarize(audio, num_speakers=2, engine=ToneEngine())
    # Assert
    assert [i.split(" has only ")[0] for i in d.summary["issues"]] == ["人B"]


def test_balanced_result_reports_no_issue(result):
    # Arrange
    # Act
    # Assert
    assert "issues" not in result.summary


# EOF
