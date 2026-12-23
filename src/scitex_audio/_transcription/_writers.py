#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_writers.py

"""Render / save a :class:`Transcript` as txt, srt or json.

TXT line: ``[hh:mm:ss] 人A(0.82): text`` — a trailing ``?`` after the
score marks a low-confidence speaker (``人B(0.41?)``). Without
diarization: ``[hh:mm:ss] text``.

Files are written with mode 0600: meeting transcripts are private.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable, Union

from ._models import Transcript

__all__ = ["format_transcript", "save_transcript", "FORMATS"]

FORMATS = ("txt", "srt", "json")


def _clock(t: float, sep: str = ",", ms: bool = True) -> str:
    total_ms = int(round(max(t, 0.0) * 1000))
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, rem = divmod(rem, 1000)
    base = f"{h:02d}:{m:02d}:{s:02d}"
    return f"{base}{sep}{rem:03d}" if ms else base


def _who(seg, with_score: bool = True) -> str:
    if not seg.speaker:
        return ""
    if with_score and seg.confidence is not None:
        flag = "?" if seg.low_confidence else ""
        return f"{seg.speaker}({seg.confidence:.2f}{flag}): "
    return f"{seg.speaker}: "


def format_transcript(transcript: Transcript, fmt: str = "txt") -> str:
    """Render ``transcript`` as ``txt``, ``srt`` or ``json`` text."""
    if fmt == "json":
        return json.dumps(transcript.to_dict(), ensure_ascii=False, indent=1) + "\n"
    if fmt == "txt":
        lines = []
        if any(s.speaker for s in transcript.segments):
            thr = transcript.meta.get("diarization", {}).get("low_confidence_threshold")
            lines.append(
                "# 話者(p): top-1 speaker and its posterior; '?' = p < "
                f"{thr if thr is not None else 'threshold'} (low confidence)"
            )
        for s in transcript.segments:
            lines.append(f"[{_clock(s.start, ms=False)}] {_who(s)}{s.text}")
        return "\n".join(lines) + "\n"
    if fmt == "srt":
        blocks = []
        for i, s in enumerate(transcript.segments, 1):
            blocks.append(
                f"{i}\n{_clock(s.start)} --> {_clock(s.end)}\n{_who(s, False)}{s.text}\n"
            )
        return "\n".join(blocks)
    raise ValueError(f"unknown format {fmt!r}; choose from {FORMATS}")


def save_transcript(
    transcript: Transcript,
    out: Union[str, Path],
    formats: Iterable[str] = FORMATS,
    stem: str = "transcript",
) -> dict[str, Path]:
    """Write ``transcript`` in each of ``formats``.

    Parameters
    ----------
    out : str or Path
        A directory (files become ``<out>/<stem>.<fmt>``) or a path whose
        suffix is dropped and replaced per format.
    formats : iterable of {"txt", "srt", "json"}
    stem : str
        File stem when ``out`` is a directory.

    Returns
    -------
    dict
        Format -> written path. Files are created with mode 0600.
    """
    out = Path(out)
    base = out / stem if (out.is_dir() or not out.suffix) else out.with_suffix("")
    base.parent.mkdir(parents=True, exist_ok=True)
    written = {}
    for fmt in formats:
        p = base.with_name(f"{base.name}.{fmt}")
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(format_transcript(transcript, fmt))
        os.chmod(p, 0o600)
        written[fmt] = p
    return written


# EOF
