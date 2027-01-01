from datetime import datetime, timedelta, timezone

import pytest

from scitex_audio._recorder._notices import overnight_release_at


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
