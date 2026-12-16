#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_minutes.py

"""Speaker naming and meeting minutes (Markdown / Word).

After listening, people replace 人A / 人B with real names.
:func:`apply_speaker_names` does that on a copy of the transcript, and
:func:`format_minutes` / :func:`save_minutes` turn the transcript into
minutes:

- consecutive segments from the same speaker are merged into one paragraph;
- each paragraph starts with its timestamp and speaker;
- a header lists the date, duration, language and per-speaker talk time.

Word output (``.docx``) needs ``pip install 'scitex-audio[docx]'``
(python-docx).
"""

from __future__ import annotations

import copy
import io
import os
from pathlib import Path
from typing import Mapping, Optional, Union

from ._models import Transcript

__all__ = [
    "apply_speaker_names",
    "speaker_minutes",
    "format_minutes",
    "save_minutes",
    "MINUTES_FORMATS",
]

MINUTES_FORMATS = ("md", "docx")


def apply_speaker_names(transcript: Transcript, names: Mapping[str, str]) -> Transcript:
    """Return a copy with speaker labels replaced by ``names``.

    Parameters
    ----------
    names : mapping
        ``{"人A": "渡辺", "人B": "新井"}``. Labels that are not mapped are
        kept. Posterior entries are renamed too. The mapping is recorded in
        ``meta["speaker_names"]``.
    """
    clean = {str(k): str(v).strip() for k, v in names.items() if str(v).strip()}
    out = copy.deepcopy(transcript)
    for seg in out.segments:
        if seg.speaker in clean:
            seg.speaker = clean[seg.speaker]
        seg.posterior = [(clean.get(k, k), p) for k, p in seg.posterior]
    out.meta["speaker_names"] = {**out.meta.get("speaker_names", {}), **clean}
    return out


def speaker_minutes(transcript: Transcript) -> dict[str, float]:
    """Talk time per speaker in minutes (segment durations), largest first."""
    acc: dict[str, float] = {}
    for s in transcript.segments:
        if s.speaker:
            acc[s.speaker] = acc.get(s.speaker, 0.0) + max(0.0, s.end - s.start) / 60
    return dict(sorted(((k, round(v, 1)) for k, v in acc.items()), key=lambda kv: -kv[1]))


def _clock(t: float) -> str:
    t = int(max(t, 0))
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def _paragraphs(transcript: Transcript) -> list[tuple[float, Optional[str], bool, str]]:
    """(start, speaker, any_low_confidence, text) with same-speaker runs merged."""
    paras: list[list] = []
    for s in transcript.segments:
        if not s.text:
            continue
        if paras and paras[-1][1] == s.speaker:
            paras[-1][2] = paras[-1][2] or s.low_confidence
            paras[-1][3].append(s.text)
        else:
            paras.append([s.start, s.speaker, s.low_confidence, [s.text]])
    return [(a, k, low, " ".join(texts)) for a, k, low, texts in paras]


def _header(transcript: Transcript, title: str, date: Optional[str]) -> list[tuple[str, str]]:
    rows = []
    if date:
        rows.append(("Date", date))
    rows.append(("Duration", _clock(transcript.duration)))
    if transcript.language:
        rows.append(("Language", transcript.language))
    mins = speaker_minutes(transcript)
    if mins:
        rows.append(("Speakers", ", ".join(f"{k} ({v} min)" for k, v in mins.items())))
    q = transcript.quality
    if q:
        rows.append(("Transcript quality", f"{q.get('status')} ({q.get('n_segments')} segments)"))
    return rows


def format_minutes(
    transcript: Transcript, title: str = "Meeting minutes", date: Optional[str] = None
) -> str:
    """Markdown minutes: a header and one timestamped paragraph per speaker turn.

    A ``?`` after a speaker name marks a turn that contains a low-confidence
    speaker label.
    """
    lines = [f"# {title}", ""]
    lines += [f"- **{k}:** {v}" for k, v in _header(transcript, title, date)]
    lines += ["", "## Transcript", ""]
    for start, who, low, text in _paragraphs(transcript):
        name = f" {who}{'?' if low else ''}" if who else ""
        lines.append(f"**[{_clock(start)}]{name}:** {text}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _docx_bytes(transcript: Transcript, title: str, date: Optional[str]) -> bytes:
    try:
        import docx
    except ImportError as e:
        raise ImportError(
            "Word export needs python-docx. Install with: pip install 'scitex-audio[docx]'"
        ) from e
    d = docx.Document()
    d.add_heading(title, level=1)
    for k, v in _header(transcript, title, date):
        p = d.add_paragraph(style="List Bullet")
        p.add_run(f"{k}: ").bold = True
        p.add_run(v)
    d.add_heading("Transcript", level=2)
    for start, who, low, text in _paragraphs(transcript):
        p = d.add_paragraph()
        head = f"[{_clock(start)}]" + (f" {who}{'?' if low else ''}" if who else "") + ": "
        p.add_run(head).bold = True
        p.add_run(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def save_minutes(
    transcript: Transcript,
    path: Union[str, Path],
    title: str = "Meeting minutes",
    date: Optional[str] = None,
) -> Path:
    """Write minutes to ``path``; the suffix (``.md`` / ``.docx``) picks the format.

    The file is created with mode 0600.
    """
    path = Path(path)
    fmt = path.suffix.lstrip(".").lower()
    if fmt not in MINUTES_FORMATS:
        raise ValueError(f"minutes format must be one of {MINUTES_FORMATS}, got {path.suffix!r}")
    data = (
        format_minutes(transcript, title, date).encode("utf-8")
        if fmt == "md"
        else _docx_bytes(transcript, title, date)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    return path


def minutes_bytes(
    transcript: Transcript, fmt: str, title: str = "Meeting minutes", date: Optional[str] = None
) -> bytes:
    """Minutes as bytes in ``fmt`` (``md`` or ``docx``)."""
    if fmt == "md":
        return format_minutes(transcript, title, date).encode("utf-8")
    if fmt == "docx":
        return _docx_bytes(transcript, title, date)
    raise ValueError(f"minutes format must be one of {MINUTES_FORMATS}")


# EOF
