#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_transcribe.py

"""Local speech-to-text returning a :class:`Transcript` with a quality report.

Backends
--------
faster-whisper (default, ``pip install scitex-audio[stt]``)
    CTranslate2 Whisper. Decode settings default to what transcribed a
    74-minute Japanese meeting in 120 s on a GTX 1070 without looping
    (2026-12-16): ``large-v3-turbo``, int8, beam 5, Silero VAD with 500 ms
    minimum silence, ``condition_on_previous_text=False``, temperature
    fallback ``(0, 0.2, 0.4)``, compression-ratio threshold 2.2,
    no-speech threshold 0.6.
whisper.cpp
    The existing ``whisper-cli`` path (:func:`scitex_audio.transcribe`),
    wrapped so it gets the same Transcript + loop guard.

Nothing is uploaded: audio is decoded locally and models run locally
(faster-whisper downloads model weights from Hugging Face once, no token).
"""

from __future__ import annotations

import time
from typing import Any, Callable, Optional, Sequence

import numpy as np
import scitex_logging as slogging

from ._audio import SAMPLE_RATE, AudioInput, load_audio
from ._models import Segment, Transcript
from ._quality import assess_quality, check_quality
from ._quiet_runtime import no_usage_events

__all__ = [
    "transcribe_audio",
    "DEFAULT_FW_MODEL",
    "FASTER_WHISPER_OPTIONS",
    "resolve_device",
]


DEFAULT_FW_MODEL = "large-v3-turbo"

#: Decode options passed to ``WhisperModel.transcribe``; override any key via
#: ``transcribe_audio(..., decode_options={...})``.
FASTER_WHISPER_OPTIONS: dict[str, Any] = {
    "beam_size": 5,
    "condition_on_previous_text": False,
    "temperature": [0.0, 0.2, 0.4],
    "compression_ratio_threshold": 2.2,
    "no_speech_threshold": 0.6,
    "vad_parameters": {"min_silence_duration_ms": 500},
}

logger = slogging.getLogger(__name__)

_MODEL_CACHE: dict[tuple, Any] = {}


def resolve_device(device: str = "auto") -> str:
    """Map ``auto`` to ``cuda`` when CTranslate2 sees a GPU, else ``cpu``."""
    if device != "auto":
        return device
    try:
        import ctranslate2

        return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:  # ctranslate2 absent or CUDA runtime broken
        return "cpu"


def _open_model(
    whisper_model: Any,
    model: str,
    device: str,
    compute_type: str,
    *,
    local_files_only: bool = False,
) -> Any:
    """The model from this machine; the model host is asked only when it is not here.

    faster-whisper asks the host on every start, also for a model it has. No
    audio goes there, but who works with confidential recordings needs no
    connection at all once the model is stored.
    """
    try:
        return whisper_model(
            model, device=device, compute_type=compute_type, local_files_only=True
        )
    except (FileNotFoundError, ValueError) as error:
        if local_files_only:
            if not isinstance(error, FileNotFoundError):
                raise
            raise FileNotFoundError(
                f"Speech recognition model {model!r} is unavailable locally. "
                "Pre-place the model or pass its local folder with the model argument."
            ) from error
        logger.warning("Model %s is not on this machine: downloading it once", model)
        return whisper_model(model, device=device, compute_type=compute_type)


def _load_faster_whisper(
    model: str, device: str, compute_type: str, *, local_files_only: bool = False
) -> Any:
    key = (model, device, compute_type)
    if key not in _MODEL_CACHE:
        no_usage_events()
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise ImportError(
                "faster-whisper is not installed. "
                "Install with: pip install 'scitex-audio[stt]'"
            ) from e
        _MODEL_CACHE[key] = _open_model(
            WhisperModel, model, device, compute_type, local_files_only=local_files_only
        )
    return _MODEL_CACHE[key]


def _run_faster_whisper(
    samples: np.ndarray,
    model: Any,
    language: Optional[str],
    vad: bool,
    decode_options: dict[str, Any],
    progress: Optional[Callable[[float], None]] = None,
    offset: float = 0.0,
    on_segment: Optional[Callable[[Segment], None]] = None,
) -> tuple[list[Segment], Optional[str]]:
    opts = {**FASTER_WHISPER_OPTIONS, **decode_options}
    if not vad:
        opts.pop("vad_parameters", None)
    duration = samples.size / SAMPLE_RATE
    clip = samples[int(offset * SAMPLE_RATE) :] if offset > 0 else samples
    seg_iter, info = model.transcribe(clip, language=language, vad_filter=vad, **opts)
    segments = []
    for s in seg_iter:  # faster-whisper decodes lazily, segment by segment
        seg = Segment(start=float(s.start) + offset, end=float(s.end) + offset,
                      text=s.text.strip())  # fmt: skip
        segments.append(seg)
        if on_segment:
            on_segment(seg)
        if progress and duration > 0:
            progress(min(1.0, seg.end / duration))
    return segments, getattr(info, "language", language)


def _hms_to_seconds(ts: str) -> float:
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _run_whisper_cpp(
    audio: AudioInput,
    language: Optional[str],
    model: str,
    timeout: Optional[float],
) -> tuple[list[Segment], Optional[str]]:
    if isinstance(audio, np.ndarray):
        raise TypeError("the whisper.cpp backend needs a file path, not an array")
    from .._stt import transcribe as whisper_cpp_transcribe

    result = whisper_cpp_transcribe(
        str(audio), language=language, model=model, timeout=timeout
    )
    if not result.get("success"):
        raise RuntimeError(result.get("error", "whisper.cpp transcription failed"))
    segments = [
        Segment(
            start=_hms_to_seconds(s["start"]),
            end=_hms_to_seconds(s["end"]),
            text=s["text"],
        )
        for s in result["segments"]
    ]
    return segments, language


