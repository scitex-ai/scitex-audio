#!/usr/bin/env python3
"""Tests for scitex_audio._transcription._round_trip (no mocks: a hand-written recognizer is passed in)."""

import inspect
import os
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from scitex_audio import check_speech, compare_speech, speak


class _Recognizer:
    """Hears one fixed sentence; the seam ``transcribe_audio(model=...)`` takes objects."""

    def __init__(self, sentence):
        self.sentence = sentence
        self.languages = []

    def transcribe(self, samples, language=None, **options):
        self.languages.append(language)
        segment = SimpleNamespace(start=0.0, end=1.0, text=self.sentence)
        return [segment], SimpleNamespace(language=language or "en")


SILENCE = np.zeros(16000, dtype=np.float32)


class TestCompareSpeech:
    def test_same_words_are_ok_despite_punctuation_and_case(self):
        # Arrange
        # Act
        result = compare_speech("Hello, world!", "hello world")
        # Assert
        assert result["ok"] is True

    def test_other_word_is_not_ok(self):
        # Arrange
        # Act
        result = compare_speech("I read it", "I red it")
        # Assert
        assert result["ok"] is False

    def test_difference_names_expected_and_heard(self):
        # Arrange
        # Act
        [difference] = compare_speech("take ten", "take two")["differences"]
        # Assert
        assert (difference["expected"], difference["heard"]) == ("en", "wo")

    def test_nothing_heard_is_one_difference(self):
        # Arrange
        # Act
        result = compare_speech("hello", "")
        # Assert
        assert len(result["differences"]) == 1

    def test_given_reading_makes_homophones_equal(self):
        # Arrange
        reading = {"生体": "セイタイ", "生態": "セイタイ"}.get
        # Act
        result = compare_speech("生体", "生態", reading=reading)
        # Assert
        assert result["ok"] is True

    def test_japanese_homophones_are_ok_with_the_real_reading(self):
        # Arrange
        pytest.importorskip("pyopenjtalk")
        # Act
        result = compare_speech("生体データを使う。", "生態データを使う")
        # Assert
        assert result["ok"] is True

    def test_space_before_a_japanese_counter_is_no_difference(self):
        # Arrange
        pytest.importorskip("pyopenjtalk")
        # Act
        result = compare_speech(
            "条件の違う 6 つのデータを 1 行で", "条件の違う6つのデータを1行で"
        )
        # Assert
        assert result["differences"] == []

    def test_wrong_japanese_counter_is_found(self):
        # Arrange
        pytest.importorskip("pyopenjtalk")
        # Act
        result = compare_speech("公開データ 18 件", "公開データ重ワッケン")
        # Assert
        assert result["ok"] is False


class TestCheckSpeech:
    def test_reports_what_the_recognizer_heard(self):
        # Arrange
        recognizer = _Recognizer("hello word")
        # Act
        result = check_speech(SILENCE, "hello world", model=recognizer)
        # Assert
        assert result["heard"] == "hello word"

    def test_japanese_text_is_transcribed_as_japanese(self):
        # Arrange
        recognizer = _Recognizer("はい")
        # Act
        check_speech(SILENCE, "はい", model=recognizer, reading=str)
        # Assert
        assert recognizer.languages == ["ja"]

    def test_missing_speech_model_requires_local_assets(self, tmp_path):
        # Arrange
        pytest.importorskip("faster_whisper")
        program = """
import numpy as np
from scitex_audio import check_speech

try:
    check_speech(np.zeros(16000, dtype=np.float32), "Example", model="tiny", device="cpu")
except FileNotFoundError as error:
    assert "Pre-place the model" in str(error), str(error)
else:
    raise AssertionError("an empty model cache was accepted")
"""
        # Act
        result = subprocess.run(
            [sys.executable, "-c", program],
            env={
                **os.environ,
                "HF_HOME": str(tmp_path),
                "HF_HUB_CACHE": str(tmp_path),
                "HF_HUB_OFFLINE": "1",
            },
            capture_output=True,
            text=True,
            timeout=30,
        )
        # Assert
        assert (result.returncode, "downloading" in result.stderr.lower()) == (
            0,
            False,
        ), result.stderr


class TestSpeakRoundTrip:
    def test_is_off_by_default(self):
        # Arrange
        # Act
        default = inspect.signature(speak).parameters["round_trip"].default
        # Assert
        assert default is False

    def test_refuses_the_relay(self):
        # Arrange
        # Act
        # Assert
        with pytest.raises(ValueError, match="round_trip"):
            speak("hello", mode="remote", round_trip=True)


# EOF
