#!/usr/bin/env python3
# Timestamp: "2026-03-26 (ywatanabe)"
# File: scitex-audio/src/scitex_audio/_stt.py

"""
Speech-to-Text transcription using whisper.cpp.

Pipeline: audio file -> ffmpeg convert to WAV -> whisper-cli transcribe

Binary discovery order:
    1. Custom file path via SCITEX_AUDIO_WHISPER_CLI
    2. whisper-cli in PATH
    3. ~/.emacs.d/.cache/whisper.cpp/build/bin/whisper-cli

Models (discovery order):
    1. SCITEX_AUDIO_WHISPER_MODEL env var
    2. ~/.emacs.d/.cache/whisper.cpp/models/ggml-{model}.bin
    3. ~/.local/share/whisper-cli/ggml-{model}.bin
"""

from __future__ import annotations

import locale
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

__all__ = [
    "transcribe",
    "find_whisper_cli",
    "find_whisper_model",
    "resolve_stt_timeout",
]

# Default model — tiny is fast enough for interactive use
DEFAULT_MODEL = "tiny"

# Default whisper-cli wall-clock limit (seconds). Long recordings need more:
# pass ``timeout=`` or set SCITEX_AUDIO_STT_TIMEOUT; 0 or less = no limit.
DEFAULT_TIMEOUT = 120.0

# Model search directories
_MODEL_DIRS = [
    Path.home() / ".emacs.d" / ".cache" / "whisper.cpp" / "models",
    Path.home() / ".local" / "share" / "whisper-cli",
    Path.home() / ".local" / "share" / "whisper.cpp" / "models",
    Path.home() / ".cache" / "whisper.cpp" / "models",
]

# Text context carried between 30 s windows (whisper-cli -mc). The CLI default
# (-1, all) lets one misheard sentence repeat for the rest of a long recording;
# 0 decodes each window independently. Override with SCITEX_AUDIO_STT_MAX_CONTEXT.
DEFAULT_MAX_CONTEXT = 0

# whisper-cli search paths
_CLI_PATHS = [
    Path.home()
    / ".emacs.d"
    / ".cache"
    / "whisper.cpp"
    / "build"
    / "bin"
    / "whisper-cli",
]


def find_whisper_cli() -> Optional[str]:
    """Find whisper-cli binary.

    Returns
    -------
        Executable path to whisper-cli, or None if not found. A configured
        override must be an executable file; it does not silently fall back.
    """
    # 1. Environment variable override
    env_path = os.environ.get("SCITEX_AUDIO_WHISPER_CLI")
    if env_path:
        return (
            env_path
            if Path(env_path).is_file() and os.access(env_path, os.X_OK)
            else None
        )

    # 2. PATH lookup
    which = shutil.which("whisper-cli")
    if which:
        return which

    # 3. Known locations
    for p in _CLI_PATHS:
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)

    return None


def find_whisper_model(model: str = DEFAULT_MODEL) -> Optional[str]:
    """Find a whisper model file.

    Args:
        model: Model name (tiny, base, small, medium, large-v3-turbo, etc.)

    Returns
    -------
        Path to model file, or None if not found. An explicit missing-file
        override does not silently select a different cached model.
    """
    # 1. Environment variable override
    env_path = os.environ.get("SCITEX_AUDIO_WHISPER_MODEL")
    if env_path:
        return env_path if Path(env_path).is_file() else None

    # 2. Search known directories
    filename = f"ggml-{model}.bin"
    for d in _MODEL_DIRS:
        candidate = d / filename
        if candidate.is_file():
            return str(candidate)

    return None


def available_models() -> list[str]:
    """List available whisper models.

    Returns
    -------
        List of model names (e.g., ["tiny", "base", "medium"]).
    """
    models = set()
    pattern = re.compile(r"^ggml-(.+)\.bin$")
    for d in _MODEL_DIRS:
        if d.is_dir():
            for f in d.iterdir():
                m = pattern.match(f.name)
                if m and not f.name.startswith("for-tests-"):
                    models.add(m.group(1))
    return sorted(models)


def resolve_stt_timeout(timeout: Optional[float] = None) -> Optional[float]:
    """Resolve the whisper-cli timeout in seconds.

    Precedence: explicit ``timeout`` -> ``SCITEX_AUDIO_STT_TIMEOUT`` ->
    :data:`DEFAULT_TIMEOUT` (120 s). A value <= 0 means no limit (None).

    Raises
    ------
        ValueError: If the environment variable is not a number.
    """
    if timeout is None:
        env = os.environ.get("SCITEX_AUDIO_STT_TIMEOUT")
        if env:
            try:
                timeout = float(env)
            except ValueError as e:
                raise ValueError(
                    f"SCITEX_AUDIO_STT_TIMEOUT must be a number of seconds, got {env!r}"
                ) from e
        else:
            timeout = DEFAULT_TIMEOUT
    return None if timeout <= 0 else float(timeout)


