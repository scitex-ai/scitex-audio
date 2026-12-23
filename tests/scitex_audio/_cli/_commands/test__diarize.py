"""Tests for scitex_audio._cli._commands._diarize (no model download)."""

import json

import click
from click.testing import CliRunner

from scitex_audio._cli._commands._diarize import register


def _group():
    group = click.Group()
    register(group)
    return group


def test_register_attaches_diarize_audio():
    # Arrange
    group = _group()
    # Act
    names = set(group.commands)
    # Assert
    assert "diarize-audio" in names


def test_undecodable_audio_exits_1(tmp_path):
    # Arrange: fails in ffmpeg decoding, before any model is needed
    path = tmp_path / "broken.mp3"
    path.write_bytes(b"not audio")
    # Act
    result = CliRunner().invoke(_group(), ["diarize-audio", str(path)])
    # Assert
    assert result.exit_code == 1


def test_json_failure_payload_is_machine_readable(tmp_path):
    # Arrange
    path = tmp_path / "broken.mp3"
    path.write_bytes(b"not audio")
    # Act
    result = CliRunner().invoke(_group(), ["diarize-audio", str(path), "--json"])
    # Assert
    assert json.loads(result.stdout)["success"] is False


def test_help_names_the_extra_and_model_dir():
    # Arrange
    group = _group()
    # Act
    result = CliRunner().invoke(group, ["diarize-audio", "--help"])
    # Assert
    assert "scitex-audio[diarize]" in "".join(result.stdout.split()).replace("'", "")
