#!/usr/bin/env python3
"""Subcommand modules for the ``scitex-audio`` CLI.

Each module exposes ``register(group)`` that attaches its commands to the
passed Click group. ``_cli/_main.py`` defines the ``audio`` group and calls
every ``register`` in turn, keeping the orchestrator thin.
"""

from ._backends import register as register_backends
from ._cut import register as register_cut
from ._diarize import register as register_diarize
from ._env import register as register_env
from ._gui import register as register_gui
from ._playback import register as register_playback
from ._speak import register as register_speak
from ._stt import register as register_stt
from ._system_deps import register as register_system_deps
from ._transcription import register as register_transcription

__all__ = [
    "register_backends",
    "register_cut",
    "register_diarize",
    "register_env",
    "register_gui",
    "register_playback",
    "register_speak",
    "register_stt",
    "register_system_deps",
    "register_transcription",
]

# EOF
