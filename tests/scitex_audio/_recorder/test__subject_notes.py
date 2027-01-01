from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from scitex_audio.recording_review import append_approved_subject_note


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


def test_conflicting_note_cannot_overwrite_existing_text(private_notes):
    # Arrange
    _append(private_notes, "alpha", "123")

    # Act
    def append_conflicting_note():
        _append(private_notes, "alpha", "123", summary="違う要約")

    # Assert
    with pytest.raises(ValueError, match="different note"):
        append_conflicting_note()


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
