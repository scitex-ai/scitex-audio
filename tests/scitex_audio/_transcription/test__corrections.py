import io
import json

import pytest
from scitex_sdk.file_versions import file_version

from scitex_audio import Segment, Transcript, recording_review
from scitex_audio._transcription._corrections import (
    CORRECTIONS_FILE,
    CorrectionUnavailable,
)
from scitex_audio._transcription._jobs import TranscriptionJobs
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


EXPECTED_MINUTES = [
    "取材",
    "録音時間: 00:01:32",
    "言語: 日本語",
    "文字起こし",
    "[00:00:00]: 新しい訂正。",
    "[00:01:00]: 二つ目。",
    "[00:01:30]: 三つ目。",
]


def test_reviewed_plain_minutes_keep_japanese_labels_and_each_timestamp(saved_job):
    # Arrange
    job, _ = saved_job
    jobs = TranscriptionJobs(job.parent)
    # Act
    lines = jobs.minutes(job.name, "txt", title="取材").decode("utf-8").splitlines()
    # Assert
    assert list(filter(None, lines)) == EXPECTED_MINUTES


def test_reviewed_word_minutes_keep_japanese_labels_and_each_timestamp(saved_job):
    # Arrange
    docx = pytest.importorskip("docx")
    job, _ = saved_job
    jobs = TranscriptionJobs(job.parent)
    # Act
    data = jobs.minutes(job.name, "docx", title="取材")
    lines = [p.text for p in docx.Document(io.BytesIO(data)).paragraphs]
    # Assert
    assert list(filter(None, lines)) == EXPECTED_MINUTES


def test_text_export_includes_correction_without_overwriting_machine_output(saved_job):
    # Arrange
    job, _ = saved_job
    jobs = TranscriptionJobs(job.parent)
    # Act
    exported = jobs.export(job.name, "txt").decode("utf-8")
    original = jobs.result(job.name, "txt")
    # Assert
    assert ("新しい訂正。" in exported, "旧文。" in original) == (True, True)


@pytest.mark.parametrize("fmt", ["txt", "md", "docx"])
def test_export_refuses_when_reviewed_recording_has_moved(saved_job, fmt):
    # Arrange
    job, _ = saved_job
    (job / "input.wav").rename(job.parent / "moved.wav")
    jobs = TranscriptionJobs(job.parent)
    # Act
    export = jobs.export
    # Assert
    with pytest.raises(ValueError, match="recording is unavailable"):
        export(job.name, fmt)


@pytest.mark.parametrize("fmt", ["txt", "md", "docx"])
def test_export_refuses_when_reviewed_recording_has_changed(saved_job, fmt):
    # Arrange
    job, _ = saved_job
    (job / "input.wav").write_bytes(b"new recording identity")
    jobs = TranscriptionJobs(job.parent)
    # Act
    export = jobs.export
    # Assert
    with pytest.raises(ValueError, match="do not match this recording or transcript"):
        export(job.name, fmt)


@pytest.mark.parametrize("fmt", ["txt", "md", "docx"])
def test_export_refuses_when_saved_corrections_are_missing(saved_job, fmt):
    # Arrange
    job, _ = saved_job
    (job / CORRECTIONS_FILE).rename(job.parent / "missing-corrections.json")
    jobs = TranscriptionJobs(job.parent)
    # Act
    export = jobs.export
    # Assert
    with pytest.raises(ValueError, match="correction file is missing"):
        export(job.name, fmt)


def test_review_reads_history_saved_before_missing_file_tracking(saved_job):
    # Arrange
    job, _ = saved_job
    marker = job / "corrections.expected"
    marker.rename(job.parent / marker.name)
    # Act
    reviewed, _ = recording_review.load_reviewed_transcript(job)
    # Assert
    assert reviewed.segments[0].text == "新しい訂正。"


@pytest.mark.parametrize("fmt", ["txt", "md", "docx"])
@pytest.mark.parametrize("payload", [{}, {"text": None}, {"text": " "}])
def test_export_refuses_malformed_saved_correction(saved_job, fmt, payload):
    # Arrange
    job, _ = saved_job
    path = job / CORRECTIONS_FILE
    history = json.loads(path.read_text(encoding="utf-8"))
    latest = history["corrections"][1]
    del latest["text"]
    latest.update(payload)
    path.write_text(json.dumps(history), encoding="utf-8")
    jobs = TranscriptionJobs(job.parent)
    # Act
    export = jobs.export
    # Assert
    with pytest.raises(CorrectionUnavailable, match="correction file is invalid"):
        export(job.name, fmt)
