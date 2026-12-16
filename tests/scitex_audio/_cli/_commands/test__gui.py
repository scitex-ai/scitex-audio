"""``scitex-audio gui``: the four canonical verbs and a real served round trip.

The end-to-end tests start the real ``gui serve`` in a subprocess on a free
port. The project root is a temporary folder, and the SDK state file is
redirected with ``SCITEX_SCITEX_AUDIO_GUI_STATE``, so the developer's
runtime state is never touched.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import click
import pytest
from click.testing import CliRunner

from scitex_audio._cli._commands._gui import register

pytest.importorskip("scitex_sdk")
pytest.importorskip("django")


def _group():
    group = click.Group()
    register(group)
    return group


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str, timeout: float = 5.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@pytest.fixture
def served(tmp_path):
    root = tmp_path / "projects"
    (root / "demo").mkdir(parents=True)
    state = tmp_path / "gui.json"
    port = _free_port()
    env = {**os.environ, "SCITEX_SCITEX_AUDIO_GUI_STATE": str(state)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "scitex_audio", "gui", "serve", "--port", str(port),
         "--working-dir", str(root)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )  # fmt: skip
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            _get(base + "/?project=demo", timeout=1)
            break
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.3)
    yield base, env
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_gui_group_has_the_four_canonical_verbs():
    # Arrange
    group = _group()
    # Act
    verbs = set(group.commands["gui"].commands)
    # Assert
    assert verbs == {"serve", "open", "status", "stop"}


def test_status_json_reports_not_running_for_unused_state(tmp_path):
    # Arrange
    env = {"SCITEX_SCITEX_AUDIO_GUI_STATE": str(tmp_path / "gui.json")}
    # Act
    result = CliRunner().invoke(_group(), ["gui", "status", "--json"], env=env)
    # Assert
    assert json.loads(result.stdout)["running"] is False


def test_stop_without_server_says_not_running(tmp_path):
    # Arrange
    env = {"SCITEX_SCITEX_AUDIO_GUI_STATE": str(tmp_path / "gui.json")}
    # Act
    result = CliRunner().invoke(_group(), ["gui", "stop", "-y"], env=env)
    # Assert
    assert result.stdout.strip() == "Not running."


def test_served_page_renders_the_app_for_a_project(served):
    # Arrange
    base, _ = served
    # Act
    status, body = _get(base + "/?project=demo")
    # Assert
    assert (status, b"data-stx-app-header" in body) == (200, True)


def test_served_api_lists_project_transcriptions(served):
    # Arrange
    base, _ = served
    # Act
    status, body = _get(base + "/api/v1/audio/transcriptions?project=demo")
    # Assert
    assert (status, json.loads(body)["data"]) == (200, [])


def test_served_unknown_project_is_404(served):
    # Arrange
    base, _ = served
    # Act
    status, _body = _get(base + "/?project=no-such-project")
    # Assert
    assert status == 404


def test_status_sees_the_served_instance(served):
    # Arrange
    _, env = served
    # Act
    out = subprocess.run([sys.executable, "-m", "scitex_audio", "gui", "status", "--json"],
                         env=env, capture_output=True, text=True, timeout=30)  # fmt: skip
    # Assert
    assert json.loads(out.stdout)["running"] is True