def transcribe_audio(
    audio: AudioInput,
    language: Optional[str] = None,
    model: Any = DEFAULT_FW_MODEL,
    device: str = "auto",
    compute_type: str = "int8",
    vad: bool = True,
    backend: str = "faster-whisper",
    on_loop: str = "raise",
    timeout: Optional[float] = None,
    decode_options: Optional[dict[str, Any]] = None,
    quality_thresholds: Optional[dict[str, float]] = None,
    progress: Optional[Callable[[float], None]] = None,
    on_segment: Optional[Callable[[Segment], None]] = None,
    resume_segments: Optional[Sequence[Segment]] = None,
    local_files_only: bool = False,
) -> Transcript:
    """Transcribe speech locally and score the result for hallucination loops.

    Parameters
    ----------
    audio : str, Path or numpy.ndarray
        Audio file (any ffmpeg format) or 16 kHz mono float32 samples.
    language : str, optional
        ISO code such as ``"ja"``; None lets Whisper detect it.
    model : str or object
        faster-whisper model name / path (default ``large-v3-turbo``), or an
        already-built object exposing ``transcribe(samples, **kw) ->
        (segments, info)`` (e.g. a ``WhisperModel`` you reuse). For the
        whisper.cpp backend, a GGML model name such as ``"small"``.
    device : {"auto", "cuda", "cpu"}
        faster-whisper device; ``auto`` picks CUDA when available.
    compute_type : str
        CTranslate2 compute type (``int8`` works on Pascal GPUs and CPUs).
    vad : bool
        Silero VAD filter (faster-whisper). Strongly reduces loops on long
        silences.
    backend : {"faster-whisper", "whisper.cpp"}
    on_loop : {"raise", "warn", "ignore"}
        What to do when the loop guard fires; ``raise`` raises
        :class:`TranscriptQualityError` carrying the transcript.
    timeout : float, optional
        whisper.cpp only: seconds before ``whisper-cli`` is killed.
    decode_options : dict, optional
        Overrides for :data:`FASTER_WHISPER_OPTIONS`.
    quality_thresholds : dict, optional
        Overrides for :data:`LOOP_THRESHOLDS`.
    progress : callable, optional
        Called with the fraction of audio transcribed (0..1) as segments
        are decoded (faster-whisper only).
    on_segment : callable, optional
        Called with every newly decoded :class:`Segment` (faster-whisper
        only). Write segments as they arrive to checkpoint a long job.
    resume_segments : sequence of Segment, optional
        Segments already decoded by an interrupted run. Decoding restarts at
        the end of the last one, and they are kept at the front of the
        result (faster-whisper only). Pass ``language`` too, so the
        resumed part uses the same language.
    local_files_only : bool
        Require a local or cached faster-whisper model and skip downloads.

    Returns
    -------
    Transcript
        ``segments`` (start/end seconds, text), ``quality`` and ``meta``.
    """
    if backend not in ("faster-whisper", "whisper.cpp"):
        raise ValueError(f"unknown backend {backend!r}")
    t0 = time.time()
    meta: dict[str, Any] = {"backend": backend}

    if backend == "faster-whisper":
        samples = load_audio(audio)
        duration = samples.size / SAMPLE_RATE
        if isinstance(model, str):
            dev = resolve_device(device)
            model_obj = _load_faster_whisper(
                model, dev, compute_type, local_files_only=local_files_only
            )
            meta.update(model=model, device=dev, compute_type=compute_type)
        else:
            model_obj = model
            meta.update(model=type(model).__name__)
        opts = dict(decode_options or {})
        done = list(resume_segments or [])
        offset = done[-1].end if done else 0.0
        new, lang = _run_faster_whisper(
            samples, model_obj, language, vad, opts, progress, offset, on_segment
        )
        segments = done + new
        meta.update(vad=vad, decode_options={**FASTER_WHISPER_OPTIONS, **opts})
        if done:
            meta.update(resumed_at=round(offset, 3), resumed_segments=len(done))
    else:
        if not isinstance(model, str):
            raise TypeError("the whisper.cpp backend takes a GGML model name")
        if resume_segments:
            raise ValueError("resume is supported by the faster-whisper backend only")
        name = model
        segments, lang = _run_whisper_cpp(audio, language, name, timeout)
        duration = load_audio(audio).size / SAMPLE_RATE
        meta.update(model=name, timeout=timeout)

    meta["wall_seconds"] = round(time.time() - t0, 1)
    if language is None and lang:
        meta["language_detected"] = lang
    tr = Transcript(
        segments=segments,
        language=lang,
        duration=round(duration, 3),
        quality=assess_quality(
            [s.text for s in segments], duration, quality_thresholds
        ),
        meta=meta,
    )
    check_quality(tr, on_loop=on_loop)
    return tr


def segments_from(items: Sequence[Any]) -> list[Segment]:
    """Coerce dicts / Segments / (start, end[, text]) tuples to Segments."""
    out = []
    for it in items:
        if isinstance(it, Segment):
            out.append(it)
        elif isinstance(it, dict):
            out.append(
                Segment(float(it["start"]), float(it["end"]), it.get("text", ""))
            )
        else:
            out.append(
                Segment(float(it[0]), float(it[1]), it[2] if len(it) > 2 else "")
            )
    return out


# EOF
