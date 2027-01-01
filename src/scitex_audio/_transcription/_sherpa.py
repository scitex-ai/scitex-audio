#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_sherpa.py

"""Offline speaker-diarization engine on sherpa-onnx (``scitex-audio[diarize]``).

Segmentation: pyannote ``segmentation-3.0`` exported to ONNX.
Embeddings:   3D-Speaker ERes2Net-base (16 kHz).
Clustering:   sherpa-onnx fast agglomerative clustering.

Runs on CPU, needs no Hugging Face token, and sends no audio anywhere. The
two model files (~45 MB) are fetched once from the sherpa-onnx GitHub
releases into ``~/.scitex/audio/runtime/models/diarization/`` (or
``$SCITEX_AUDIO_DIARIZATION_MODEL_DIR``) and reused. Validated on a
74-minute, 4-speaker Japanese meeting (2026-12-16, ~25 min on 7 busy cores).

Any object with the same two methods can replace :class:`SherpaOnnxEngine`
in :func:`scitex_audio.diarize` via ``engine=``.
"""

from __future__ import annotations

import os
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .._state_paths import audio_runtime_dir
from ._quiet_runtime import no_usage_events

__all__ = [
    "SherpaOnnxEngine",
    "diarization_model_dir",
    "ensure_diarization_models",
    "DIARIZATION_MODELS",
]

_REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download"

#: name -> (relative path inside the model dir, download URL, is tar.bz2)
DIARIZATION_MODELS: dict[str, tuple[str, str, bool]] = {
    "segmentation": (
        "sherpa-onnx-pyannote-segmentation-3-0/model.onnx",
        f"{_REL}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
        True,
    ),
    "embedding": (
        "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
        # "recongition" is the upstream release tag's spelling.
        f"{_REL}/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
        False,
    ),
}


def diarization_model_dir() -> Path:
    """``$SCITEX_AUDIO_DIARIZATION_MODEL_DIR`` or the runtime model cache."""
    env = os.environ.get("SCITEX_AUDIO_DIARIZATION_MODEL_DIR")
    if env:
        return Path(env).expanduser()
    return audio_runtime_dir() / "models" / "diarization"


def _download(url: str, dest: Path, is_tar: bool) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp_file = Path(tmp) / "download"
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp_file, "wb") as f:
            shutil.copyfileobj(r, f)
        if is_tar:
            root = diarization_model_dir().resolve()
            with tarfile.open(tmp_file, "r:bz2") as tar:
                for m in tar.getmembers():
                    target = (root / m.name).resolve()
                    if root not in target.parents and target != root:
                        raise RuntimeError(f"unsafe path in archive: {m.name}")
                try:
                    tar.extractall(root, filter="data")
                except TypeError:  # Python without PEP 706 extraction filters
                    tar.extractall(root)  # noqa: S202 - members checked above
        else:
            tmp_file.replace(dest)


def ensure_diarization_models(download: bool = True) -> dict[str, Path]:
    """Return paths of the segmentation and embedding models.

    Parameters
    ----------
    download : bool
        Fetch missing files from the sherpa-onnx GitHub releases. With
        False a missing file raises FileNotFoundError naming the URL, for
        air-gapped hosts (copy the files into :func:`diarization_model_dir`).
    """
    root = diarization_model_dir()
    paths = {}
    for name, (rel, url, is_tar) in DIARIZATION_MODELS.items():
        p = root / rel
        if not p.is_file():
            if not download:
                raise FileNotFoundError(
                    f"{name} model missing: {p}. Download {url} into {root} "
                    "(extract .tar.bz2) or call with download=True."
                )
            _download(url, p, is_tar)
            if not p.is_file():
                raise RuntimeError(f"download of {url} did not produce {p}")
        paths[name] = p
    return paths


