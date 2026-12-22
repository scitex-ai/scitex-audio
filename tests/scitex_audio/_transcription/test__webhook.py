"""Completion webhooks: URL policy and a real POST to a local HTTP server."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from scitex_audio._transcription._webhook import post_webhook, validate_webhook_url


class _Recorder(BaseHTTPRequestHandler):
    received: list = []

    def do_POST(self):  # noqa: N802 - http.server API
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Recorder.received.append(json.loads(body))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/internal")
        else:
            self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Recorder.received = []
    httpd = HTTPServer(("127.0.0.1", 0), _Recorder)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.mark.parametrize("url", ["ftp://example.com/x", "file:///etc/passwd", "http:///nohost"])
def test_non_http_urls_are_rejected(url):
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        validate_webhook_url(url, allow_private=True)


def test_embedded_credentials_are_rejected():
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError, match="credentials"):
        validate_webhook_url("https://user:pw@example.com/hook", allow_private=True)


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "[::ffff:127.0.0.1]"])
def test_private_addresses_are_rejected_by_default(host):
    # Arrange
    url = f"http://{host}/hook"
    # Act
    # Assert
    with pytest.raises(ValueError, match="non-public"):
        validate_webhook_url(url)


def test_private_addresses_allowed_when_trusted():
    # Arrange
    url = "http://127.0.0.1:9/hook"
    # Act
    accepted = validate_webhook_url(url, allow_private=True)
    # Assert
    assert accepted == url


def test_post_delivers_the_job_status(server):
    # Arrange
    status = {"id": "abc", "state": "done"}
    # Act
    outcome = post_webhook(server + "/hook", status, allow_private=True)
    # Assert
    assert (outcome, _Recorder.received[0]["job"]) == ("ok (200)", status)


def test_redirects_are_not_followed(server):
    # Arrange
    status = {"id": "abc", "state": "done"}
    # Act
    outcome = post_webhook(server + "/redirect", status, allow_private=True)
    # Assert
    assert outcome.startswith("failed:")


def test_a_name_that_changes_after_the_check_does_not_reach_an_internal_host(
    server, monkeypatch
):
    # Arrange: the first answer is public, every later one is this machine
    port = int(server.rsplit(":", 1)[1])
    real, asked = socket.getaddrinfo, []

    def rebinding(host, *args, **kwargs):
        asked.append(host)
        return real("93.184.215.14" if len(asked) == 1 else "127.0.0.1", *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", rebinding)
    # Act
    outcome = post_webhook(f"http://rebinding.example:{port}/hook", {"id": "x"})
    # Assert
    assert ("non-public" in outcome, _Recorder.received) == (True, [])


def test_refused_url_is_reported_not_raised():
    # Arrange
    # Act
    outcome = post_webhook("http://127.0.0.1/hook", {"id": "x"})
    # Assert
    assert outcome.startswith("failed:")
