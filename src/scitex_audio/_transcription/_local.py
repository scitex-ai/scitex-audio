#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_local.py

"""The local user's job manager, shared by the CLI and the local MCP server.

Jobs are stored in ``$SCITEX_AUDIO_TRANSCRIPTION_DIR`` (default
``~/.scitex/audio/runtime/transcriptions``). The caller is the local user,
so any readable file may be transcribed and webhooks may target local
addresses. Web hosts use their own, project-scoped managers instead
(:func:`scitex_audio._rest.project_jobs`).
"""

from __future__ import annotations

from pathlib import Path

from ._jobs import TranscriptionJobs

__all__ = ["local_jobs"]

_JOBS: TranscriptionJobs | None = None


def local_jobs() -> TranscriptionJobs:
    """The process-wide job manager for the local user (created once)."""
    global _JOBS
    if _JOBS is None:
        _JOBS = TranscriptionJobs(input_roots=[Path("/")], allow_private_webhooks=True)
    return _JOBS
