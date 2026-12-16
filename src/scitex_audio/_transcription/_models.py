#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_models.py

"""Data model shared by transcription, diarization and the writers.

Times are seconds (float) from the start of the audio. A ``Segment`` may
carry a speaker label and a top-k posterior once diarization has been
merged in; before that both are empty.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

__all__ = ["Segment", "Transcript", "SpeakerTurn", "Diarization"]


@dataclass
class Segment:
    """One transcribed utterance.

    Attributes
    ----------
    start, end : float
        Seconds from the start of the audio.
    text : str
        Transcribed text (stripped).
    speaker : str or None
        Display label (e.g. ``"人A"``) after diarization.
    posterior : list of (label, p)
        Top-k speaker posterior, most likely first. ``p`` is a softmax over
        cosine similarities to speaker centroids — a relative score, not a
        calibrated probability.
    low_confidence : bool
        True when the top-1 posterior is below the configured threshold.
    """

    start: float
    end: float
    text: str
    speaker: Optional[str] = None
    posterior: list[tuple[str, float]] = field(default_factory=list)
    low_confidence: bool = False

    @property
    def confidence(self) -> Optional[float]:
        """Top-1 posterior, or None before diarization."""
        return self.posterior[0][1] if self.posterior else None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["posterior"] = [{"speaker": s, "p": p} for s, p in self.posterior]
        return d


@dataclass
class Transcript:
    """A transcription result plus its quality report.

    Attributes
    ----------
    segments : list of Segment
    language : str or None
        Language used / detected.
    duration : float
        Audio duration in seconds.
    quality : dict
        Output of :func:`assess_quality` (segment count, unique ratio,
        chars/min, loop verdict).
    meta : dict
        Backend, model, decode options, wall time, diarization summary.
    """

    segments: list[Segment]
    language: Optional[str] = None
    duration: float = 0.0
    quality: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """All segment texts joined by spaces."""
        return " ".join(s.text for s in self.segments if s.text)

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "duration": self.duration,
            "quality": self.quality,
            "meta": self.meta,
            "segments": [s.to_dict() for s in self.segments],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Transcript":
        segs = []
        for s in d.get("segments", []):
            post = [
                (p["speaker"], float(p["p"])) if isinstance(p, dict) else tuple(p)
                for p in s.get("posterior", [])
            ]
            segs.append(
                Segment(
                    start=float(s["start"]),
                    end=float(s["end"]),
                    text=s.get("text", ""),
                    speaker=s.get("speaker"),
                    posterior=post,
                    low_confidence=bool(s.get("low_confidence", False)),
                )
            )
        return cls(
            segments=segs,
            language=d.get("language"),
            duration=float(d.get("duration", 0.0)),
            quality=dict(d.get("quality", {})),
            meta=dict(d.get("meta", {})),
        )


@dataclass
class SpeakerTurn:
    """One labelled stretch of audio from :func:`diarize`.

    ``overlap_speaker`` is the speaker of the diarization turn with the
    largest time overlap (the hard label); ``speaker`` is the top-1 of the
    embedding posterior. They usually agree.
    """

    start: float
    end: float
    speaker: str
    posterior: list[tuple[str, float]] = field(default_factory=list)
    low_confidence: bool = False
    overlap_speaker: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["posterior"] = [{"speaker": s, "p": p} for s, p in self.posterior]
        return d


@dataclass
class Diarization:
    """Result of :func:`diarize`.

    Attributes
    ----------
    labels : list of SpeakerTurn
        One entry per input segment (same order) when ``segments`` was
        given, otherwise one per diarization turn.
    turns : list of (start, end, speaker)
        Hard diarization turns after label mapping and small-speaker merge.
    speakers : list of str
        Display labels in order of first appearance.
    summary : dict
        Talk time per speaker, counts, thresholds, wall time.
    """

    labels: list[SpeakerTurn]
    turns: list[tuple[float, float, str]]
    speakers: list[str]
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "speakers": self.speakers,
            "summary": self.summary,
            "turns": [
                {"start": a, "end": b, "speaker": k} for a, b, k in self.turns
            ],
            "labels": [t.to_dict() for t in self.labels],
        }


# EOF
