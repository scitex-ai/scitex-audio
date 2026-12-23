"""Opening the app to the network says that it has no login."""

import pytest

from scitex_audio._cli._commands._gui import _warn_if_open


@pytest.mark.parametrize(
    ("host", "warned"), [("0.0.0.0", True), ("192.168.1.5", True), ("127.0.0.1", False), ("localhost", False)]
)
def test_only_a_host_open_to_others_is_warned_about(host, warned, capsys):
    # Arrange
    # Act
    _warn_if_open(host)
    # Assert
    assert ("no login" in capsys.readouterr().err) == warned
