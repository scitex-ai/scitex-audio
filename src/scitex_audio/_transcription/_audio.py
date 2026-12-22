#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_audio.py

"""Decode any audio file to 16 kHz mono float32 with the system ffmpeg.

ffmpeg is used instead of PyAV on purpose: a PyAV build that does not
match the faster-whisper venv fails with an unexpected ``metadata_errors``
keyword (seen on scitex-compute-04, 2026-12-16). Piping raw f32le from the
ffmpeg binary has no such coupling and never writes a temp file, so the
decoded audio stays in memory only.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Union

import numpy as np

__all__ = ["SAMPLE_RATE", "load_audio", "AudioInput", "FFMPEG_INPUT"]

#: Before every ``-i``: containers that hold their own sound. Playlists (HLS,
#: concat) are left out, because they make ffmpeg open other files.
FFMPEG_INPUT = [
    "-protocol_whitelist", "file",
    "-format_whitelist", "wav,w64,aiff,mp3,aac,flac,ogg,matroska,webm,mov,mp4,m4a,asf,caf,amr",
]  # fmt: skip

SAMPLE_RATE = 16000

AudioInput = Union[str, Path, np.ndarray]


def load_audio(
    audio: AudioInput,
    sample_rate: int = SAMPLE_RATE,
    timeout: float | None = None,
) -> np.ndarray:
    """Return ``audio`` as a 1-D float32 array at ``sample_rate`` Hz, mono.

    Parameters
    ----------
    audio : str, Path or numpy.ndarray
        File path (any format ffmpeg reads) or an already-decoded mono
        array, which is assumed to be at ``sample_rate`` and returned as
        float32.
    sample_rate : int
        Target sample rate (default 16000, what Whisper and the diarization
        models expect).
    timeout : float, optional
        Seconds before ffmpeg is killed. None waits indefinitely.

    Raises
    ------
    FileNotFoundError
        The file does not exist.
    RuntimeError
        ffmpeg is missing, fails, or decodes zero samples.
    """
    if isinstance(audio, np.ndarray):
        arr = np.asarray(audio, dtype=np.float32)
        if arr.ndim != 1:
            raise ValueError(f"expected a 1-D mono array, got shape {arr.shape}")
        return arr

    path = Path(audio)
    if not path.is_file():
        raise FileNotFoundError(f"audio file not found: {path}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install with: sudo apt install ffmpeg")

    cmd = [
        ffmpeg, "-nostdin", "-loglevel", "error", *FFMPEG_INPUT, "-i", str(path),
        "-f", "f32le", "-ac", "1", "-ar", str(sample_rate), "-",
    ]  # fmt: skip
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"ffmpeg failed to decode {path}: {err}")
    arr = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if arr.size == 0:
        raise RuntimeError(f"ffmpeg decoded no audio samples from {path}")
    return arr


# EOF
