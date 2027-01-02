#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/__init__.py

"""Local transcription + speaker identification.

Public surface (re-exported from :mod:`scitex_audio`):

- :func:`transcribe_audio` — faster-whisper / whisper.cpp -> Transcript,
  with a hallucination-loop guard.
- :func:`diarize` — who-spoke-when with top-k posteriors per segment.
- :func:`merge_diarization` — attach speakers to transcript segments.
- :func:`transcribe_and_diarize` — the three steps in one call.
- :func:`check_speech` — a recording against the text that was to be said.
- :func:`format_transcript` / :func:`save_transcript` — txt / srt / json.
- :func:`transcribe_folder` — every recording in a folder, skipping done ones.
- :func:`apply_speaker_names` — 人A -> a real name.
- :func:`format_minutes` / :func:`save_minutes` — Markdown / Word minutes.
- :class:`TranscriptionJobs` — background jobs (resume, rename, webhook).
"""

from __future__ import annotations

import json
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Union

from ._api import (
    delete_transcription,
    export_transcription,
    get_transcription,
    list_transcriptions,
    rename_speakers,
    resume_transcription,
    submit_transcription,
)
from ._audio import load_audio
from ._diarize import diarize, speaker_labels
from ._jobs import JobNotFound, TranscriptionJobs
from ._jobs_ops import AUDIO_SUFFIXES
from ._merge import merge_diarization
from ._minutes import apply_speaker_names, format_minutes, save_minutes, speaker_minutes
from ._models import Diarization, Segment, SpeakerTurn, Transcript
from ._narration import check_narration, compare_narration
from ._quality import TranscriptQualityError, assess_quality
from ._round_trip import check_speech, compare_speech
from ._sherpa import SherpaOnnxEngine, ensure_diarization_models
from ._transcribe import transcribe_audio
from ._writers import format_transcript, save_transcript

from ._cut import cut_recording

__all__ = [
    "cut_recording",
    "transcribe_audio",
    "diarize",
    "merge_diarization",
    "transcribe_and_diarize",
    "format_transcript",
    "save_transcript",
    "load_audio",
    "assess_quality",
    "speaker_labels",
    "ensure_diarization_models",
    "SherpaOnnxEngine",
    "Segment",
    "Transcript",
    "SpeakerTurn",
    "Diarization",
    "TranscriptQualityError",
    "TranscriptionJobs",
    "JobNotFound",
    "transcribe_folder",
    "check_narration",
    "check_speech",
    "compare_narration",
    "compare_speech",
    "apply_speaker_names",
    "speaker_minutes",
    "format_minutes",
    "save_minutes",
    "submit_transcription",
    "get_transcription",
    "list_transcriptions",
    "rename_speakers",
    "export_transcription",
    "resume_transcription",
    "delete_transcription",
]


def transcribe_and_diarize(
    audio: Any,
    num_speakers: Optional[int] = None,
    language: Optional[str] = None,
    speakers: bool = True,
    labels: Union[str, Sequence[str]] = "ja",
    top_k: int = 3,
    low_confidence: float = 0.6,
    transcribe_options: Optional[dict[str, Any]] = None,
    diarize_options: Optional[dict[str, Any]] = None,
    progress: Optional[Callable[[str, float], None]] = None,
) -> Transcript:
    """Transcribe ``audio`` and, if ``speakers``, label every segment.

    The audio is decoded once and shared by both steps. Extra keyword
    arguments go to :func:`transcribe_audio` via ``transcribe_options`` and
    to :func:`diarize` via ``diarize_options``. ``progress(stage, fraction)``
    is called with stage ``"transcribing"`` / ``"diarizing"`` and the
    fraction (0..1) of that stage completed.
    """
    topts = dict(transcribe_options or {})
    if (
        speakers
        and not (diarize_options or {}).get("engine")
        and find_spec("sherpa_onnx") is None
    ):
        # Said before an hour of audio is decoded, not after.
        raise ImportError(
            "speaker recognition needs: pip install 'scitex-audio[diarize]'"
        )
    samples = load_audio(audio)
    # whisper-cli reads files itself; faster-whisper reuses the decoded array
    src = audio if topts.get("backend") == "whisper.cpp" else samples
    if progress:
        progress("transcribing", 0.0)
        topts.setdefault("progress", lambda f: progress("transcribing", f))
    tr = transcribe_audio(src, language=language, **topts)
    if not isinstance(audio, type(samples)):
        tr.meta["audio_path"] = str(audio)
    if not speakers or not tr.segments:
        return tr
    d = diarize(
        samples,
        num_speakers=num_speakers,
        segments=tr.segments,
        top_k=top_k,
        labels=labels,
        low_confidence=low_confidence,
        progress=(lambda f: progress("diarizing", f)) if progress else None,
        **(diarize_options or {}),
    )
    return merge_diarization(tr, d)


