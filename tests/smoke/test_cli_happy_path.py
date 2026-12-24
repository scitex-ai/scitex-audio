#!/usr/bin/env python3
"""Smoke layer (PS-211): the installed CLI's happy paths, in a subprocess.

Each case starts a fresh ``python -m scitex_audio`` so import-time wiring
(scitex-dev primitives, deprecated aliases, entry points) is exercised the
way a user's shell exercises it. Nothing here touches audio hardware, the
network or model weights; the whole module runs in well under 60 s.

State is isolated by handing the child an explicit environment whose
``SCITEX_DIR`` / ``XDG_RUNTIME_DIR`` point into ``tmp_path`` — the parent
process environment is never mutated.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.smoke


def _run_cli(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["SCITEX_DIR"] = str(tmp_path / "scitex_dir")
    env["XDG_RUNTIME_DIR"] = str(tmp_path)
    env["SCITEX_LOGGING_LEVEL"] = "INFO"
    env["SCITEX_AUDIO_TRANSCRIPTION_DIR"] = str(tmp_path / "transcriptions")
    return subprocess.run(
        [sys.executable, "-m", "scitex_audio", *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


def test_version_flag_exits_zero(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "--version")
    # Assert
    assert proc.returncode == 0


def test_version_flag_names_the_package(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "--version")
    # Assert
    assert proc.stdout.startswith("scitex-audio ")


def test_root_help_lists_validate_backends(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "--help")
    # Assert
    assert "validate-backends" in proc.stdout


def test_list_backends_json_reports_success(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "list-backends", "--json")
    # Assert
    assert json.loads(proc.stdout)["success"] is True


def test_validate_backends_json_reports_wsl_probe(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "validate-backends", "--json")
    # Assert
    assert "is_wsl" in json.loads(proc.stdout)["data"]


def test_dev_skills_get_prints_installation_page(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "dev", "skills", "get", "01_installation")
    # Assert
    assert "Installation" in proc.stdout


def test_deprecated_skills_alias_warns_on_stderr(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "skills", "list", "--json")
    # Assert
    assert "use 'dev skills'" in proc.stderr


def test_mcp_list_tools_names_transcription_submit(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "mcp", "list-tools")
    # Assert
    assert "audio_submit_transcription" in proc.stdout


def test_mcp_start_dry_run_exits_zero(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "mcp", "start", "--dry-run")
    # Assert
    assert proc.returncode == 0


def test_transcription_list_json_exits_zero(tmp_path):
    # Arrange
    # Act
    proc = _run_cli(tmp_path, "transcription", "list", "--json")
    # Assert
    assert proc.returncode == 0


# EOF
