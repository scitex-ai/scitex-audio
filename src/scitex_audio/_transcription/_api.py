#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_api.py

"""Function-style API over the local user's transcription jobs.

The same operations as the REST API (``/api/v1/audio/transcriptions``),
the ``scitex-audio transcription`` CLI group and the ``audio_*_transcription``
MCP tools, as plain functions. Jobs are stored in
``$SCITEX_AUDIO_TRANSCRIPTION_DIR``. A web host uses its own project-scoped
:class:`TranscriptionJobs` instead.

>>> from scitex_audio import submit_transcription, get_transcription
>>> [job] = submit_transcription("meeting.mp3", num_speakers=4, wait=True)
>>> print(get_transcription(job["id"], format="md")["result"])
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Union

from ._local import local_jobs

__all__ = [
    "submit_transcription",
    "get_transcription",
    "list_transcriptions",
    "rename_speakers",
    "export_transcription",
    "resume_transcription",
    "delete_transcription",
]


def submit_transcription(
    path: Union[str, Path], wait: bool = False, recursive: bool = False, **options: Any
) -> list[dict]:
    """Queue a recording (or every recording in a folder); return job statuses.

    ``options`` are those of :meth:`TranscriptionJobs.submit` (``language``,
    ``num_speakers``, ``speakers``, ``backend``, ``model``, ``labels``,
    ``title``, ``webhook`` ...). With ``wait=True`` this returns after every job
    has finished.
    """
    jobs = local_jobs()
    options.setdefault("speakers", True)
    p = Path(path).expanduser()
    ids = (jobs.submit_folder(p, recursive=recursive, **options) if p.is_dir()
           else [jobs.submit(path=p, **options)])  # fmt: skip
    if wait:
        for i in ids:
            jobs.wait(i, timeout=7 * 24 * 3600, poll=1.0)
    return [jobs.status(i) for i in ids]


def get_transcription(job_id: str, format: Optional[str] = None) -> dict:
    """A job's status; with ``format`` (txt/srt/json/md) also ``result``."""
    jobs = local_jobs()
    st = jobs.status(job_id)
    if format == "md":
        st["result"] = jobs.minutes(job_id, "md").decode("utf-8")
    elif format:
        st["result"] = jobs.result(job_id, format)
    return st


def list_transcriptions() -> list[dict]:
    """Every job's status, newest first."""
    return local_jobs().list_jobs()


def rename_speakers(job_id: str, names: Mapping[str, str]) -> dict[str, str]:
    """Name a finished job's speakers, e.g. ``{"人A": "渡辺"}``; returns the mapping."""
    return local_jobs().rename_speakers(job_id, names)


def export_transcription(
    job_id: str, format: str = "md", path: Optional[Union[str, Path]] = None,
    title: Optional[str] = None,
) -> Union[bytes, Path]:  # fmt: skip
    """Minutes (md/docx) or a transcript (txt/srt/json) of a finished job.

    Returns the bytes, or writes them to ``path`` (mode 0600) and returns it.
    """
    import os

    jobs = local_jobs()
    data = (jobs.minutes(job_id, format, title=title) if format in ("md", "docx")
            else jobs.result(job_id, format).encode("utf-8"))  # fmt: skip
    if path is None:
        return data
    out = Path(path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return out


def resume_transcription(job_id: str, wait: bool = False) -> dict:
    """Resume an interrupted or failed job after its last decoded segment."""
    jobs = local_jobs()
    jobs.resume(job_id)
    if wait:
        jobs.wait(job_id, timeout=7 * 24 * 3600, poll=1.0)
    return jobs.status(job_id)


def delete_transcription(job_id: str) -> None:
    """Delete a finished job and its files."""
    local_jobs().delete(job_id)


# EOF