def _finished(result: Path) -> bool:
    """Whether an earlier run left a transcript there that passed the loop guard."""
    try:
        quality = json.loads(result.read_text(encoding="utf-8")).get("quality") or {}
    except (OSError, ValueError, AttributeError):
        return False
    return quality.get("status") != "loop"


def transcribe_folder(
    folder: Union[str, Path],
    out_dir: Union[str, Path],
    recursive: bool = False,
    skip_existing: bool = True,
    minutes: Sequence[str] = (),
    on_file: Optional[Callable[[Path, Any], None]] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Transcribe every recording in ``folder`` into ``out_dir``.

    Each ``<stem>.<ext>`` produces ``<stem>.txt/.srt/.json`` (mode 0600; the
    whole file name where two recordings share a stem), plus
    ``<stem>.md`` / ``<stem>.docx`` when ``minutes=("md", "docx")``. With
    ``skip_existing`` (default), a file whose ``<stem>.json`` already exists is
    skipped, so re-running the same command continues an interrupted batch.
    A file that fails, including on the loop guard, is recorded and the batch
    goes on; running it again tries the failed ones again.

    Parameters
    ----------
    kwargs
        Passed to :func:`transcribe_and_diarize` (``num_speakers``,
        ``language``, ``transcribe_options``, ...).
    on_file : callable, optional
        Called as ``on_file(path, transcript_or_exception)`` after each file.

    Returns
    -------
    dict
        ``{"done": [...], "skipped": [...], "failed": {name: error}}``.
    """
    folder, out = Path(folder), Path(out_dir)
    files = sorted(p for p in (folder.rglob("*") if recursive else folder.iterdir())
                   if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES)  # fmt: skip
    report: dict[str, Any] = {"done": [], "skipped": [], "failed": {}}
    out.mkdir(parents=True, exist_ok=True)  # a folder, also when its name has a dot
    named = {
        f: f.stem
        if not recursive
        else "__".join(f.relative_to(folder).with_suffix("").parts)
        for f in files
    }
    shared = {stem for stem in named.values() if list(named.values()).count(stem) > 1}
    for f in files:
        stem = (
            named[f] if named[f] not in shared else named[f] + f.suffix
        )  # x.m4a beside x.mp3
        if skip_existing and _finished(out / f"{stem}.json"):
            report["skipped"].append(f.name)
            continue
        try:
            tr = transcribe_and_diarize(f, **kwargs)
        except TranscriptQualityError as e:
            tr = e.transcript
            report["failed"][f.name] = str(e)
        except Exception as e:  # keep the batch going; report per file
            report["failed"][f.name] = f"{type(e).__name__}: {e}"
            if on_file:
                on_file(f, e)
            continue
        save_transcript(tr, out, stem=stem)
        for fmt in minutes:
            save_minutes(tr, out / f"{stem}.{fmt}", title=f.stem)
        if f.name not in report["failed"]:
            report["done"].append(f.name)
        if on_file:
            on_file(f, tr)
    return report


# EOF
