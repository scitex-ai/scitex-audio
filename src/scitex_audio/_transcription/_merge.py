#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_merge.py

"""Attach diarization labels to transcript segments."""

from __future__ import annotations

import copy

from ._models import Diarization, Transcript

__all__ = ["merge_diarization"]

TRIM_MIN_S = 0.5


def merge_diarization(
    transcript: Transcript,
    diarization: Diarization,
    trim_to_speech: bool = True,
) -> Transcript:
    """Return a copy of ``transcript`` with speaker, posterior and flags set.

    When ``diarization`` was computed with ``segments=transcript.segments``
    (``summary["source"] == "segments"``) labels are matched by position;
    otherwise each segment takes the label with the largest time overlap.

    Parameters
    ----------
    trim_to_speech : bool
        Positional match only: move each segment's start/end to the speech
        actually found inside it (fixes e.g. a 0:00-9:34 segment whose
        speech starts at 9:20) when either edge moves by more than
        ``TRIM_MIN_S``. The count is recorded in
        ``meta["diarization"]["n_trimmed_to_speech"]``; text is unchanged.
    """
    out = copy.deepcopy(transcript)
    labels = diarization.labels
    positional = diarization.summary.get("source") == "segments" and len(labels) == len(
        out.segments
    )
    n_trimmed = 0
    for i, seg in enumerate(out.segments):
        if positional:
            lab = labels[i]
            moved = max(abs(lab.start - seg.start), abs(lab.end - seg.end))
            if trim_to_speech and moved > TRIM_MIN_S:
                seg.start, seg.end = lab.start, lab.end
                n_trimmed += 1
        else:
            best, lab = 0.0, None
            for cand in labels:
                ov = min(seg.end, cand.end) - max(seg.start, cand.start)
                if ov > best:
                    best, lab = ov, cand
            if lab is None:
                continue
        seg.speaker = lab.speaker
        seg.posterior = list(lab.posterior)
        seg.low_confidence = lab.low_confidence
    out.meta["diarization"] = {
        **diarization.summary,
        "speakers": diarization.speakers,
        "match": "positional" if positional else "max-overlap",
        "n_trimmed_to_speech": n_trimmed,
    }
    return out


# EOF
