#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_diarize.py

"""Speaker identification with per-segment top-k posteriors.

Pipeline
--------
1. Hard diarization turns from the engine (default sherpa-onnx:
   pyannote segmentation-3.0 + ERes2Net + agglomerative clustering).
   With a known ``num_speakers`` the engine still counts freely (it finds
   too many voices in a long recording) and the voices are then joined down
   to that count, weighing talk time and difference (:func:`_join_to_count`).
   Asking the engine for the count directly can leave one odd noise as a
   "speaker" and put everybody else into the other one.
2. One centroid per speaker: mean embedding of its turns, cut into
   <= 10 s windows (turns < 1.5 s are skipped unless a speaker has none
   longer).
3. With an unknown speaker count, speakers whose total talk time is below
   ``min_speaker_seconds`` are folded into the nearest centroid — very
   short clusters are usually spurious splits of a real speaker.
4. Each unit (a transcript segment, or a turn when no segments are given)
   is embedded **on its speech portion only** — the parts covered by
   diarization turns — so a segment with a long silent lead-in is
   labelled by its speech, and its reported start/end are trimmed to it.
5. Posterior = softmax(cosine(unit, centroid) / temperature), top-k kept;
   top-1 below ``low_confidence`` flags the unit. This is a relative score,
   not a calibrated probability.
"""

from __future__ import annotations

import inspect
import time
from typing import Any, Callable, Optional, Protocol, Sequence, Union

import numpy as np

from ._audio import SAMPLE_RATE, AudioInput, load_audio
from ._models import Diarization, Segment, SpeakerTurn

__all__ = ["diarize", "speaker_labels", "DiarizationEngine"]

WINDOW_S = 10.0  # max embedding window
MIN_TURN_S = 1.5  # turns shorter than this do not feed centroids
MIN_EMBED_S = 1.0  # shorter units are widened (centred) to this
DEFAULT_MIN_SPEAKER_S = 20.0  # spurious splits seen at 16-56 s in a 74-min meeting
MIN_SPEAKER_SHARE = 0.05  # ... but never more than 5 % of all speech


class DiarizationEngine(Protocol):
    """What :func:`diarize` needs from a backend."""

    def diarize(
        self, samples: np.ndarray, num_speakers: Optional[int] = None
    ) -> list[tuple[float, float, int]]: ...

    def embed(self, samples: np.ndarray) -> np.ndarray: ...


def speaker_labels(n: int, style: Union[str, Sequence[str]] = "ja") -> list[str]:
    """Return ``n`` display labels.

    Parameters
    ----------
    style : "ja", "en", format string, or sequence of str
        ``"ja"`` -> 人A, 人B, ...; ``"en"`` -> Speaker A, Speaker B, ...;
        a string containing ``{letter}`` or ``{index}`` is formatted
        (``index`` is 1-based); a sequence is used verbatim (needs >= n).
    """
    if not isinstance(style, str):
        names = list(style)
        if len(names) < n:
            raise ValueError(f"{n} speakers found but only {len(names)} labels given")
        return names[:n]
    fmt = {"ja": "人{letter}", "en": "Speaker {letter}"}.get(style, style)
    if "{letter}" not in fmt and "{index}" not in fmt:
        raise ValueError(f"label style must be ja|en|a list|a '{{letter}}' format: {style!r}")
    out = []
    for i in range(n):
        letter = chr(ord("A") + i) if i < 26 else str(i + 1)
        # No str.format: a caller's "{letter:>30000000}" would fill the memory.
        out.append(fmt.replace("{letter}", letter).replace("{index}", str(i + 1)))
    return out


def _slice(x: np.ndarray, a: float, b: float) -> np.ndarray:
    return x[max(0, int(a * SAMPLE_RATE)) : max(0, int(b * SAMPLE_RATE))]


def _widen(a: float, b: float, total: float) -> tuple[float, float]:
    if b - a >= MIN_EMBED_S:
        return a, b
    c = (a + b) / 2
    a = max(0.0, c - MIN_EMBED_S / 2)
    return a, min(total, a + MIN_EMBED_S)