class SherpaOnnxEngine:
    """pyannote-seg-3.0 + ERes2Net diarization through sherpa-onnx.

    Parameters
    ----------
    segmentation_model, embedding_model : str or Path, optional
        Explicit model files; default to :func:`ensure_diarization_models`.
    num_threads : int
        ONNX Runtime threads (default: half the CPUs, at least 1).
    cluster_threshold : float
        Clustering distance threshold used when the number of speakers is
        unknown (sherpa-onnx default 0.5; lower -> more speakers).
    min_duration_on, min_duration_off : float
        Drop speech shorter than / bridge gaps shorter than (seconds).
    download : bool
        Allow fetching missing models.
    """

    sample_rate = 16000

    def __init__(
        self,
        segmentation_model: Optional[str | Path] = None,
        embedding_model: Optional[str | Path] = None,
        num_threads: Optional[int] = None,
        cluster_threshold: float = 0.5,
        min_duration_on: float = 0.3,
        min_duration_off: float = 0.5,
        download: bool = True,
    ):
        no_usage_events()
        try:
            import sherpa_onnx
        except ImportError as e:
            raise ImportError(
                "sherpa-onnx is not installed. "
                "Install with: pip install 'scitex-audio[diarize]'"
            ) from e
        self._so = sherpa_onnx
        if segmentation_model is None or embedding_model is None:
            found = ensure_diarization_models(download=download)
            segmentation_model = segmentation_model or found["segmentation"]
            embedding_model = embedding_model or found["embedding"]
        self.segmentation_model = str(segmentation_model)
        self.embedding_model = str(embedding_model)
        self.num_threads = num_threads or max(1, (os.cpu_count() or 2) // 2)
        self.cluster_threshold = cluster_threshold
        self.min_duration_on = min_duration_on
        self.min_duration_off = min_duration_off
        self._extractor = None

    @property
    def name(self) -> str:
        return (
            "sherpa-onnx: pyannote/segmentation-3.0 (onnx) + "
            f"{Path(self.embedding_model).stem}"
        )

    def diarize(
        self,
        samples: np.ndarray,
        num_speakers: Optional[int] = None,
        progress: Optional[Callable[[float], None]] = None,
    ) -> list[tuple[float, float, int]]:
        """Return hard turns ``(start, end, cluster_id)`` sorted by start.

        ``progress`` receives the fraction of segmentation chunks processed.
        """
        so = self._so
        cfg = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=self.segmentation_model
                ),
                num_threads=self.num_threads,
            ),
            embedding=so.SpeakerEmbeddingExtractorConfig(
                model=self.embedding_model, num_threads=self.num_threads
            ),
            clustering=so.FastClusteringConfig(
                num_clusters=num_speakers if num_speakers else -1,
                threshold=self.cluster_threshold,
            ),
            min_duration_on=self.min_duration_on,
            min_duration_off=self.min_duration_off,
        )
        if not cfg.validate():
            raise RuntimeError(f"invalid sherpa-onnx diarization config: {cfg}")
        sd = so.OfflineSpeakerDiarization(cfg)
        samples = np.ascontiguousarray(samples, dtype=np.float32)
        if progress is None:
            result = sd.process(samples)
        else:

            def _cb(done: int, total: int) -> int:
                progress(done / max(total, 1))
                return 0  # non-zero would abort

            result = sd.process(samples, callback=_cb)
        return [
            (float(r.start), float(r.end), int(r.speaker))
            for r in result.sort_by_start_time()
        ]

    def embed(self, samples: np.ndarray) -> np.ndarray:
        """Return the L2-normalised speaker embedding of ``samples``."""
        so = self._so
        if self._extractor is None:
            self._extractor = so.SpeakerEmbeddingExtractor(
                so.SpeakerEmbeddingExtractorConfig(
                    model=self.embedding_model, num_threads=self.num_threads
                )
            )
        stream = self._extractor.create_stream()
        stream.accept_waveform(self.sample_rate, np.ascontiguousarray(samples, np.float32))
        stream.input_finished()
        e = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        return e / (np.linalg.norm(e) + 1e-9)


# EOF
