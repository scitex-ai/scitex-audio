"""onnxruntime's usage events are off before a package that brings it is loaded."""

import os
import subprocess
import sys

import pytest

SEEN = "import os\nprint('SEEN', os.environ.get('ORT_DISABLE_TELEMETRY'))\nraise ImportError('only looked')\n"
LOADS = {
    "faster_whisper": "from scitex_audio._transcription._transcribe import _load_faster_whisper as load\n"
    "load('tiny', 'cpu', 'int8')",
    "sherpa_onnx": "import scitex_audio._transcription._sherpa as s\n"
    "next(v for v in vars(s).values() if isinstance(v, type) and v.__module__ == s.__name__)()",
}


def _seen(tmp_path, package, given=None):
    """What *package* finds in the environment when our code loads it, in a new process."""
    (tmp_path / f"{package}.py").write_text(SEEN)
    env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
    env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), *(p for p in sys.path if p)])
    env.update({} if given is None else {"ORT_DISABLE_TELEMETRY": given})
    out = subprocess.run([sys.executable, "-c", LOADS[package]], env=env, capture_output=True, text=True)
    return [line for line in out.stdout.splitlines() if line.startswith("SEEN")]


@pytest.mark.parametrize("package", sorted(LOADS))
def test_events_are_off_when_the_package_is_loaded(tmp_path, package):
    # Arrange
    expected = ["SEEN 1"]
    # Act
    seen = _seen(tmp_path, package)
    # Assert
    assert seen == expected


@pytest.mark.parametrize("package", sorted(LOADS))
def test_what_the_environment_already_says_is_kept(tmp_path, package):
    # Arrange
    given = "0"
    # Act
    seen = _seen(tmp_path, package, given)
    # Assert
    assert seen == ["SEEN 0"]
