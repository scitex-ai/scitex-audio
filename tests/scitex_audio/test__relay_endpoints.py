"""The relay server itself answers, not a stand-in for it."""

import socket
import threading
import time

import pytest

from scitex_audio._relay import RelayClient
from scitex_audio.mcp_server import run_relay_server


@pytest.fixture(scope="module")
def relay():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    threading.Thread(
        target=run_relay_server, kwargs={"host": "127.0.0.1", "port": port}, daemon=True
    ).start()
    client = RelayClient(f"http://127.0.0.1:{port}", timeout=5)
    for _ in range(50):
        if client.is_available():
            break
        time.sleep(0.1)
    return client


def test_the_backends_can_be_listed(relay):
    # Arrange
    # Act
    answer = relay.list_backends()
    # Assert
    assert (answer["success"], isinstance(answer["available"], list)) == (True, True)
