import pytest

from scitex_audio._recorder._busy import combined, volume_status


@pytest.mark.parametrize(
    ("code", "response", "expected"),
    [
        (0, b"attached", 1),
        (0, b"absent", 0),
        (0, b"unknown", 2),
        (0, b"", 2),
        (255, b"absent", 2),
        (255, b"attached", 2),
    ],
)
def test_volume_status_interprets_probe_reply(code, response, expected):
    # Arrange
    result = (code, response)
    # Act
    status = volume_status(result)
    # Assert
    assert status == expected


@pytest.mark.parametrize(
    ("lock", "volume", "expected"),
    [
        (0, 0, 0),
        (0, 1, 1),
        (0, 2, 2),
        (1, 0, 1),
        (1, 1, 1),
        (1, 2, 1),
        (2, 0, 2),
        (2, 1, 1),
        (2, 2, 2),
        (0, 255, 2),
    ],
)
def test_combined_status_preserves_busy_and_unknown(lock, volume, expected):
    # Arrange
    probes = (lock, volume)
    # Act
    status = combined(*probes)
    # Assert
    assert status == expected
