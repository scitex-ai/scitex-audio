#!/usr/bin/env python3
# Timestamp: "2026-03-14 (ywatanabe)"
# File: scitex-audio/src/scitex_audio/__init__.py
"""
SciTeX Audio - Text-to-Speech with Multiple Backends

Backends (fallback order):
    - elevenlabs: ElevenLabs (paid, high quality, speed=1.2)
    - luxtts: LuxTTS (open-source, offline, voice-cloning, speed=2.0)
    - gtts: Google TTS (free, requires internet, speed=1.5)
    - pyttsx3: System TTS (offline, free, uses espeak/SAPI5)

Only when asked for by name:
    - kokoro: Kokoro (Japanese, offline, refuses to speak a doubtful reading)

Speech-to-text + speaker identification (local only):
    from scitex_audio import transcribe_and_diarize, save_transcript
    tr = transcribe_and_diarize("meeting.mp3", num_speakers=4, language="ja")
    save_transcript(tr, "out/")          # txt / srt / json

Usage:
    from scitex_audio import speak
    speak("Hello, world!")

    from scitex_audio import get_tts, LuxTTS
    tts = get_tts("luxtts")
    tts.speak("Hello!")
"""

from __future__ import annotations as _annotations

import subprocess as _subprocess

try:
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as _v

    try:
        __version__ = _v("scitex-audio")
    except PackageNotFoundError:
        __version__ = "0.0.0+local"
    del _v, PackageNotFoundError
except ImportError:  # pragma: no cover — only on ancient Pythons
    __version__ = "0.0.0+local"
# Import from engines subpackage (hide module from dir())
from ._engines import ElevenLabsTTS, GoogleTTS, KokoroTTS, LuxTTS, SystemTTS
from ._engines._base import BaseTTS as _BaseTTS
from ._engines._base import TTSBackend as _TTSBackend
from ._waveform import waveform_peaks


def stop_speech() -> None:
    """Stop any currently playing speech by killing espeak processes."""
    try:
        _subprocess.run(["pkill", "-9", "espeak"], capture_output=True)
    except Exception:
        pass


def check_wsl_audio() -> dict:
    """Check WSL audio status and connectivity."""
    import os
    import shutil

    result = {
        "is_wsl": False,
        "wslg_available": False,
        "pulse_server_exists": False,
        "pulse_connected": False,
        "windows_fallback_available": False,
        "recommended": "linux",
    }

    if os.path.exists("/mnt/c/Windows"):
        result["is_wsl"] = True
        if os.path.exists("/mnt/wslg"):
            result["wslg_available"] = True
        if os.path.exists("/mnt/wslg/PulseServer"):
            result["pulse_server_exists"] = True
            try:
                env = os.environ.copy()
                env["PULSE_SERVER"] = "unix:/mnt/wslg/PulseServer"
                proc = _subprocess.run(
                    ["pactl", "info"],
                    capture_output=True,
                    timeout=5,
                    env=env,
                )
                if proc.returncode == 0:
                    result["pulse_connected"] = True
            except Exception:
                pass
        if shutil.which("powershell.exe"):
            result["windows_fallback_available"] = True
        if result["pulse_connected"]:
            result["recommended"] = "linux"
        elif result["windows_fallback_available"]:
            result["recommended"] = "windows"
        else:
            result["recommended"] = "none"
    else:
        result["recommended"] = "linux"

    return result


from typing import TYPE_CHECKING as _TYPE_CHECKING

from ._audio_check import check_local_audio_available
from ._env_registry import generate_template as generate_env_template
from ._japanese import (
    ReadingInDoubtError,
    check_japanese_readings,
    kokoro_phonemes,
    normalize_japanese,
)
from ._stt import available_models, find_whisper_cli, find_whisper_model, transcribe

