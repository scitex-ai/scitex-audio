#!/usr/bin/env python3
"""Tests for scitex_audio._japanese._readings.

No mocks: the comparison takes plain lists of (word, kana), the word splitter is a small
hand-written one, and the rest runs with the real dictionaries where they are installed.
"""

from types import SimpleNamespace

import pytest

from scitex_audio import (
    ReadingInDoubtError,
    check_japanese_readings,
    kokoro_phonemes,
    normalize_japanese,
)
from scitex_audio._engines._kokoro_engine import VOCAB, KokoroTTS
from scitex_audio._japanese._readings import _doubts, _FixedSounds, _marked, _sound

VOICE = [("数", "スウ"), ("は", "ワ"), ("多い", "オオイ")]
RIGHT = [("数", "カズ"), ("は", "ワ"), ("多い", "オオイ")]


class TestNormalizeJapanese:
    def test_numbers_and_a_lone_kazu_become_kana(self):
        # Arrange
        text = "数は、日本語の本で 6 件です。"
        # Act
        said = normalize_japanese(text)
        # Assert
        assert said == "カズは、ニホンゴの本で ロッケンです。"

    def test_kazu_inside_another_word_stays(self):
        # Arrange
        text = "件数は多い"
        # Act
        said = normalize_japanese(text)
        # Assert
        assert said == text

    def test_a_given_reading_of_a_number_does_not_reach_into_a_longer_one(self):
        # Arrange
        readings = {"1 件": "イッケン"}
        # Act
        said = normalize_japanese("341 件", readings)
        # Assert
        assert said == "サンビャクヨンジュウイッケン"

    def test_a_given_reading_goes_before_the_default_one(self):
        # Arrange
        readings = {"日本語": "ニッポンゴ"}
        # Act
        said = normalize_japanese("日本語", readings)
        # Assert
        assert said == "ニッポンゴ"

    def test_the_longest_given_word_is_taken(self):
        # Arrange
        readings = {"大人": "オトナ", "大人気": "ダイニンキ"}
        # Act
        said = normalize_japanese("大人気の本", readings)
        # Assert
        assert said == "ダイニンキの本"

    def test_letters_inside_another_word_are_no_abbreviation(self):
        # Arrange
        text = "MAIL"
        # Act
        said = normalize_japanese(text)
        # Assert
        assert said == text

    def test_an_empty_word_is_refused(self):
        # Arrange
        # Act
        # Assert
        with pytest.raises(ValueError, match="empty word"):
            normalize_japanese("本", {"": "ホン"})


@pytest.mark.parametrize(
    "a, b",
    [("トオキョオ", "トウキョウ"), ("ケエサン", "ケイサン"), ("サーバー", "サアバア")],
)
def test_one_sound_has_one_spelling(a, b):
    # Arrange
    pair = (a, b)
    # Act
    first, second = map(_sound, pair)
    # Assert
    assert first == second


@pytest.mark.parametrize(
    "others, words",
    [
        ([RIGHT, RIGHT], ["数"]),  # both disagree with the voice
        ([RIGHT, VOICE], []),  # only one: no doubt
        ([VOICE, VOICE], []),
    ],
)
def test_a_word_is_in_doubt_when_both_dictionaries_disagree(others, words):
    # Arrange
    voice = VOICE
    # Act
    found = [d["word"] for d in _doubts(voice, others)]
    # Assert
    assert found == words


def test_no_doubt_about_a_sound_that_somebody_fixed():
    # Arrange
    given = [(0, 2)]
    # Act
    found = _doubts(VOICE, [RIGHT, RIGHT], given)
    # Assert
    assert found == []


class _Splitter:
    """Stands for the dictionary of the voice: every character is a word."""

    def __call__(self, text):
        feature = SimpleNamespace(pron=None, kana=None)
        return [
            SimpleNamespace(surface=c, feature=feature, char_type=1, is_unk=False)
            for c in text
        ]


@pytest.mark.parametrize(
    "text, words",
    [
        ("写真 341 件のうち", [*"写真 ", "サンビャクヨンジュウイッケン", *"のうち"]),
        ("計 5", ["計", " ", "ゴ"]),
    ],
)
def test_a_number_reaches_the_voice_in_one_piece(text, words):
    # Arrange
    split = _FixedSounds(_Splitter())
    # Act
    found = [w.surface for w in split(_marked(text))]
    # Assert
    assert found == words


class TestReadingInDoubtError:
    CHECK = {
        "doubts": [{"word": "数", "voice": "スウワ", "dictionaries": "カズワ"}],
        "unreadable": ["B"],
    }

    @pytest.mark.parametrize(
        "word", ["「数」", "スウワ", "カズワ", "「B」", "--reading"]
    )
    def test_the_message_names_the_word_and_the_way_out(self, word):
        # Arrange
        # Act
        message = str(ReadingInDoubtError([self.CHECK]))
        # Assert
        assert word in message


