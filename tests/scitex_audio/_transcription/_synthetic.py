"""Synthetic audio and a small, real (non-mock) diarization engine for tests.

Each "speaker" is a pure tone at its own frequency. ``ToneEngine`` really
computes things from the samples: turns from frame energy + dominant FFT
bin, embeddings from a coarse band-energy spectrum. That exercises the
whole ``diarize`` pipeline (centroids, small-speaker merge, speech-only
embedding, posteriors) without model downloads or network.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SR = 16000
FREQS = {0: 220.0, 1: 660.0, 2: 1320.0}


def make_audio(schedule: list[tuple[float, float, int | None]], seed: int = 0) -> np.ndarray:
    """Render ``(start, end, speaker)`` spans; speaker None = near-silence."""
    total = max(b for _, b, _ in schedule)
    x = np.zeros(int(total * SR), dtype=np.float32)
    rng = np.random.default_rng(seed)
    x += rng.normal(0, 1e-4, x.size).astype(np.float32)
    for a, b, k in schedule:
        if k is None:
            continue
        t = np.arange(int(a * SR), int(b * SR)) / SR
        x[int(a * SR) : int(a * SR) + t.size] += 0.5 * np.sin(2 * np.pi * FREQS[k] * t)
    return x


class ToneEngine:
    """Energy/FFT diarization over 0.25 s frames; band-energy embeddings."""

    name = "tone-engine"
    frame = 0.25

    def __init__(self):
        self.embed_calls = 0

    def _dominant(self, seg: np.ndarray) -> float:
        spec = np.abs(np.fft.rfft(seg))
        return float(np.fft.rfftfreq(seg.size, 1 / SR)[int(np.argmax(spec))])

    def diarize(self, samples, num_speakers=None):
        n = int(self.frame * SR)
        labs = []
        for i in range(0, samples.size - n + 1, n):
            seg = samples[i : i + n]
            if np.sqrt(np.mean(seg**2)) < 1e-2:
                labs.append(None)
            else:
                f = self._dominant(seg)
                labs.append(min(FREQS, key=lambda k: abs(FREQS[k] - f)))
        turns, start = [], None
        for i, k in enumerate(labs + [None]):
            prev = labs[i - 1] if i else None
            if k != prev:
                if prev is not None:
                    turns.append((start * self.frame, i * self.frame, prev))
                start = i
        return turns

    def embed(self, samples):
        self.embed_calls += 1
        spec = np.abs(np.fft.rfft(samples, n=8192))
        bands = np.array([b.sum() for b in np.array_split(spec[:1024], 32)])
        e = bands + 1e-3 * bands.max()
        return e / np.linalg.norm(e)


@dataclass
class FakeSeg:
    start: float
    end: float
    text: str


@dataclass
class FakeInfo:
    language: str


class RecordingWhisper:
    """Stands in for ``faster_whisper.WhisperModel``: returns fixed segments
    and records the keyword arguments it was called with."""

    def __init__(self, texts: list[str], step: float = 2.0, language: str = "ja"):
        self.texts, self.step, self.language = texts, step, language
        self.calls: list[dict] = []

    def transcribe(self, samples, **kw):
        self.calls.append({"n_samples": int(np.asarray(samples).size), **kw})
        segs = (
            FakeSeg(i * self.step, (i + 1) * self.step, f" {t} ")
            for i, t in enumerate(self.texts)
        )
        return segs, FakeInfo(kw.get("language") or self.language)
