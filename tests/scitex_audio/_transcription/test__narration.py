"""Pronunciation tests use the installed offline dictionaries."""

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from scitex_audio import compare_narration
from scitex_audio._cli._main import audio


@pytest.fixture
def japanese_dictionary():
    pyopenjtalk = pytest.importorskip("pyopenjtalk")
    dictionary = Path(os.fsdecode(pyopenjtalk.OPEN_JTALK_DICT_DIR))
    if not (dictionary / "sys.dic").is_file():
        pytest.skip("A local Open JTalk dictionary is required")


def test_japanese_homophone_and_number_spelling_pass(japanese_dictionary):
    # Arrange
    heard = "箸を二本見た"
    # Act
    result = compare_narration(
        "橋を2本見た",
        heard,
        reading="ハシオニホンミタ",
        language="ja",
    )
    # Assert
    assert (result["ok"], result["heard"], result["similarity"]) == (True, heard, 1)


def test_japanese_wrong_reading_reports_heard_word(japanese_dictionary):
    # Arrange
    heard = "左を見た"
    # Act
    result = compare_narration(
        "右を見た",
        heard,
        reading="ミギオミタ",
        language="ja",
    )
    # Assert
    assert (result["ok"], {d["heard_word"] for d in result["differences"]}) == (
        False,
        {"左"},
    )


def test_japanese_accepts_long_vowel_mark_in_explicit_reading(japanese_dictionary):
    # Arrange
    reading = "アイオー"
    # Act
    result = compare_narration(reading, reading, reading=reading, language="ja")
    # Assert
    assert (result["ok"], result["expected_reading"], result["heard_reading"]) == (
        True,
        "アイオオ",
        "アイオオ",
    )


def test_english_homophone_and_number_spelling_pass():
    # Arrange
    intended, heard = "I see 2 cats", "I sea two cats"
    # Act
    result = compare_narration(intended, heard, language="en")
    # Assert
    assert result["similarity"] == 1


def test_english_wrong_word_reports_both_words():
    # Arrange
    intended, heard = "The red car", "The blue car"
    # Act
    result = compare_narration(intended, heard, language="en")
    # Assert
    assert {(d["expected_word"], d["heard_word"]) for d in result["differences"]} == {
        ("red", "blue")
    }


def test_cli_refuses_to_use_an_incomplete_local_model(tmp_path):
    # Arrange
    manifest = tmp_path / "narration.json"
    manifest.write_text('{"sentences": [{"text": "Hello"}]}', encoding="utf-8")
    # Act
    result = CliRunner().invoke(
        audio, ["check-narration", str(manifest), "--model", str(tmp_path)]
    )
    # Assert
    assert (result.exit_code, result.output.strip()) == (
        2,
        "Narration check failed: The local model needs model.bin and tokenizer.json",
    )


def test_cli_skips_blank_pause_without_audio(tmp_path):
    # Arrange
    for filename in ("model.bin", "tokenizer.json"):
        (tmp_path / filename).touch()
    manifest = tmp_path / "narration.json"
    manifest.write_text(
        '{"sentences": [{"text": " "}, {"text": ""}]}', encoding="utf-8"
    )

    # Act
    result = CliRunner().invoke(
        audio, ["check-narration", str(manifest), "--model", str(tmp_path), "--strict"]
    )

    # Assert
    assert (result.exit_code, result.output) == (0, "")