@pytest.fixture
def dictionaries():
    """The real dictionaries of ``scitex-audio[all]``; no voice model is needed."""
    needs = "needs scitex-audio[all]"
    pytest.importorskip("misaki", reason=needs)
    pytest.importorskip("fugashi", reason=needs)
    pytest.importorskip("jaconv", reason=needs)
    pytest.importorskip("pyopenjtalk", reason=needs)
    pytest.importorskip("sudachipy", reason=needs)


class TestCheckJapaneseReadings:
    def test_a_plain_sentence_is_ok(self, dictionaries):
        # Arrange
        text = "今日は 2 日分のデータを読みました。"
        # Act
        result = check_japanese_readings(text)
        # Assert
        assert result["ok"] is True

    def test_the_number_keeps_its_sound(self, dictionaries):
        # Arrange
        text = "写真 341 件のうち"
        # Act
        result = check_japanese_readings(text)
        # Assert
        assert result["kana"] == "シャシンサンビャクヨンジュウイッケンノウチ"

    def test_letters_the_voice_would_leave_out_are_named(self, dictionaries):
        # Arrange
        text = "これは B 案です"
        # Act
        result = check_japanese_readings(text)
        # Assert
        assert result["unreadable"] == ["B"]

    def test_a_given_reading_settles_the_letters(self, dictionaries):
        # Arrange
        readings = {"B": "ビー"}
        # Act
        result = check_japanese_readings("これは B 案です", readings)
        # Assert
        assert result["ok"] is True


def test_kokoro_phonemes_match_synthesis_tokens(dictionaries):
    # Arrange
    text = "これは B 案です。"
    readings = {"B": "ビー"}
    [(tokens, _)] = KokoroTTS(readings=readings)._checked(text)
    # Act
    phonemes = kokoro_phonemes(text, readings=readings)
    # Assert
    assert [VOCAB[symbol] for symbol in phonemes] == tokens


def test_kokoro_phonemes_apply_reading_overrides(dictionaries):
    # Arrange
    text = "これは B 案です。"
    without_override = kokoro_phonemes(text)
    # Act
    with_override = kokoro_phonemes(text, readings={"B": "ビー"})
    # Assert
    assert with_override != without_override


#: Common doubtful words: sentence, right reading, and what the check makes of it. "right": the
#: voice reads it so. "caught": it reads it wrong and the word is named. "missed": it reads it
#: wrong and nobody notices, because the dictionaries make the same mistake. A "missed" that
#: turns into something better is good news: change the word here.
DOUBTFUL = [
    ("数が多い。", "カズガオオイ", "right"),
    ("数を数える。", "カズオカゾエル", "right"),
    ("辛いカレーを食べた。", "カライカレエオタベタ", "missed"),
    ("別れが辛い。", "ワカレガツライ", "right"),
    ("この方が早い。", "コノホオガハヤイ", "right"),
    ("あの方は先生です。", "アノカタワセンセエデス", "caught"),
    ("作り方を読む。", "ツクリカタオヨム", "right"),
    ("上手に話す。", "ジョオズニハナス", "right"),
    ("舞台の上手から出る。", "ブタイノカミテカラデル", "right"),
    ("一日に三回飲む。", "イチニチニサンカイノム", "right"),
    ("四月一日に始まる。", "シガツツイタチニハジマル", "right"),
    ("一日中、雨だった。", "イチニチジュウアメダッタ", "right"),
    ("今日は晴れです。", "キョオワハレデス", "right"),
    ("今日中に終える。", "キョオジュウニオエル", "right"),
    ("図書館へ行った。", "トショカンエイッタ", "right"),
    ("実験を行った。", "ジッケンオオコナッタ", "right"),
    ("市場で魚を買う。", "イチバデサカナオカウ", "missed"),
    ("市場の動きを調べる。", "シジョオノウゴキオシラベル", "right"),
    ("人気の店です。", "ニンキノミセデス", "right"),
    ("人気のない道を歩く。", "ヒトケノナイミチオアルク", "missed"),
    ("大人気の本です。", "ダイニンキノホンデス", "right"),
    ("大人気ない態度だった。", "オトナゲナイタイドダッタ", "right"),
    ("生物の授業を受ける。", "セエブツノジュギョオオウケル", "right"),
    ("生物はお早めに食べてください。", "ナマモノワオハヤメニタベテクダサイ", "missed"),
    ("下の行を読む。", "シタノギョオオヨム", "right"),
    ("表に出る。", "オモテニデル", "missed"),
    ("三人組で動く。", "サンニングミデウゴク", "caught"),
    ("何人いますか。", "ナンニンイマスカ", "caught"),
]


@pytest.mark.parametrize("text, right, outcome", DOUBTFUL)
def test_common_doubtful_words(dictionaries, text, right, outcome):
    # Arrange
    # Act
    found = check_japanese_readings(text)
    # Assert
    assert outcome == (
        "right" if found["kana"] == right else "caught" if found["doubts"] else "missed"
    )


if __name__ == "__main__":
    import os

    pytest.main([os.path.abspath(__file__)])

# EOF
