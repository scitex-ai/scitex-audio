#!/usr/bin/env python3
# Timestamp: "2025-12-11 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-code/src/scitex/audio/engines/base.py
# ----------------------------------------

"""
Base TTS class defining the common interface for all TTS backends.
"""

from __future__ import annotations

import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional

import scitex_logging as slogging

__all__ = ["BaseTTS", "TTSBackend"]

log = slogging.getLogger(__name__)


class TTSBackend:
    """Enum-like class for TTS backend types."""

    ELEVENLABS = "elevenlabs"
    GTTS = "gtts"
    PYTTSX3 = "pyttsx3"
    LUXTTS = "luxtts"
    EDGE = "edge"  # Future: edge-tts

    @classmethod
    def available(cls) -> List[str]:
        """Return list of available backends."""
        backends = []

        # Check gTTS (always available if installed, needs internet)
        try:
            import gtts

            backends.append(cls.GTTS)
        except ImportError:
            pass

        # Check pyttsx3
        try:
            import pyttsx3

            backends.append(cls.PYTTSX3)
        except ImportError:
            pass

        # Check ElevenLabs
        try:
            import os

            import elevenlabs

            if os.environ.get("SCITEX_AUDIO_ELEVENLABS_API_KEY") or os.environ.get(
                "ELEVENLABS_API_KEY"
            ):
                backends.append(cls.ELEVENLABS)
        except ImportError:
            pass

        return backends


