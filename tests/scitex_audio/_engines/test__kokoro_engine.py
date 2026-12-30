#!/usr/bin/env python3
"""Tests for scitex_audio._engines._kokoro_engine.

No mocks. What needs no model runs everywhere. The rest speaks with the real model and is
skipped, with the reason, where SCITEX_AUDIO_KOKORO_MODEL_DIR or the packages of the extra
``kokoro`` are missing.
"""

import contextlib
import os

import pytest

from scitex_audio import (
    KokoroTTS,
    ReadingInDoubtError,
    available_backends,
    generate_bytes,
    get_tts,
    speak,
)
from scitex_audio._engines._kokoro_engine import (
    ENV_MODEL_DIR,
    MODEL,
    VOCAB,
    VOICES,
    _morae,
    _pieces,
    model_dir,
)

SENTENCE = "今日は 2 日分のデータを 6 件読みました。"


@pytest.fixture
def folder_variable():
    """The variable, put back afterwards."""
    before = os.environ.get(ENV_MODEL_DIR)
    yield ENV_MODEL_DIR
    os.environ.pop(ENV_MODEL_DIR, None)
    if before is not None:
        os.environ[ENV_MODEL_DIR] = before


@pytest.fixture
def no_folder(folder_variable):
    os.environ.pop(folder_variable, None)


@pytest.fixture
def ready():
    pytest.importorskip("onnxruntime", reason="needs scitex-audio[kokoro]")
    if not KokoroTTS.is_ready():
        pytest.skip(
            f"needs {ENV_MODEL_DIR} (a folder with {MODEL} and {VOICES}) "
            "and scitex-audio[kokoro]"
        )


class TestModelFolder:
    def test_no_folder_names_the_variable(self, no_folder):
        # Arrange
        # Act
        # Assert
        with pytest.raises(FileNotFoundError, match=ENV_MODEL_DIR):
            model_dir()

    def test_an_empty_folder_names_the_missing_files(self, tmp_path):
        # Arrange
        # Act
        # Assert
        with pytest.raises(FileNotFoundError, match=f"{MODEL} and {VOICES} not found"):
            model_dir(str(tmp_path))

    def test_the_variable_gives_the_folder(self, tmp_path, folder_variable):
        # Arrange
        for name in (MODEL, VOICES):
            (tmp_path / name).write_bytes(b"")
        os.environ[folder_variable] = str(tmp_path)
        # Act
        folder = model_dir()
        # Assert
        assert folder == tmp_path

    def test_without_a_folder_it_is_not_listed(self, no_folder):
        # Arrange
        # Act
        backends = available_backends()
        # Assert
        assert "kokoro" not in backends


class TestSpeakNeverFallsBack:
    @pytest.mark.parametrize("fallback", [None, True, False])
    def test_a_missing_model_is_an_error(self, no_folder, fallback):
        # Arrange
        # Act
        # Assert
        with pytest.raises(FileNotFoundError, match=ENV_MODEL_DIR):
            speak(SENTENCE, backend="kokoro", play=False, fallback=fallback)

    def test_the_relay_is_refused(self):
        # Arrange
        # Act
        # Assert
        with pytest.raises(ValueError, match="this machine"):
            speak(SENTENCE, backend="kokoro", mode="remote")

    def test_get_tts_needs_no_other_backend(self):
        # Arrange
        # Act
        tts = get_tts("kokoro", readings={"数": "カズ"})
        # Assert
        assert (tts.name, tts.readings) == ("kokoro", {"数": "カズ"})


class TestParts:
    def test_the_model_knows_114_symbols(self):
        # Arrange
        # Act
        count = len(set(VOCAB.values()))
        # Assert
        assert count == 114

    @pytest.mark.parametrize("symbol, number", [("a", 43), ("ɕ", 77), ("ː", 158)])
    def test_a_symbol_has_its_number(self, symbol, number):
        # Arrange
        # Act
        result = VOCAB[symbol]
        # Assert
        assert result == number

    def test_a_small_kana_is_no_beat(self):
        # Arrange
        # Act
        beats = _morae("キョウハ、サッカー")
        # Assert
        assert beats == 7

    def test_a_short_text_stays_in_one_piece(self):
        # Arrange
        text = "はい。いいえ。"
        # Act
        pieces = _pieces(text, len)
        # Assert
        assert pieces == [text]

    def test_a_long_text_is_divided_between_sentences(self):
        # Arrange
        sentence = "あ" * 299 + "。"
        # Act
        pieces = _pieces(sentence * 2, len)
        # Assert
        assert pieces == [sentence, sentence]


class TestRealVoice:
    def test_a_sentence_becomes_a_recording_with_a_voice(self, ready, tmp_path):
        # Arrange
        soundfile = pytest.importorskip("soundfile")
        path = tmp_path / "speech.wav"
        # Act
        speak(SENTENCE, backend="kokoro", play=False, output_path=str(path))
        # Assert
        samples, rate = soundfile.read(path)
        assert rate == 24_000 and abs(samples).max() > 0.05

    def test_the_pace_comes_near_the_one_asked_for(self, ready, tmp_path):
        # Arrange
        numpy = pytest.importorskip("numpy")
        soundfile = pytest.importorskip("soundfile")
        path = tmp_path / "speech.wav"
        # Act
        text = "公開データは、全部で 110 件あります。"
        KokoroTTS(pace=430).synthesize(text, str(path))
        # Assert
        samples, rate = soundfile.read(path)
        loud = numpy.flatnonzero(abs(samples) > 0.01)
        morae = _morae("コオカイデエタワゼンブデヒャクジュッケンアリマス")
        assert 60 * morae * rate / (loud[-1] - loud[0]) == pytest.approx(430, rel=0.05)

    def test_a_reading_in_doubt_names_the_word(self, ready):
        # Arrange
        # Act
        # Assert
        with pytest.raises(ReadingInDoubtError, match="「B」"):
            speak("これは B 案です。", backend="kokoro", play=False, fallback=True)

    def test_nothing_is_written_while_a_reading_is_in_doubt(self, ready, tmp_path):
        # Arrange
        path = tmp_path / "speech.wav"
        # Act
        with contextlib.suppress(ReadingInDoubtError):
            speak(
                "これは B 案です。", backend="kokoro", play=False, output_path=str(path)
            )
        # Assert
        assert not path.exists()

    def test_bytes_are_mp3(self, ready):
        # Arrange
        # Act
        data = generate_bytes("これは B 案です。", "kokoro", readings={"B": "ビー"})
        # Assert
        assert data[:3] == b"ID3" or data[0] == 0xFF

    def test_an_unknown_voice_names_the_japanese_ones(self, ready):
        # Arrange
        # Act
        # Assert
        with pytest.raises(ValueError, match="jf_alpha"):
            generate_bytes(SENTENCE, "kokoro", voice="nobody")

    def test_the_voices_are_japanese(self, ready):
        # Arrange
        # Act
        names = [v["name"] for v in KokoroTTS().get_voices()]
        # Assert
        assert "jf_alpha" in names and all(n.startswith("j") for n in names)


if __name__ == "__main__":
    pytest.main([os.path.abspath(__file__)])

# EOF
