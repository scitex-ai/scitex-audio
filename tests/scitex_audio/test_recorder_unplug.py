import pytest

from scitex_audio.recorder_unplug import can_unplug, unplug_notice


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        ({}, False),
        ({"plugged": 0, "missing": 0, "busy": False}, False),
        ({"plugged": 2, "missing": 1, "busy": False}, False),
        ({"plugged": 2, "missing": 0, "busy": True}, False),
        ({"plugged": 2, "missing": 0, "busy": False}, True),
    ],
)
def test_can_unplug_requires_connection_complete_copies_and_idle_importer(
    report, expected
):
    # Arrange: use the report and expected result from the case.
    # Act
    allowed = can_unplug(report)
    # Assert
    assert allowed is expected


def test_unplug_notice_with_recordings_shows_count_and_duration():
    # Arrange
    report = {"new": 2, "seconds": 61}
    # Act
    notice = unplug_notice(report)
    # Assert
    assert notice == {
        "kind": "DONE",
        "title": "録音機を抜いて大丈夫です",
        "done": [
            {
                "text": "録音2件をノートパソコンに保存しました",
                "sub": ["合計 1分1秒。元の録音と同じ中身です。"],
            },
            {"text": "ランプが点滅していたら、消えてから抜いてください"},
        ],
    }


def test_unplug_notice_without_new_recordings_omits_duration():
    # Arrange
    report = {"new": 0}
    # Act
    notice = unplug_notice(report)
    # Assert
    assert notice["done"][0] == {"text": "新しい録音はありませんでした"}
