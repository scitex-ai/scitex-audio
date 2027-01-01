"""whisper.cpp path: configurable timeout and loop report.

A small executable stands in for ``whisper-cli``: it is a real program run
by the real subprocess code path, printing whisper-cli's line format.
"""

import os
import sys
import textwrap

import click
import numpy as np
import pytest
import soundfile as sf
from click.testing import CliRunner

from scitex_audio import transcribe, transcribe_audio
from scitex_audio._cli._commands._stt import EXIT_LOOP, register
from scitex_audio._stt import DEFAULT_TIMEOUT, resolve_stt_timeout

ENV_KEYS = (
    "SCITEX_AUDIO_STT_TIMEOUT",
    "SCITEX_AUDIO_WHISPER_CLI",
    "SCITEX_AUDIO_WHISPER_MODEL",
)


@pytest.fixture(autouse=True)
def restore_env():
    previous = {k: os.environ.get(k) for k in ENV_KEYS}
    yield
    for k, v in previous.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _fake_cli(tmp_path, lines, sleep=0.0, stderr=b"", returncode=0):
    body = textwrap.dedent(
        f"""\
        #!{sys.executable}
        import sys
        import time
        time.sleep({sleep})
        for i, text in enumerate({lines!r}):
            line = f"[00:00:{{i:02d}}.000 --> 00:00:{{i + 1:02d}}.000]  {{text}}"
            sys.stdout.buffer.write(line.encode("utf-8") + b"\\n")
        sys.stderr.buffer.write({stderr!r})
        sys.exit({returncode})
        """
    )
    path = tmp_path / "whisper-cli"
    path.write_text(body, encoding="utf-8")
    path.chmod(0o700)
    return str(path)


@pytest.fixture
def wav(tmp_path):
    path = tmp_path / "clip.wav"
    sf.write(path, np.zeros(16000, dtype=np.float32), 16000)
    return str(path)


@pytest.fixture
def model_file(tmp_path):
    path = tmp_path / "ggml-fake.bin"
    path.write_bytes(b"")  # never read by the stand-in executable
    return str(path)


def test_timeout_default_is_120():
    # Arrange
    os.environ.pop("SCITEX_AUDIO_STT_TIMEOUT", None)
    # Act
    # Assert
    assert resolve_stt_timeout() == DEFAULT_TIMEOUT == 120.0


def test_timeout_env_var_is_used():
    # Arrange
    os.environ["SCITEX_AUDIO_STT_TIMEOUT"] = "900"
    # Act
    # Assert
    assert resolve_stt_timeout() == 900.0


def test_explicit_timeout_beats_env():
    # Arrange
    os.environ["SCITEX_AUDIO_STT_TIMEOUT"] = "900"
    # Act
    # Assert
    assert resolve_stt_timeout(30) == 30.0


def test_zero_timeout_means_no_limit():
    # Arrange
    # Act
    # Assert
    assert resolve_stt_timeout(0) is None


def test_non_numeric_env_timeout_fails_loudly():
    # Arrange
    os.environ["SCITEX_AUDIO_STT_TIMEOUT"] = "forever"
    # Act
    # Assert
    with pytest.raises(ValueError):
        resolve_stt_timeout()


def test_slow_whisper_cli_times_out_at_the_given_limit(tmp_path, wav, model_file):
    # Arrange
    cli = _fake_cli(tmp_path, ["hello"], sleep=5)
    # Act
    result = transcribe(wav, whisper_cli=cli, model_path=model_file, timeout=0.5)
    # Assert
    assert (result["success"], "0.5s limit" in result["error"]) == (False, True)


def test_success_result_carries_quality(tmp_path, wav, model_file):
    # Arrange
    cli = _fake_cli(tmp_path, [f"line {i} text" for i in range(12)])
    # Act
    result = transcribe(wav, whisper_cli=cli, model_path=model_file)
    # Assert
    assert result["quality"]["status"] == "ok"


def test_looping_whisper_cli_is_reported(tmp_path, wav, model_file):
    # Arrange
    cli = _fake_cli(tmp_path, ["ご視聴ありがとうございました"] * 20)
    # Act
    result = transcribe(wav, whisper_cli=cli, model_path=model_file)
    # Assert
    assert result["quality"]["status"] == "loop"


def test_transcribe_audio_whisper_cpp_backend_returns_transcript(
    tmp_path, wav, model_file
):
    # Arrange
    os.environ["SCITEX_AUDIO_WHISPER_CLI"] = _fake_cli(tmp_path, ["一つ目", "二つ目"])
    os.environ["SCITEX_AUDIO_WHISPER_MODEL"] = model_file
    # Act
    tr = transcribe_audio(wav, backend="whisper.cpp", model="tiny")
    # Assert
    assert [(s.start, s.text) for s in tr.segments] == [
        (0.0, "一つ目"),
        (1.0, "二つ目"),
    ]


def test_whisper_cli_failure_reports_diagnostics_with_invalid_utf8(
    tmp_path,
    wav,
    model_file,
):
    # Arrange
    cli = _fake_cli(tmp_path, [], stderr=b"model load failed: \xff", returncode=3)
    # Act
    result = transcribe(wav, whisper_cli=cli, model_path=model_file)
    # Assert
    expected = "whisper-cli failed (exit 3): model load failed:"
    assert (result["success"], result["error"].startswith(expected)) == (False, True)


def _cli_env(tmp_path, model_file, lines):
    os.environ["SCITEX_AUDIO_WHISPER_CLI"] = _fake_cli(tmp_path, lines)
    os.environ["SCITEX_AUDIO_WHISPER_MODEL"] = model_file


def _group():
    group = click.Group()
    register(group)
    return group


def test_cli_exits_3_on_loop(tmp_path, wav, model_file):
    # Arrange
    _cli_env(tmp_path, model_file, ["ご視聴ありがとうございました"] * 20)
    # Act
    result = CliRunner().invoke(_group(), ["transcribe-audio", wav])
    # Assert
    assert result.exit_code == EXIT_LOOP == 3


def test_cli_on_loop_warn_exits_0(tmp_path, wav, model_file):
    # Arrange
    _cli_env(tmp_path, model_file, ["ご視聴ありがとうございました"] * 20)
    # Act
    result = CliRunner().invoke(
        _group(), ["transcribe-audio", wav, "--on-loop", "warn"]
    )
    # Assert
    assert result.exit_code == 0


def test_cli_out_dir_writes_three_private_files(tmp_path, wav, model_file):
    # Arrange
    _cli_env(tmp_path, model_file, [f"発言{i}です" for i in range(3)])
    out = tmp_path / "out"
    # Act
    result = CliRunner().invoke(_group(), ["transcribe-audio", wav, "--out", str(out)])
    # Assert
    assert (result.exit_code, sorted(p.name for p in out.iterdir())) == (
        0, ["clip.json", "clip.srt", "clip.txt"],
    )  # fmt: skip


def test_cli_out_dir_keeps_loop_output_and_exits_3(tmp_path, wav, model_file):
    # Arrange
    _cli_env(tmp_path, model_file, ["ご視聴ありがとうございました"] * 20)
    out = tmp_path / "out"
    # Act
    result = CliRunner().invoke(_group(), ["transcribe-audio", wav, "-o", str(out)])
    # Assert
    assert (result.exit_code, (out / "clip.json").is_file()) == (3, True)
