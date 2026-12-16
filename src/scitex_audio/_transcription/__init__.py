#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/__init__.py

"""Local transcription + speaker identification.

Public surface (re-exported from :mod:`scitex_audio`):

- :func:`transcribe_audio` — faster-whisper / whisper.cpp -> Transcript,
  with a hallucination-loop guard.
- :func:`diarize` — who-spoke-when with top-k posteriors per segment.
- :func:`merge_diarization` — attach speakers to transcript segments.
- :func:`transcribe_and_diarize` — the three steps in one call.
- :func:`format_transcript` / :func:`save_transcript` — txt / srt / json.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence, Union

from ._audio import load_audio
from ._diarize import diarize, speaker_labels
from ._jobs import JobNotFound, TranscriptionJobs
from ._merge import merge_diarization
from ._models import Diarization, Segment, SpeakerTurn, Transcript
from ._quality import TranscriptQualityError, assess_quality
from ._sherpa import SherpaOnnxEngine, ensure_diarization_models
from ._transcribe import transcribe_audio
from ._writers import format_transcript, save_transcript

__all__ = [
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


# EOF