def _embed_intervals(engine, x: np.ndarray, spans: list[tuple[float, float]]) -> np.ndarray:
    """Mean embedding over ``spans``, each cut into <= WINDOW_S windows."""
    total = x.size / SAMPLE_RATE
    embs = []
    for a, b in spans:
        w = a
        while w < b:
            wa, wb = _widen(w, min(w + WINDOW_S, b), total)
            embs.append(engine.embed(_slice(x, wa, wb)))
            w += WINDOW_S
    e = np.mean(embs, axis=0)
    return e / (np.linalg.norm(e) + 1e-9)


def _speech_spans(a: float, b: float, turns) -> list[tuple[float, float]]:
    spans = sorted((max(a, t0), min(b, t1)) for t0, t1, _ in turns if t1 > a and t0 < b)
    merged: list[list[float]] = []
    for s0, s1 in spans:
        if merged and s0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], s1)
        else:
            merged.append([s0, s1])
    return [(s0, s1) for s0, s1 in merged if s1 > s0]


def _centroids(engine, x, turns) -> dict[int, np.ndarray]:
    by_k: dict[int, list] = {}
    for a, b, k in turns:
        by_k.setdefault(k, []).append((a, b))
    cents = {}
    for k, spans in by_k.items():
        long = [s for s in spans if s[1] - s[0] >= MIN_TURN_S]
        cents[k] = _embed_intervals(engine, x, long or [max(spans, key=lambda s: s[1] - s[0])])
    return cents


def _merge_small_speakers(turns, cents, min_s: float) -> tuple[list, dict, list]:
    """Fold speakers with < min_s talk time into their nearest centroid."""
    merged_log = []
    while len(cents) > 1:
        talk: dict[int, float] = {}
        for a, b, k in turns:
            talk[k] = talk.get(k, 0.0) + (b - a)
        k_small = min(talk, key=talk.get)
        if talk[k_small] >= min_s:
            break
        others = [k for k in cents if k != k_small]
        k_to = max(others, key=lambda k: float(cents[k] @ cents[k_small]))
        w_s, w_t = talk[k_small], talk[k_to]
        c = cents[k_to] * w_t + cents[k_small] * w_s
        cents[k_to] = c / (np.linalg.norm(c) + 1e-9)
        del cents[k_small]
        turns = [(a, b, k_to if k == k_small else k) for a, b, k in turns]
        merged_log.append({"from": k_small, "into": k_to, "seconds": round(w_s, 1)})
    return turns, cents, merged_log


def _talk_seconds(turns) -> dict[int, float]:
    talk: dict[int, float] = {}
    for a, b, k in turns:
        talk[k] = talk.get(k, 0.0) + (b - a)
    return talk


def _join_to_count(turns, cents, count: int) -> tuple[list, dict, list]:
    """Join voices until ``count`` speakers are left (Ward's criterion).

    The pair joined next has the smallest ``wa * wb / (wa + wb) * (1 - cos)``
    with ``w`` = talk time. A short odd noise is therefore cheap to join, and
    two people who both talk a lot stay apart.
    """
    cents, w = dict(cents), _talk_seconds(turns)
    log = []
    while len(cents) > count:
        ks = sorted(cents)
        C = np.stack([cents[k] for k in ks])
        t = np.array([w[k] for k in ks])
        cost = t[:, None] * t[None] / (t[:, None] + t[None]) * (1 - C @ C.T)
        cost[np.tril_indices(len(ks))] = np.inf
        i, j = np.unravel_index(int(np.argmin(cost)), cost.shape)
        k_to, k_from = (ks[i], ks[j]) if t[i] >= t[j] else (ks[j], ks[i])
        c = cents[k_to] * w[k_to] + cents[k_from] * w[k_from]
        cents[k_to] = c / (np.linalg.norm(c) + 1e-9)
        log.append({"from": k_from, "into": k_to, "seconds": round(w[k_from], 1)})
        w[k_to] += w.pop(k_from)
        del cents[k_from]
    into = {k: _final(k, log) for k in {k for _, _, k in turns}}
    return [(a, b, into[k]) for a, b, k in turns], cents, log


