#!/usr/bin/env python3
"""E2E layer (PS-212): a real faster-whisper ``tiny`` transcription.

Skipped by default. Runs only when ``RUN_E2E=1`` AND the ``[stt]`` extra
(faster-whisper) plus ``ffmpeg`` are installed; the first run downloads the
``tiny`` weights (~75 MB) from Hugging Face.

The workflow is the README quick start, end to end, through the installed
CLI in a subprocess: generate a short clip, run ``transcribe-audio`` with
``-b faster-whisper -m tiny --out``, and check the files a user receives.
The clip is a generated tone (no speech), so the transcript text itself is
not asserted — the contract under test is the pipeline (decode, model load,
quality report, txt/srt/json writers) and its exit code.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.environ.get("RUN_E2E") != "1", reason="e2e: set RUN_E2E=1 to run"
    ),
    pytest.mark.skipif(
        importlib.util.find_spec("faster_whisper") is None,
        reason="e2e: needs the [stt] extra (faster-whisper)",
    ),
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="e2e: needs ffmpeg"),
]


def _write_clip(path: Path, seconds: float = 3.0, sr: int = 16000) -> Path:
    t = np.arange(int(seconds * sr)) / sr
    tone = 0.2 * np.sin(2 * np.pi * 220.0 * t) * (np.sin(2 * np.pi * 2.0 * t) > 0)
    sf.write(path, tone.astype(np.float32), sr)
    return path


@pytest.fixture(scope="module")
def transcribed(tmp_path_factory):
    """Run the quick-start command once; every test reads its outputs."""
    work = tmp_path_factory.mktemp("e2e_transcribe")
    clip = _write_clip(work / "clip.wav")
    out = work / "out"
    env = dict(os.environ)
    env["SCITEX_DIR"] = str(work / "scitex_dir")
    proc = subprocess.run(
        [
            sys.executable, "-m", "scitex_audio", "transcribe-audio", str(clip),
            "-b", "faster-whisper", "-m", "tiny", "-l", "en", "--device", "cpu",
            "--on-loop", "ignore", "--out", str(out), "--json",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=900,
        check=False,
    )  # fmt: skip
    return proc, out


def test_quick_start_command_exits_zero(transcribed):
    # Arrange
    proc, _ = transcribed
    # Act
    rc = proc.returncode
    # Assert
    assert rc == 0, proc.stderr[-2000:]


def test_quick_start_writes_txt_srt_json(transcribed):
    # Arrange
    _, out = transcribed
    # Act
    written = sorted(p.name for p in out.iterdir())
    # Assert
    assert {"clip.txt", "clip.srt", "clip.json"} <= set(written)


def test_transcript_json_carries_quality_report(transcribed):
    # Arrange
    _, out = transcribed
    # Act
    data = json.loads((out / "clip.json").read_text(encoding="utf-8"))
    # Assert
    assert "status" in data["quality"]


# EOF
