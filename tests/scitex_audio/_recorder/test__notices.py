from datetime import datetime, timedelta, timezone

import pytest

from scitex_audio._recorder._notices import (
    handover_notice_ids,
    intake_notice_groups,
    intake_notice_length_lines,
    overnight_release_at,
)


@pytest.mark.parametrize(
    ("stamp", "release"),
    [
        ("2026-12-31T22:59:59+09:00", None),
        ("2026-12-31T23:00:00+09:00", "2027-01-01T07:00:00+09:00"),
        ("2027-01-01T00:00:00+09:00", "2027-01-01T07:00:00+09:00"),
        ("2027-01-01T06:59:59+09:00", "2027-01-01T07:00:00+09:00"),
        ("2027-01-01T07:00:00+09:00", None),
    ],
)
def test_overnight_notices_use_local_morning(stamp, release):
    # Arrange
    local = timezone(timedelta(hours=9))
    timestamp_ns = int(datetime.fromisoformat(stamp).timestamp()) * 10**9
    expected = datetime.fromisoformat(release) if release else None
    # Act
    actual = overnight_release_at(timestamp_ns, local)
    # Assert
    assert actual == expected


@pytest.mark.parametrize(
    ("offset", "expected_order"), [(-1, ("day",)), (0, ("night", "day"))]
)
def test_intake_groups_hold_night_batch_until_morning(offset, expected_order):
    # Arrange
    local = timezone(timedelta(hours=9))
    morning = datetime(2027, 1, 1, 7, tzinfo=local)
    cutoff = int(datetime(2026, 12, 31, 21, tzinfo=local).timestamp()) * 10**9
    hour = 3600 * 10**9
    day, evening, early = (cutoff + hours * hour for hours in (1, 2, 6))
    reported = day + 1
    records = [
        (evening, None, 3.0),
        (day, None, -1.0),
        (cutoff, None, 11.0),
        (reported, None, 2.0),
        (day + 2, None, None),
        (early, None, 4.0),
    ]
    expected = {
        "day": (None, [(day, -1.0)]),
        "night": (morning, [(evening, 3.0), (early, 4.0)]),
    }
    # Act
    groups = intake_notice_groups(
        records, {reported}, cutoff, morning.timestamp() + offset, local
    )
    # Assert
    assert list(groups.items()) == [expected[group] for group in expected_order]


@pytest.mark.parametrize(
    ("batch", "expected"),
    [
        ([(1, 0.0)], ["合計 0分0秒"]),
        ([(1, 29.9), (2, 30.3)], ["合計 1分0秒"]),
        ([(1, -1.0)], ["長さを計測できなかった録音 1件"]),
        (
            [(1, 61.3), (2, -1.0), (3, -1.0)],
            ["計測済み 1分1秒", "長さを計測できなかった録音 2件"],
        ),
    ],
)
def test_intake_notice_describes_measured_and_unknown_lengths(batch, expected):
    # Arrange
    recordings = iter(batch)
    # Act
    actual = intake_notice_length_lines(recordings)
    # Assert
    assert actual == expected


@pytest.mark.parametrize(
    ("cutoff", "expected"),
    [(None, [4, 8, 12]), (8, [4, 8]), (3, []), (0, [])],
)
def test_handover_notices_require_delivery_and_accepted_intake(cutoff, expected):
    # Arrange
    delivered = {12, 8, 4, 1}
    intake_accepted = {12, 8, 4, 2}
    # Act
    actual = handover_notice_ids(delivered, intake_accepted, cutoff)
    # Assert
    assert actual == expected