if _TYPE_CHECKING:
    from ._transcription import (
        Diarization,
        Segment,
        SpeakerTurn,
        Transcript,
        TranscriptionJobs,
        TranscriptQualityError,
        apply_speaker_names,
        check_speech,
        compare_speech,
        cut_recording,
        delete_transcription,
        diarize,
        ensure_diarization_models,
        export_transcription,
        format_minutes,
        format_transcript,
        get_transcription,
        list_transcriptions,
        merge_diarization,
        rename_speakers,
        resume_transcription,
        save_minutes,
        save_transcript,
        submit_transcription,
        transcribe_and_diarize,
        transcribe_audio,
        transcribe_folder,
    )

#: Loaded when first asked for: they need numpy, which speaking does not, and it took most of the import's time.
_FROM_TRANSCRIPTION = frozenset(
    {
        "Diarization",
        "Segment",
        "SpeakerTurn",
        "Transcript",
        "TranscriptQualityError",
        "TranscriptionJobs",
        "apply_speaker_names",
        "check_speech",
        "compare_speech",
        "cut_recording",
        "delete_transcription",
        "diarize",
        "ensure_diarization_models",
        "export_transcription",
        "format_minutes",
        "format_transcript",
        "get_transcription",
        "list_transcriptions",
        "merge_diarization",
        "rename_speakers",
        "resume_transcription",
        "save_minutes",
        "save_transcript",
        "submit_transcription",
        "transcribe_and_diarize",
        "transcribe_audio",
        "transcribe_folder",
    }
)

_CORRECTIONS = frozenset(
    {"CorrectionConflict", "latest_corrections", "save_correction", "sentence_key"}
)