def _final(k: int, merged_log: list[dict]) -> int:
    """Follow a merge chain (a -> b, later b -> c) to the surviving cluster."""
    for m in merged_log:
        if m["from"] == k:
            k = m["into"]
    return k


def diarize(
    audio: AudioInput,
    num_speakers: Optional[int] = None,
    segments: Optional[Sequence[Any]] = None,
    top_k: int = 3,
    labels: Union[str, Sequence[str]] = "ja",
    low_confidence: float = 0.6,
    temperature: float = 0.1,
    min_speaker_seconds: Optional[float] = None,
    engine: Optional[DiarizationEngine] = None,
    progress: Optional[Callable[[float], None]] = None,
) -> Diarization:
    """Identify who speaks when, with a top-k posterior per segment.

    Parameters
    ----------
    audio : str, Path or numpy.ndarray
        Audio file or 16 kHz mono float32 samples. Processed locally.
    num_speakers : int, optional
        Known number of speakers (recommended). Somebody who speaks only for
        about a minute or less in a long meeting may still be put to another
        speaker.
    segments : sequence, optional
        Units to label — :class:`Segment` objects, ``{"start","end"}``
        dicts or ``(start, end)`` tuples, typically ``transcript.segments``.
        Without it, the diarization turns themselves are labelled.
    top_k : int
        Posterior entries kept per unit (default 3).
    labels : "ja", "en", format string or list of str
        Display labels, assigned in order of first appearance.
    low_confidence : float
        Top-1 posterior below this flags ``low_confidence``.
    temperature : float
        Softmax temperature over cosine similarities (smaller = sharper).
    min_speaker_seconds : float, optional
        Fold speakers with less talk time into the nearest one. Default
        when ``num_speakers`` is None: min(20 s, 5 % of all speech);
        disabled when ``num_speakers`` is given.
    engine : DiarizationEngine, optional
        Backend; default :class:`SherpaOnnxEngine` (``[diarize]`` extra).
    progress : callable, optional
        Called with the completed fraction (0..1): segmentation/clustering
        reports up to 0.7 (when the engine accepts ``progress=``), segment
        labelling the rest.

    Returns
    -------
    Diarization
        ``labels`` (one per unit, input order), ``turns``, ``speakers``,
        ``summary``.
    """
    if top_k < 1:
        raise ValueError("top_k must be >= 1")
    if num_speakers is not None and num_speakers < 1:
        raise ValueError("num_speakers must be >= 1")
    t0 = time.time()
    x = load_audio(audio)
    total = x.size / SAMPLE_RATE
    if engine is None:
        from ._sherpa import SherpaOnnxEngine

        engine = SherpaOnnxEngine()

    report = progress or (lambda _f: None)
    kw = {}
    if progress and "progress" in inspect.signature(engine.diarize).parameters:
        kw["progress"] = lambda f: report(0.7 * f)


    def run(count):
        found = [(float(a), float(b), int(k)) for a, b, k in engine.diarize(x, count, **kw)]
        return [t for t in found if t[1] > t[0]]

    turns = run(None)
    if num_speakers and turns and len({k for _, _, k in turns}) < num_speakers:
        turns = run(num_speakers)  # too few voices found: let the engine split
    report(0.7)
    if not turns:
        return Diarization(labels=[], turns=[], speakers=[],
                           summary={"audio_seconds": round(total, 1), "n_turns": 0,
                                    "issues": ["no speech found"]})  # fmt: skip

    cents = _centroids(engine, x, turns)
    if min_speaker_seconds is None:
        # Absolute cap for long meetings, relative for short clips so a
        # 1-minute recording is not folded into one speaker.
        speech = sum(b - a for a, b, _ in turns)
        min_speaker_seconds = (
            round(min(DEFAULT_MIN_SPEAKER_S, MIN_SPEAKER_SHARE * speech), 1)
            if num_speakers is None
            else 0.0
        )
    joined_log: list[dict] = []
    if num_speakers:
        turns, cents, joined_log = _join_to_count(turns, cents, num_speakers)
    turns, cents, merged_log = _merge_small_speakers(turns, cents, min_speaker_seconds)

    order: list[int] = []
    for _, _, k in sorted(turns):
        if k not in order:
            order.append(k)
    names = speaker_labels(len(order), labels)
    name_of = dict(zip(order, names))
    C = np.stack([cents[k] for k in order])

    units = [(float(s.start), float(s.end)) if isinstance(s, Segment)
             else (float(s["start"]), float(s["end"])) if isinstance(s, dict)
             else (float(s[0]), float(s[1])) for s in segments] if segments is not None \
        else [(a, b) for a, b, _ in turns]  # fmt: skip

    out: list[SpeakerTurn] = []
    n_low = n_agree = n_no_speech = 0
    for i_unit, (a, b) in enumerate(units):
        report(0.7 + 0.3 * i_unit / max(len(units), 1))
        spans = _speech_spans(a, b, turns)
        overlap: dict[int, float] = {}
        for t_a, t_b, k in turns:
            ov = min(b, t_b) - max(a, t_a)
            if ov > 0:
                overlap[k] = overlap.get(k, 0.0) + ov
        if spans:
            e = _embed_intervals(engine, x, spans)
            ua, ub = spans[0][0], spans[-1][1]
        else:
            n_no_speech += 1
            e = _embed_intervals(engine, x, [(a, b)])
            ua, ub = a, b
        cos = C @ e
        p = np.exp((cos - cos.max()) / temperature)
        p /= p.sum()
        idx = np.argsort(-p)[:top_k]
        post = [(names[i], round(float(p[i]), 3)) for i in idx]
        hard = name_of[max(overlap, key=overlap.get)] if overlap else None
        low = post[0][1] < low_confidence
        n_low += low
        n_agree += hard == post[0][0]
        out.append(SpeakerTurn(start=round(ua, 3), end=round(ub, 3), speaker=post[0][0],
                               posterior=post, low_confidence=low,
                               overlap_speaker=hard))  # fmt: skip

    named_turns = [(round(a, 3), round(b, 3), name_of[k]) for a, b, k in turns]
    talk: dict[str, float] = {}
    for a, b, k in named_turns:
        talk[k] = talk.get(k, 0.0) + (b - a)
    summary = {
        "engine": getattr(engine, "name", type(engine).__name__),
        "audio_seconds": round(total, 1),
        "num_speakers_requested": num_speakers,
        "num_speakers_found": len(names),
        "speaker_talk_seconds": {k: round(talk.get(k, 0.0), 1) for k in names},
        "merged_small_speakers": [
            {"seconds": m["seconds"], "into": name_of[_final(m["into"], merged_log)]}
            for m in merged_log
        ],
        "n_voices_joined": len(joined_log),
        "min_speaker_seconds": min_speaker_seconds,
        "source": "segments" if segments is not None else "turns",
        "n_turns": len(named_turns),
        "n_units": len(out),
        "n_low_confidence": n_low,
        "n_no_speech_overlap": n_no_speech,
        "top1_agrees_with_overlap": round(n_agree / max(len(out), 1), 3),
        "low_confidence_threshold": low_confidence,
        "posterior": f"softmax(cosine(unit embedding, speaker centroid) / {temperature}); "
        "relative score, not a calibrated probability",
        "wall_seconds": round(time.time() - t0, 1),
    }
    speech = sum(talk.values())
    small = [k for k in names if talk.get(k, 0.0) < MIN_SPEAKER_SHARE * speech]
    if small:
        summary["issues"] = [
            f"{k} has only {talk.get(k, 0.0):.0f} s of {speech:.0f} s speech; "
            "check that it is a person of its own" for k in small
        ]  # fmt: skip
    report(1.0)
    return Diarization(labels=out, turns=named_turns, speakers=names, summary=summary)


# EOF