def _decode_diagnostics(data: bytes) -> str:
    """Prefer UTF-8, but preserve diagnostics from locale-encoded builds."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False), errors="replace")


def _convert_to_wav(
    input_path: str, output_path: str, timeout: Optional[float] = 30
) -> None:
    """Convert audio file to WAV format using ffmpeg.

    Args:
        input_path: Source audio file.
        output_path: Destination WAV file.

    Raises
    ------
        RuntimeError: If ffmpeg is not available or conversion fails.
    """
    from ._transcription._audio import FFMPEG_INPUT

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found. Install with: sudo apt install ffmpeg")

    result = subprocess.run(
        # whisper.cpp expects 16 kHz mono PCM
        [
            ffmpeg,
            "-nostdin",
            "-y",
            *FFMPEG_INPUT,
            "-i",
            input_path,
            "-ar",
            "16000",
            "-ac",
            "1",
            output_path,
        ],
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg conversion failed: {_decode_diagnostics(result.stderr)}"
        )


def _parse_whisper_output(stdout: str) -> list[dict]:
    """Parse whisper-cli output into segments.

    Args:
        stdout: Raw whisper-cli stdout.

    Returns
    -------
        List of dicts with keys: start, end, text.
    """
    segments = []
    pattern = re.compile(
        r"\[(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})\]\s*(.*)"
    )
    for line in stdout.strip().splitlines():
        m = pattern.match(line.strip())
        if m:
            segments.append(
                {
                    "start": m.group(1),
                    "end": m.group(2),
                    "text": m.group(3).strip(),
                }
            )
    return segments


def transcribe(
    audio_path: str,
    language: Optional[str] = "ja",
    model: str = DEFAULT_MODEL,
    whisper_cli: Optional[str] = None,
    model_path: Optional[str] = None,
    timeout: Optional[float] = None,
    max_context: Optional[int] = None,
) -> dict:
    """Transcribe audio file to text using whisper.cpp.

    Args:
        audio_path: Path to audio file (any format ffmpeg supports).
        language: Language code (e.g., "ja", "en"). None or "auto" for auto-detect.
        model: Whisper model name (tiny, base, small, medium, large-v3-turbo).
        whisper_cli: Override path to whisper-cli binary.
        model_path: Override path to model file.
        timeout: Seconds before whisper-cli (and the ffmpeg conversion) is
            killed. None -> SCITEX_AUDIO_STT_TIMEOUT -> 120; <= 0 disables
            the limit (needed for long meeting recordings).
        max_context: Prior-text tokens per window (whisper-cli ``-mc``). Default
            0 (or SCITEX_AUDIO_STT_MAX_CONTEXT) prevents repetition loops on
            long recordings; -1 restores the whisper-cli default.

    Returns
    -------
        Dict with keys: success, text, segments, language, model, audio_path,
        quality (hallucination-loop report, see ``assess_quality``).
    """
    audio_path = str(Path(audio_path).resolve())
    limit = resolve_stt_timeout(timeout)

    # Find whisper-cli
    cli = whisper_cli or find_whisper_cli()
    if not cli:
        return {
            "success": False,
            "error": (
                "whisper-cli not found. Install whisper.cpp separately and set "
                "SCITEX_AUDIO_WHISPER_CLI to its executable file path. "
                "Setup: scitex-audio dev skills get 01_installation"
            ),
        }

    # Find model
    mdl = model_path or find_whisper_model(model)
    if not mdl:
        return {
            "success": False,
            "error": (
                f"Whisper model '{model}' not found. Download a matching GGML "
                "model and set SCITEX_AUDIO_WHISPER_MODEL to its .bin file path. "
                "Setup: scitex-audio dev skills get 01_installation"
            ),
        }

    # Convert to WAV if needed
    wav_path = audio_path
    tmp_wav = None
    if not audio_path.lower().endswith(".wav"):
        fd, tmp_wav = tempfile.mkstemp(suffix=".wav", prefix="scitex_stt_")
        os.close(fd)
        wav_path = tmp_wav
        try:
            _convert_to_wav(
                audio_path, wav_path, None if limit is None else max(30.0, limit)
            )
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            if tmp_wav:
                _safe_unlink(tmp_wav)
            if isinstance(e, subprocess.TimeoutExpired):
                return {"success": False, "error": f"ffmpeg conversion timed out: {e}"}
            return {"success": False, "error": str(e)}

    try:
        # Build whisper-cli command
        cmd = [cli, "-m", mdl, "-f", wav_path]
        cmd.extend(["-mc", str(_resolve_max_context(max_context))])
        # Omitting -l selects native English, so None must request auto explicitly.
        if language or language is None:
            cmd.extend(["-l", language or "auto"])

        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=limit,
        )

        if result.returncode != 0:
            diagnostics = _decode_diagnostics(result.stderr)
            return {
                "success": False,
                "error": f"whisper-cli failed (exit {result.returncode}): {diagnostics}",
            }

        # Parse output
        segments = _parse_whisper_output(result.stdout.decode("utf-8"))
        full_text = " ".join(s["text"] for s in segments)
        from ._transcription._quality import assess_quality

        # Duration approximated by the last segment end (no second decode).
        quality = assess_quality(
            [s["text"] for s in segments],
            _hms_seconds(segments[-1]["end"]) if segments else 0.0,
        )

        return {
            "success": True,
            "text": full_text,
            "segments": segments,
            "language": language,
            "model": model,
            "audio_path": audio_path,
            "quality": quality,
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": (
                f"Transcription timed out ({limit:g}s limit); pass timeout= "
                "or set SCITEX_AUDIO_STT_TIMEOUT (0 = no limit)"
            ),
        }
    finally:
        if tmp_wav:
            _safe_unlink(tmp_wav)


def _hms_seconds(ts: str) -> float:
    h, m, sec = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def _resolve_max_context(max_context: Optional[int]) -> int:
    """Explicit argument, else SCITEX_AUDIO_STT_MAX_CONTEXT, else 0."""
    if max_context is not None:
        return int(max_context)
    env = os.environ.get("SCITEX_AUDIO_STT_MAX_CONTEXT")
    return int(env) if env not in (None, "") else DEFAULT_MAX_CONTEXT


def _safe_unlink(path: str) -> None:
    """Remove file, ignoring errors."""
    try:
        os.unlink(path)
    except Exception:
        pass


# EOF