class BaseTTS(ABC):
    """Abstract base class for TTS implementations."""

    def __init__(self, **kwargs):
        self.config = kwargs

    @abstractmethod
    def synthesize(self, text: str, output_path: str) -> Path:
        """Synthesize text to audio file.

        Args:
            text: Text to convert to speech.
            output_path: Path to save the audio file.

        Returns
        -------
            Path to the generated audio file.
        """
        pass

    @abstractmethod
    def get_voices(self) -> List[dict]:
        """Get available voices for this backend.

        Returns
        -------
            List of voice dictionaries with 'name' and 'id' keys.
        """
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the backend name."""
        pass

    @property
    def requires_api_key(self) -> bool:
        """Whether this backend requires an API key."""
        return False

    @property
    def requires_internet(self) -> bool:
        """Whether this backend requires internet connection."""
        return False

    # ------------------------------------------------------------------ #
    # Deterministic / key-safe / artifact-verifiable contract              #
    # ------------------------------------------------------------------ #
    def _safe_config(self) -> dict:
        """Config minus any secret-bearing keys (never persisted)."""
        from .._tts_artifacts import SECRET_KEY_SUBSTRINGS

        return {
            key: value
            for key, value in getattr(self, "config", {}).items()
            if not any(sub in str(key).lower() for sub in SECRET_KEY_SUBSTRINGS)
        }

    def __repr__(self) -> str:
        """Key-safe repr: presence flag only, never the credential value."""
        from .._tts_artifacts import redacted_presence

        parts = [f"backend={self.name!r}"]
        safe = self._safe_config()
        if "voice" in safe:
            parts.append(f"voice={safe['voice']!r}")
        if hasattr(self, "api_key"):
            presence = redacted_presence(getattr(self, "api_key"))
            parts.append(f"api_key={presence!r}" if presence else "api_key=None")
        return f"{type(self).__name__}({', '.join(parts)})"

    def describe_request(self, text: str) -> dict:
        """Canonical request description (pure, offline, no secrets).

        Engines override to report their resolved voice + parameters.
        The default reports the key-stripped config so every backend —
        including future ones — is deterministic and key-safe.
        """
        from .._tts_artifacts import describe_request as _describe

        return _describe(
            backend=self.name,
            text=text,
            voice_id=None,
            params=self._safe_config(),
        )

    def fingerprint(self, text: str) -> str:
        """Stable request fingerprint for ``text`` under current settings."""
        from .._tts_artifacts import request_fingerprint

        return request_fingerprint(self.describe_request(text))

    def synthesize_with_manifest(
        self,
        text: str,
        output_path: str,
        manifest_path: Optional[str] = None,
    ) -> dict:
        """Synthesize audio plus a verifiable ``.json`` sidecar manifest.

        Returns ``{"audio_path", "manifest_path", "sha256", "fingerprint"}``.
        The manifest never contains credentials.
        """
        from .._tts_artifacts import (
            build_manifest,
            contains_secret,
            request_fingerprint,
            sha256_file,
            write_manifest,
        )

        out_path = Path(self.synthesize(text, str(output_path)))
        description = self.describe_request(text)
        if contains_secret(description):
            raise ValueError("refusing to write a manifest containing credentials")
        try:
            from importlib.metadata import version as _pkg_version

            engine_version = _pkg_version("scitex-audio")
        except Exception:
            engine_version = None
        manifest = build_manifest(
            backend=self.name,
            text=text,
            voice_id=description.get("voice_id"),
            params=description.get("params", {}),
            audio_path=out_path,
            engine_version=engine_version,
        )
        # Self-consistency: fingerprint of the description == manifest's.
        assert manifest["fingerprint"] == request_fingerprint(description)
        manifest_out = (
            Path(manifest_path) if manifest_path else out_path.with_suffix(".json")
        )
        write_manifest(manifest, manifest_out)
        return {
            "audio_path": out_path,
            "manifest_path": manifest_out,
            "sha256": sha256_file(out_path),
            "fingerprint": manifest["fingerprint"],
        }

    def speak(
        self,
        text: str,
        output_path: Optional[str] = None,
        play: bool = True,
        voice: Optional[str] = None,
    ) -> dict:
        """Synthesize and optionally play text.

        Args:
            text: Text to speak.
            output_path: Optional path to save audio.
            play: Whether to play the audio.
            voice: Optional voice name/id.

        Returns
        -------
            Dict with keys: path (if output_path), played (bool), success (bool).
        """
        import tempfile

        # Determine output path
        if output_path:
            out_path = Path(output_path)
        else:
            suffix = ".mp3"
            fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix="scitex_tts_")
            import os

            os.close(fd)
            out_path = Path(tmp_path)

        # Set voice if provided
        if voice:
            self.config["voice"] = voice

        # Synthesize
        result_path = self.synthesize(text, str(out_path))

        # Play if requested
        played = False
        if play:
            played = self._play_audio(result_path)

        result = {"success": True, "played": played, "play_requested": play}
        if output_path:
            result["path"] = result_path
        return result

    def to_bytes(
        self,
        text: str,
        voice: Optional[str] = None,
    ) -> bytes:
        """Synthesize text and return raw audio bytes (MP3).

        Does not play audio — caller is responsible for playback.
        Useful for streaming audio to a browser or returning via HTTP.

        Args:
            text: Text to convert to speech.
            voice: Optional voice name/id.

        Returns
        -------
            MP3 audio bytes.
        """
        import os
        import tempfile

        if voice:
            self.config["voice"] = voice

        fd, tmp_path = tempfile.mkstemp(suffix=".mp3", prefix="scitex_tts_")
        os.close(fd)
        try:
            self.synthesize(text, tmp_path)
            with open(tmp_path, "rb") as f:
                return f.read()
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    def _play_audio(self, path: Path, runner=None) -> bool:
        """Play audio file using available system player.

        Includes Windows fallback for WSL environments where PulseAudio
        may be unstable.

        Args:
            path: Audio file to play.
            runner: Injectable subprocess runner (testing). A callable with
                the ``subprocess.run`` signature; defaults to the real
                ``subprocess.run`` when ``None``.

        Returns
        -------
            True if playback succeeded, False otherwise.
        """
        import os

        run = runner if runner is not None else subprocess.run

        # Check if we're in WSL - if so, prefer Windows playback directly
        # to avoid double playback issues with Linux audio hanging
        if os.path.exists("/mnt/c/Windows"):
            if self._play_audio_windows(path):
                return True
            # Fall through to Linux players if Windows playback fails

        players = [
            ["ffplay", "-nodisp", "-autoexit", str(path)],
            ["mpv", "--no-video", str(path)],
            ["aplay", str(path)],
            ["afplay", str(path)],  # macOS
        ]

        for player_cmd in players:
            try:
                run(
                    player_cmd,
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                )
                return True
            except subprocess.TimeoutExpired:
                # Audio playback hung - might have played but can't confirm
                return False
            except (subprocess.CalledProcessError, FileNotFoundError):
                continue

        log.warning(f"No audio player found. Audio saved to: {path}")
        return False

    def _play_audio_windows(self, path: Path) -> bool:
        """Play audio via Windows PowerShell SoundPlayer (WSL fallback).

        This is useful when WSLg PulseAudio connection is unstable.
        Uses System.Media.SoundPlayer which is headless (no GUI).

        Args:
            path: Path to audio file (in WSL filesystem)

        Returns
        -------
            True if playback succeeded, False otherwise
        """
        import os
        import shutil
        import tempfile

        # Check if we're in WSL
        if not os.path.exists("/mnt/c/Windows"):
            return False

        # Check if powershell.exe is available
        powershell = shutil.which("powershell.exe")
        if not powershell:
            return False

        try:
            # SoundPlayer only supports WAV, so convert if needed
            wav_path = path
            if path.suffix.lower() in (".mp3", ".ogg", ".m4a"):
                try:
                    from pydub import AudioSegment

                    # Create temp WAV file
                    fd, tmp_wav = tempfile.mkstemp(suffix=".wav", prefix="scitex_")
                    os.close(fd)
                    wav_path = Path(tmp_wav)

                    audio = AudioSegment.from_file(str(path))
                    audio.export(str(wav_path), format="wav")
                except ImportError:
                    # pydub not available, try direct playback anyway
                    pass

            # Convert WSL path to Windows path
            result = subprocess.run(
                ["wslpath", "-w", str(wav_path)],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode != 0:
                return False

            windows_path = result.stdout.strip()

            # Play using PowerShell's SoundPlayer (headless, no GUI)
            ps_command = f"""
$player = New-Object System.Media.SoundPlayer
$player.SoundLocation = "{windows_path}"
$player.PlaySync()
"""
            subprocess.run(
                [powershell, "-NoProfile", "-Command", ps_command],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
            )

            # Clean up temp WAV if created
            if wav_path != path and wav_path.exists():
                try:
                    wav_path.unlink()
                except Exception:
                    pass

            return True

        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, Exception):
            return False


# EOF
