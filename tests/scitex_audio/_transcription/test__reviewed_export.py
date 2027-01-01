import io
import json

import pytest
from scitex_sdk.file_versions import file_version

from scitex_audio import Segment, Transcript, recording_review
from scitex_audio._transcription._jobs import TranscriptionJobs


@pytest.fixture
def saved_job(tmp_path):
    job = tmp_path / "0123456789abcdef0123456789abcdef"
    job.mkdir()
    source = job / "input.wav"
    source.write_bytes(b"synthetic recording identity")
    raw = Transcript(
        [
            Segment(0.0, 2.0, "旧文。"),
            Segment(60.0, 62.0, "二つ目。"),
            Segment(90.0, 92.0, "三つ目。"),
        ],
        "ja",
        92.0,
    )
    raw_bytes = json.dumps(raw.to_dict(), ensure_ascii=False).encode("utf-8")
    (job / "raw.json").write_bytes(raw_bytes)
    (job / "transcript.txt").write_text(
        "旧文。\n二つ目。\n三つ目。\n", encoding="utf-8"
    )
    (job / "status.json").write_text('{"state":"done"}', encoding="utf-8")
    version = file_version(source)
    first = recording_review.sentence_key(version, 0, raw.segments[0])
    third = recording_review.sentence_key(version, 2, raw.segments[2])
    for key, revision, text in (
        (first, 0, "前の訂正。"),
        (first, 1, "新しい訂正。"),
        (third, 0, "三つ目。"),
    ):
        recording_review.save_correction(
            job, key, expected_revision=revision, text=text, editor="test"
        )
    return job, raw_bytes


def test_reviewed_transcript_returns_latest_text_and_checked_flags(saved_job):
    # Arrange
    job, raw_bytes = saved_job
    # Act
    reviewed, checked = recording_review.load_reviewed_transcript(job)
    # Assert
    assert (
        [segment.text for segment in reviewed.segments],
        checked,
        (job / "raw.json").read_bytes(),
    ) == (["新しい訂正。", "二つ目。", "三つ目。"], [True, False, True], raw_bytes)


@pytest.mark.parametrize("fmt", ["txt", "docx"])
def test_reviewed_minutes_keep_japanese_labels_and_each_unlabelled_timestamp(
    saved_job, fmt
):
    # Arrange
    job, _ = saved_job
    jobs = TranscriptionJobs(job.parent)
    # Act
    data = jobs.minutes(job.name, fmt, title="取材")
    if fmt == "docx":
        docx = pytest.importorskip("docx")
        lines = [p.text for p in docx.Document(io.BytesIO(data)).paragraphs]
    else:
        lines = data.decode("utf-8").splitlines()
    # Assert
    assert list(filter(None, lines)) == [
        "取材",
        "録音時間: 00:01:32",
        "言語: 日本語",
        "文字起こし",
        "[00:00:00]: 新しい訂正。",
        "[00:01:00]: 二つ目。",
        "[00:01:30]: 三つ目。",
    ]


def test_text_export_includes_correction_without_overwriting_machine_output(saved_job):
    # Arrange
    job, _ = saved_job
    jobs = TranscriptionJobs(job.parent)
    # Act
    exported = jobs.export(job.name, "txt").decode("utf-8")
    original = jobs.result(job.name, "txt")
    # Assert
    assert ("新しい訂正。" in exported, "旧文。" in original) == (True, True)


def test_reviewed_transcript_ignores_edits_after_audio_replacement(saved_job):
    # Arrange
    job, _ = saved_job
    (job / "input.wav").write_bytes(b"new recording identity")
    # Act
    reviewed, checked = recording_review.load_reviewed_transcript(job)
    # Assert
    assert ([segment.text for segment in reviewed.segments], checked) == (
        ["旧文。", "二つ目。", "三つ目。"],
        [False, False, False],
    )
