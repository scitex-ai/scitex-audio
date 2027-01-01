#!/usr/bin/env python3
"""Tests for scitex_audio._relay._server (the ``scitex-audio relay`` HTTP server).

The real server runs in a daemon thread on a free local port; requests go
over real HTTP. ``/speak`` is not exercised (it would play audio).
"""

import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

from scitex_audio._relay import RelayClient
from scitex_audio._relay._server import run_relay_server


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def _wait_until_up(url: str) -> None:
    for _ in range(100):
        try:
            _status(url + "/health")
            return
        except (urllib.error.URLError, ConnectionError):
            time.sleep(0.05)


@pytest.fixture(scope="module")
def relay_url():
    port = _free_port()
    threading.Thread(
        target=run_relay_server,
        kwargs={"host": "127.0.0.1", "port": port},
        daemon=True,
    ).start()
    url = f"http://127.0.0.1:{port}"
    _wait_until_up(url)
    yield url


def _get_json(url: str):
    with urllib.request.urlopen(url, timeout=10) as resp:
        return resp.status, json.loads(resp.read())


def test_health_reports_healthy(relay_url):
    # Arrange
    # Act
    _, body = _get_json(relay_url + "/health")
    # Assert
    assert body["status"] == "healthy"


def test_list_backends_answers_200(relay_url):
    # Arrange
    # Act
    status, _ = _get_json(relay_url + "/list_backends")
    # Assert
    assert status == 200


def test_list_backends_carries_fallback_order(relay_url):
    # Arrange
    # Act
    _, body = _get_json(relay_url + "/list_backends")
    # Assert
    assert body["fallback_order"][0] == "elevenlabs"


def test_unknown_path_answers_404(relay_url):
    # Arrange
    # Act
    status = _status(relay_url + "/nope")
    # Assert
    assert status == 404



def test_the_packages_own_client_can_list_the_backends(relay_url):
    # Arrange
    client = RelayClient(relay_url, timeout=5)
    # Act
    answer = client.list_backends()
    # Assert
    assert (answer["success"], isinstance(answer["available"], list)) == (True, True)


def test_the_server_can_still_be_imported_from_its_old_place():
    # Arrange
    from scitex_audio import mcp_server

    # Act
    old = mcp_server.run_relay_server
    # Assert
    assert old is run_relay_server


# EOF
