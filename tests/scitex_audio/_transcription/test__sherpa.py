"""sherpa-onnx engine: model location, offline behaviour, opt-in real run."""

import os

import pytest

from scitex_audio._transcription._sherpa import (
    DIARIZATION_MODELS,
    diarization_model_dir,
    ensure_diarization_models,
)

ENV = "SCITEX_AUDIO_DIARIZATION_MODEL_DIR"


@pytest.fixture
def model_dir(tmp_path):
    previous = os.environ.get(ENV)
    os.environ[ENV] = str(tmp_path)
    yield tmp_path
    if previous is None:
        os.environ.pop(ENV, None)
    else:
        os.environ[ENV] = previous


def test_model_dir_env_override(model_dir):
    # Arrange
    # Act
    # Assert
    assert diarization_model_dir() == model_dir


def test_missing_models_without_download_name_the_url(model_dir):
    # Arrange
    url = DIARIZATION_MODELS["segmentation"][1]
    # Act
    # Assert
    with pytest.raises(FileNotFoundError, match=url):
        ensure_diarization_models(download=False)


def test_present_models_are_found_without_network(model_dir):
    # Arrange: placeholder files at the expected locations (never loaded)
    for rel, _, _ in DIARIZATION_MODELS.values():
        (model_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (model_dir / rel).write_bytes(b"")
    # Act
    paths = ensure_diarization_models(download=False)
    # Assert
    assert paths["embedding"] == model_dir / DIARIZATION_MODELS["embedding"][0]


def _real_models_available():
    try:
        import sherpa_onnx  # noqa: F401

        ensure_diarization_models(download=False)
        return True
    except (ImportError, FileNotFoundError):
        return False


@pytest.mark.skipif(not _real_models_available(), reason="sherpa-onnx models not cached")
def test_real_engine_embeds_and_diarizes_a_tone_pair():
    # Arrange: real models from the local cache; synthetic, non-speech audio
    import numpy as np

    from scitex_audio._transcription._sherpa import SherpaOnnxEngine

    from ._synthetic import make_audio

    engine = SherpaOnnxEngine(download=False)
    audio = make_audio([(0, 3, 0), (3, 6, 1)])
    # Act
    emb = engine.embed(audio[:16000])
    turns = engine.diarize(audio, num_speakers=2)
    # Assert
    assert (abs(float(np.linalg.norm(emb)) - 1) < 1e-3, isinstance(turns, list)) == (True, True)
