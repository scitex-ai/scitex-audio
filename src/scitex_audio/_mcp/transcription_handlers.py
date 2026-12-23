#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_mcp/transcription_handlers.py

"""MCP tools for background transcription jobs (local MCP server).

Each tool delegates to the function of the same name in
:mod:`scitex_audio._transcription._api`, which is also what the REST
operations and the ``scitex-audio transcription`` CLI group call. Jobs run
in the MCP server process. The server runs as the local user, so any file
that user can read may be transcribed.
"""

from __future__ import annotations

import base64
import json
from typing import Optional

__all__ = ["register_transcription_tools"]


def _ok(payload) -> str:
    return json.dumps({"success": True, **payload}, ensure_ascii=False, indent=2)


def _err(e: Exception) -> str:
    return json.dumps({"success": False, "error": f"{type(e).__name__}: {e}"}, indent=2)


def register_transcription_tools(mcp) -> None:
    """Register the transcription-job tools on a FastMCP server."""
    from .._transcription import _api

    @mcp.tool()
    def audio_submit_transcription(
        path: str,
        num_speakers: Optional[int] = None,
        language: Optional[str] = None,
        backend: Optional[str] = None,
        model: Optional[str] = None,
        diarize: bool = True,
        labels: Optional[str] = None,
        title: Optional[str] = None,
        webhook: Optional[str] = None,
    ) -> str:
        """Start transcribing a recording (or every recording in a folder) in the background, locally, with speaker labels. Returns job ids immediately; poll `audio_get_transcription` until state is `done`. Language is auto-detected when omitted. Use for meetings, interviews and batches: "transcribe these recordings", "who said what in this meeting".

        Args:
            path: Audio file or folder of audio files.
            num_speakers: Known number of speakers (improves accuracy).
            language: e.g. "ja"; omit to detect automatically.
            backend: "faster-whisper" (default) or "whisper.cpp".
            model: Model name (default large-v3-turbo).
            diarize: Label speakers (人A/人B ...).
            labels: "ja" (人A), "en" (Speaker A) or a "{letter}" format.
            title: Title for the minutes.
            webhook: URL that receives the final status as JSON (POST).
        """
        try:
            opts = {k: v for k, v in dict(num_speakers=num_speakers, language=language,
                                          backend=backend, model=model, labels=labels,
                                          title=title, webhook=webhook).items() if v}  # fmt: skip
            opts["speakers"] = bool(diarize or num_speakers)
            return _ok({"jobs": _api.submit_transcription(path, **opts)})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_get_transcription(job_id: str, format: Optional[str] = None) -> str:
        """Status of a transcription job (state, stage, progress 0..1, quality, speakers). With format = txt | srt | json | md, also the transcript or Markdown minutes (speaker names applied).

        Args:
            job_id: Job id from audio_submit_transcription.
            format: Optional output to include: txt, srt, json or md.
        """
        try:
            return _ok({"job": _api.get_transcription(job_id, format)})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_list_transcriptions(limit: int = 20) -> str:
        """List recent transcription jobs, newest first (id, state, progress, source file)."""
        try:
            keep = ("id", "state", "stage", "progress", "source", "created", "speakers", "error")
            rows = _api.list_transcriptions()[: max(1, limit)]
            return _ok({"jobs": [{k: r.get(k) for k in keep} for r in rows]})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_rename_speakers(job_id: str, names: dict) -> str:
        """Give speakers real names after listening, e.g. {"人A": "渡辺", "人B": "新井"}. Saved with the job; transcripts and minutes use the names from then on. An empty name removes a mapping.

        Args:
            job_id: A finished job.
            names: Mapping from speaker label to name.
        """
        try:
            return _ok({"speaker_names": _api.rename_speakers(job_id, names)})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_save_minutes(job_id: str, path: str, title: Optional[str] = None) -> str:
        """Write meeting minutes of a finished job to a .md or .docx file (header with duration and per-speaker minutes, then one timestamped paragraph per speaker turn).

        Args:
            job_id: A finished job.
            path: Output file; the suffix (.md / .docx) picks the format.
            title: Optional title (default: the recording's name).
        """
        try:
            fmt = path.rsplit(".", 1)[-1].lower()
            out = _api.export_transcription(job_id, fmt, path=path, title=title)
            return _ok({"path": str(out)})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_export_transcription(job_id: str, format: str = "md") -> str:
        """Export a finished job as txt, srt, json, md or docx and return the content (docx as base64)."""
        try:
            data = _api.export_transcription(job_id, format)
            if format == "docx":
                return _ok({"format": format, "content_base64": base64.b64encode(data).decode()})
            return _ok({"format": format, "content": data.decode("utf-8")})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_resume_transcription(job_id: str) -> str:
        """Resume an interrupted or failed job. Decoding continues after the last saved segment."""
        try:
            return _ok({"job": _api.resume_transcription(job_id)})
        except Exception as e:
            return _err(e)

    @mcp.tool()
    def audio_delete_transcription(job_id: str) -> str:
        """Delete a finished transcription job and its files."""
        try:
            _api.delete_transcription(job_id)
            return _ok({"deleted": job_id})
        except Exception as e:
            return _err(e)


# EOF
