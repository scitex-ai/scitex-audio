#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_quality.py

"""Transcript quality report and hallucination-loop guard.

Whisper models can fall into a repetition loop — the same sentence emitted
for every window until the end of the file. whisper.cpp ``small`` with
greedy decoding produced 165 identical lines out of 166 on a 74-minute
meeting (2026-12-16). Such output looks like a transcript but is useless,
so every transcription is scored here and the caller decides whether a
loop is fatal (``on_loop="raise"``), a warning, or ignored.

Short backchannels (``はい``, ``Yes.``) legitimately repeat, so the
run-length and top-share checks only count texts longer than
``SHORT_TEXT_CHARS`` after normalisation.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any, Iterable

import scitex_logging as slogging

__all__ = [
    "assess_quality",
    "check_quality",
    "TranscriptQualityError",
    "LOOP_THRESHOLDS",
]

logger = slogging.getLogger(__name__)

SHORT_TEXT_CHARS = 3

#: Thresholds; override per call with ``assess_quality(..., thresholds=...)``.
LOOP_THRESHOLDS: dict[str, float] = {
    "min_segments": 10,  # below this, ratios are too noisy to judge
    "loop_unique_ratio": 0.3,  # unique/total below this -> loop
    "loop_repeat_run": 8,  # this many identical consecutive texts -> loop
    "warn_unique_ratio": 0.6,
    "warn_repeat_run": 4,
    "warn_top_share": 0.2,  # most common (non-short) text share
    "warn_max_chars_per_min": 1200.0,  # denser than any human speech
    "warn_min_chars_per_min": 10.0,  # near-empty output on >= 1 min audio
}

_PUNCT = re.compile(r"[\s\W_]+", re.UNICODE)


class TranscriptQualityError(RuntimeError):
    """Raised when a transcript fails the loop guard and ``on_loop="raise"``.

    The offending transcript is attached as ``.transcript`` so callers can
    still save or inspect it.
    """

    def __init__(self, message: str, transcript: Any = None):
        super().__init__(message)
        self.transcript = transcript


#: [音楽], (拍手), 【無音】: what whisper.cpp prints where nobody speaks.
_NO_SPEECH = re.compile(r"\s*[\[(（【〔♪][^\])）】〕♪]{0,20}[\])）】〕♪]\s*")


def _normalise(text: str) -> str:
    return _PUNCT.sub("", unicodedata.normalize("NFKC", text)).lower()


def _longest_run(items: list[str]) -> int:
    best = run = 0
    prev = None
    for it in items:
        run = run + 1 if it == prev else 1
        prev = it
        if len(it) > SHORT_TEXT_CHARS:
            best = max(best, run)
    return best


def assess_quality(
    texts: Iterable[str],
    duration: float,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Score a list of segment texts.

    Parameters
    ----------
    texts : iterable of str
        Segment texts in time order.
    duration : float
        Audio duration in seconds (for chars/min).
    thresholds : dict, optional
        Overrides for :data:`LOOP_THRESHOLDS`.

    Returns
    -------
    dict
        ``n_segments``, ``n_unique``, ``unique_ratio``, ``max_repeat_run``,
        ``top_text_share``, ``chars``, ``chars_per_min``, ``status``
        (``ok`` / ``warn`` / ``loop`` / ``empty``) and ``issues`` (list of
        human-readable reasons).
    """
    th = {**LOOP_THRESHOLDS, **(thresholds or {})}
    # A long pause is many times [音楽], which is no loop; invented text in it is one.
    norm = [_normalise(t) for t in texts if not _NO_SPEECH.fullmatch(t)]
    norm = [t for t in norm if t]
    n = len(norm)
    chars = sum(len(t) for t in norm)
    minutes = duration / 60.0 if duration > 0 else 0.0
    cpm = chars / minutes if minutes > 0 else 0.0
    unique = len(set(norm))
    ratio = unique / n if n else 0.0
    long_texts = [t for t in norm if len(t) > SHORT_TEXT_CHARS]
    top_share = (
        Counter(long_texts).most_common(1)[0][1] / n if long_texts and n else 0.0
    )
    run = _longest_run(norm)

    issues: list[str] = []
    status = "ok"
    if n == 0:
        status = "empty"
        issues.append("no speech segments were transcribed")
    else:
        judged = n >= th["min_segments"]
        if judged and ratio < th["loop_unique_ratio"]:
            issues.append(f"unique ratio {ratio:.2f} < {th['loop_unique_ratio']}")
        if run >= th["loop_repeat_run"]:
            issues.append(f"{run} identical consecutive segments")
        if issues:
            status = "loop"
        else:
            if judged and ratio < th["warn_unique_ratio"]:
                issues.append(f"low unique ratio {ratio:.2f}")
            if run >= th["warn_repeat_run"]:
                issues.append(f"{run} identical consecutive segments")
            if judged and top_share > th["warn_top_share"]:
                issues.append(f"one text is {top_share:.0%} of segments")
            if cpm > th["warn_max_chars_per_min"]:
                issues.append(f"{cpm:.0f} chars/min is implausibly dense")
            if minutes >= 1 and cpm < th["warn_min_chars_per_min"]:
                issues.append(f"only {cpm:.1f} chars/min")
            if issues:
                status = "warn"

    return {
        "n_segments": n,
        "n_unique": unique,
        "unique_ratio": round(ratio, 3),
        "max_repeat_run": run,
        "top_text_share": round(top_share, 3),
        "chars": chars,
        "chars_per_min": round(cpm, 1),
        "status": status,
        "issues": issues,
    }


def check_quality(transcript: Any, on_loop: str = "raise") -> None:
    """Act on ``transcript.quality["status"]``.

    Parameters
    ----------
    transcript : Transcript
    on_loop : {"raise", "warn", "ignore"}
        ``raise`` raises :class:`TranscriptQualityError` on a loop;
        ``warn`` logs a warning; ``ignore`` does nothing. ``warn``-level
        findings are always logged unless ``ignore``.
    """
    if on_loop not in ("raise", "warn", "ignore"):
        raise ValueError(f"on_loop must be raise|warn|ignore, got {on_loop!r}")
    q = transcript.quality
    status = q.get("status")
    if on_loop == "ignore" or status == "ok":
        return
    msg = (
        f"transcript quality {status}: {'; '.join(q.get('issues', []))} "
        f"(segments={q.get('n_segments')}, unique_ratio={q.get('unique_ratio')}, "
        f"chars/min={q.get('chars_per_min')})"
    )
    if status == "loop" and on_loop == "raise":
        raise TranscriptQualityError(
            msg + " — likely a hallucination loop; retry with beam search, "
            "VAD and condition_on_previous_text=False (faster-whisper backend)",
            transcript,
        )
    logger.warning(msg)


# EOF