def __getattr__(name: str):
    if name in _FROM_TRANSCRIPTION:
        from . import _transcription

        value = getattr(_transcription, name)
        globals()[name] = value
        return value
    if name in _CORRECTIONS:
        from ._transcription import _corrections

        value = getattr(_corrections, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list:
    return sorted({*globals(), *_FROM_TRANSCRIPTION, *_CORRECTIONS})


from ._tts import TTS

__all__ = [
    "__version__",
    # Core
    "speak",
    "generate_bytes",
    "stop_speech",
    "get_tts",
    "available_backends",
    "announce_context",
    # Round trip: speech checked against its text
    "check_speech",
    "compare_speech",
    # Japanese: readings settled before anything is spoken
    "check_japanese_readings",
    "kokoro_phonemes",
    "normalize_japanese",
    "ReadingInDoubtError",
    # Engine classes
    "TTS",
    "GoogleTTS",
    "ElevenLabsTTS",
    "SystemTTS",
    "LuxTTS",
    "KokoroTTS",
    # Diagnostics
    "check_wsl_audio",
    "check_local_audio_available",
    # Configuration
    "generate_env_template",
    # STT (Speech-to-Text)
    "transcribe",
    "find_whisper_cli",
    "find_whisper_model",
    "available_models",
    # Removing passages from a recording
    "cut_recording",
    "waveform_peaks",
    "CorrectionConflict",
    "latest_corrections",
    "save_correction",
    "sentence_key",
    # Transcription + speaker identification (faster-whisper / sherpa-onnx)
    "transcribe_audio",
    "diarize",
    "merge_diarization",
    "transcribe_and_diarize",
    "format_transcript",
    "save_transcript",
    "ensure_diarization_models",
    "Transcript",
    "Segment",
    "SpeakerTurn",
    "Diarization",
    "TranscriptQualityError",
    "TranscriptionJobs",
    "transcribe_folder",
    "apply_speaker_names",
    "format_minutes",
    "save_minutes",
    # Managed jobs (same operations as REST / CLI `transcription` / MCP)
    "submit_transcription",
    "get_transcription",
    "list_transcriptions",
    "rename_speakers",
    "export_transcription",
    "resume_transcription",
    "delete_transcription",
]

FALLBACK_ORDER = ["elevenlabs", "luxtts", "gtts", "pyttsx3"]


def available_backends() -> list[str]:
    """Return list of available TTS backends."""
    backends = []

    if SystemTTS:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.stop()
            backends.append("pyttsx3")
        except Exception:
            pass

    if GoogleTTS:
        backends.append("gtts")

    if LuxTTS:
        try:
            import zipvoice  # noqa: F401

            backends.append("luxtts")
        except ImportError:
            pass

    if ElevenLabsTTS:
        import os

        api_key = os.environ.get("SCITEX_AUDIO_ELEVENLABS_API_KEY") or os.environ.get(
            "ELEVENLABS_API_KEY"
        )
        if api_key:
            backends.append("elevenlabs")

    if KokoroTTS and KokoroTTS.is_ready():
        backends.append("kokoro")

    return backends


def get_tts(backend: str | None = None, **kwargs) -> _BaseTTS:
    """Get a TTS instance for the specified backend."""
    if backend == "kokoro" and KokoroTTS:
        return KokoroTTS(**kwargs)  # says itself what is missing

    backends = available_backends()

    if not backends:
        raise ValueError(
            "No TTS backends available. Install one of:\n"
            "  pip install pyttsx3       # System TTS (offline, free)\n"
            "  pip install gTTS          # Google TTS (free, needs internet)\n"
            "  pip install scitex-audio[luxtts]  # LuxTTS (open-source, offline)\n"
            "  pip install elevenlabs    # ElevenLabs (paid, best quality)"
        )

    if backend is None:
        for b in FALLBACK_ORDER:
            if b in backends:
                backend = b
                break

    if backend == "pyttsx3" and SystemTTS and "pyttsx3" in backends:
        return SystemTTS(**kwargs)
    elif backend == "gtts" and GoogleTTS:
        return GoogleTTS(**kwargs)
    elif backend == "elevenlabs" and ElevenLabsTTS:
        return ElevenLabsTTS(**kwargs)
    elif backend == "luxtts" and LuxTTS:
        return LuxTTS(**kwargs)
    else:
        raise ValueError(f"Backend '{backend}' not available. Available: {backends}")


from ._speak import speak


def generate_bytes(
    text: str,
    backend: str | None = None,
    voice: str | None = None,
    **kwargs,
) -> bytes:
    """Generate TTS audio as raw bytes without playing."""
    tts = get_tts(backend, **kwargs)
    return tts.to_bytes(text, voice=voice)


def announce_context(
    include_full_path: bool = False,
    speak_aloud: bool = True,
    branch_resolver=None,
    speak_fn=None,
) -> dict:
    """Announce the current working directory and git branch.

    Builds an orientation sentence (e.g. ``"Working in scitex-audio, on
    branch develop"``) and, by default, speaks it aloud. Useful when
    starting work in a new session.

    Parameters
    ----------
    include_full_path : bool
        Include the absolute path instead of just the directory name.
    speak_aloud : bool
        Speak the announcement (default True). When False, only the
        context dict is returned.
    branch_resolver : callable, optional
        Injectable callable ``(cwd: str) -> str | None`` returning the
        git branch name (testing seam). Defaults to a real
        ``git rev-parse`` subprocess.
    speak_fn : callable, optional
        Injectable speak function (testing seam). Defaults to
        :func:`speak`.

    Returns
    -------
    dict
        ``{"directory": str, "directory_name": str, "git_branch": str | None,
        "announced_text": str, "spoke": bool}``.
    """
    import os
    import subprocess

    cwd = os.getcwd()
    dir_name = cwd if include_full_path else os.path.basename(cwd)

    if branch_resolver is not None:
        git_branch = branch_resolver(cwd)
    else:
        git_branch = None
        try:
            result = _subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                cwd=cwd,
                timeout=5,
            )
            if result.returncode == 0:
                git_branch = result.stdout.strip()
        except Exception:
            pass

    if git_branch:
        text = f"Working in {dir_name}, on branch {git_branch}"
    else:
        text = f"Working in {dir_name}"

    spoke = False
    if speak_aloud:
        _speak = speak_fn if speak_fn is not None else speak
        _speak(text)
        spoke = True

    return {
        "directory": cwd,
        "directory_name": os.path.basename(cwd),
        "git_branch": git_branch,
        "announced_text": text,
        "spoke": spoke,
    }


# EOF
