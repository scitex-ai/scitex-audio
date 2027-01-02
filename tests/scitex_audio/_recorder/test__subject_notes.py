from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from scitex_audio.recording_review import (
    append_approved_subject_note,
    archive_selected_subject_notes,
)


@pytest.fixture
def private_notes(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    return directory


def _append(
    directory, subject, recording, summary="合意した手順", excerpt="次に記録する。"
):
    return append_approved_subject_note(
        directory,
        subject,
        recording_id=recording,
        started_at=datetime(2027, 1, 2, tzinfo=timezone.utc),
        summary=summary,
        excerpt=excerpt,
    )


def test_writes_private_notes_by_subject(private_notes):
    # Arrange
    first = private_notes / "alpha.txt"
    second = private_notes / "beta.txt"
    # Act
    _append(private_notes, "alpha", "123")
    _append(private_notes, "beta", "456")
    _append(private_notes, "alpha", "789")
    # Assert
    alpha = first.read_text(encoding="utf-8")
    assert (
        alpha.count("合意した手順"),
        "2027-01-02T00:00:00+00:00" in alpha,
        "次に記録する。" in alpha,
        alpha.index("123") < alpha.index("789"),
        "456" in alpha,
        "456" in second.read_text(encoding="utf-8"),
        first.stat().st_mode & 0o777,
    ) == (2, True, True, True, False, True, 0o600)


def test_retries_do_not_duplicate_approved_text(private_notes):
    # Arrange
    _append(private_notes, "alpha", "123", excerpt="一行目\n\n二行目")
    # Act
    added = _append(private_notes, "alpha", "123", excerpt="一行目\n\n二行目")
    # Assert
    output = (private_notes / "alpha.txt").read_text(encoding="utf-8")
    assert (added, output.count("二行目")) == (False, 1)


def test_concurrent_retries_keep_one_entry_per_recording(private_notes):
    # Arrange
    numbers = ["123", "456", "123"]
    # Act
    with ThreadPoolExecutor(max_workers=2) as pool:
        added = list(
            pool.map(lambda number: _append(private_notes, "alpha", number), numbers)
        )
    # Assert
    output = (private_notes / "alpha.txt").read_text(encoding="utf-8")
    assert (sum(added), output.count("録音番号 123"), output.count("録音番号 456")) == (
        2,
        1,
        1,
    )


def test_refuses_a_note_in_a_directory_visible_to_others(private_notes):
    # Arrange
    private_notes.chmod(0o755)

    # Act
    def append_to_visible_directory():
        _append(private_notes, "alpha", "123")

    # Assert
    with pytest.raises(PermissionError, match="private directory"):
        append_to_visible_directory()


def test_refuses_an_existing_subject_file_with_wider_permissions(private_notes):
    # Arrange
    _append(private_notes, "alpha", "123")
    (private_notes / "alpha.txt").chmod(0o644)

    # Act
    def append_to_visible_file():
        _append(private_notes, "alpha", "456")

    # Assert
    with pytest.raises(PermissionError, match="private file"):
        append_to_visible_file()


@pytest.fixture
def review_plan():
    first = {
        "subject_id": "alpha",
        "started_at": "2027-01-02T09:00:00+09:00",
        "summary": "一つ目の要約",
        "excerpt": "一つ目の引用",
    }
    second = {**first, "subject_id": "beta", "excerpt": "二つ目の引用"}
    return [
        {
            "number": "123",
            "routes": {
                "first": "一つ目の要約\n一つ目の引用",
                "second": "一つ目の要約\n二つ目の引用",
            },
            "subject_notes": {"first": [first], "second": [second]},
        }
    ]


def test_partial_approval_archives_only_selected_routes(private_notes, review_plan):
    # Arrange
    selected = [("123", "first", review_plan[0]["routes"]["first"])]
    destinations = {"alpha": private_notes, "beta": private_notes}
    # Act
    count = archive_selected_subject_notes(review_plan, selected, destinations)
    # Assert
    assert (count, sorted(path.name for path in private_notes.glob("*.txt"))) == (
        1,
        ["alpha.txt"],
    )


def test_retry_restores_missing_passage_at_same_recording_time(
    private_notes, review_plan
):
    # Arrange
    row = review_plan[0]
    first = row["subject_notes"]["first"][0]
    second = {**first, "excerpt": "同じ時刻の別の引用"}
    row["subject_notes"]["first"].append(second)
    row["routes"]["first"] += "\n" + second["excerpt"]
    selected = [("123", "first", row["routes"]["first"])]
    destinations = {"alpha": private_notes}
    _append(private_notes, "alpha", "123", first["summary"], first["excerpt"])
    # Act
    added = archive_selected_subject_notes(review_plan, selected, destinations)
    retried = archive_selected_subject_notes(review_plan, selected, destinations)
    # Assert
    output = (private_notes / "alpha.txt").read_text(encoding="utf-8")
    assert (
        added,
        retried,
        output.count(first["excerpt"]),
        output.count(second["excerpt"]),
    ) == (1, 0, 1, 1)


def test_approval_cannot_archive_unshared_text(private_notes, review_plan):
    # Arrange
    row = review_plan[0]
    row["subject_notes"]["first"][0]["summary"] = "別の内容"
    selected = [("123", "first", row["routes"]["first"])]

    # Act
    def archive():
        archive_selected_subject_notes(review_plan, selected, {"alpha": private_notes})

    # Assert
    with pytest.raises(ValueError, match="missing from the approved handover"):
        archive()
