import pytest

from scitex_audio._recorder._usb import track_connections


def test_initial_poll_seeds_state_without_events():
    # Arrange
    present = {"first"}
    # Act
    result = track_connections(
        {}, present, now_ns=100_000_000_000, now_s=100, initialized=False
    )
    # Assert
    assert result == ({"first": None}, [])


def test_absence_keeps_the_first_disconnection_time():
    # Arrange
    original = {"first": None, "second": 90}
    # Act
    result = track_connections(
        original, set(), now_ns=100_000_000_000, now_s=100, initialized=True
    )
    # Assert
    assert result == ({"first": 100, "second": 90}, [])


@pytest.mark.parametrize(
    ("elapsed", "reports"), [(599, False), (600, False), (601, True)]
)
def test_reconnect_requires_more_than_ten_minutes(elapsed, reports):
    # Arrange
    second = 100 + elapsed
    event = second * 10**9
    # Act
    result = track_connections(
        {"first": 100}, {"first"}, now_ns=event, now_s=second, initialized=True
    )
    # Assert
    assert result == ({"first": None}, [event] if reports else [])


def test_event_numbers_follow_sorted_positions_including_connected_devices():
    # Arrange
    original = {"a": None, "c": 1}
    present = {"c", "b", "a"}
    # Act
    result = track_connections(
        original,
        present,
        now_ns=700_000_000_000,
        now_s=700,
        initialized=True,
    )

    # Assert
    assert result == (
        {"a": None, "b": None, "c": None},
        [700_000_000_001, 700_000_000_002],
    )
