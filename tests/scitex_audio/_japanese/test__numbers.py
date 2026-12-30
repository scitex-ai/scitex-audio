#!/usr/bin/env python3
"""Tests for scitex_audio._japanese._numbers: Japanese numbers are read with their counter."""

import pytest

from scitex_audio._japanese._numbers import FIXED, numbers, plain


@pytest.mark.parametrize(
    "text, kana",
    [
        ("2 万 4,618 記録", "ニマン ヨンセンロッピャクジュウハチキロク"),
        ("約 1.5 時間", "約 イッテンゴジカン"),
        ("0.1 %", "レエテンイチパーセント"),
        ("1,000 万件", "イッセンマン件"),
        ("1 月 4 日", "イチガツ ヨッカ"),
        ("1 月 1 日", "イチガツ ツイタチ"),
        ("1 日で終わる", "イチニチで終わる"),
        ("6 件", "ロッケン"),
        ("110 件", "ヒャクジュッケン"),
        ("300 件", "サンビャッケン"),
        ("1 分", "イップン"),
        ("24 分", "ニジュウヨンプン"),
        ("3 本", "サンボン"),
        ("8 種類", "ハッシュルイ"),
        ("6 種類", "ロクシュルイ"),
        ("1 人", "ヒトリ"),
        ("14 人", "ジュウヨニン"),
        ("6 つ", "ムッツ"),
        ("14 時間", "ジュウヨジカン"),
        ("2 台", "ニダイ"),
        ("2 つ目", "フタツメ"),
        ("3 回目", "サンカイメ"),
        ("007", "ゼロゼロナナ"),
    ],
)
def test_a_number_is_read_with_its_counter(text, kana):
    # Arrange
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == kana


@pytest.mark.parametrize(
    "text, kana",
    [
        ("2 日分", "フツカブン"),
        ("3 日分", "ミッカブン"),
        ("1 日分", "イチニチブン"),
        ("20 日分以上", "ハツカブン以上"),
        ("3 か月分", "サンカゲツブン"),
        ("2 回分", "ニカイブン"),
    ],
)
def test_a_portion_is_bun_and_no_minute(text, kana):
    # Arrange
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == kana


@pytest.mark.parametrize(
    "text, kana",
    [("3 日分科会を開く", "ミッカ分科会を開く"), ("2 人分担する", "フタリ分担する")],
)
def test_a_word_that_begins_with_the_same_letter_is_no_portion(text, kana):
    # Arrange
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == kana


@pytest.mark.parametrize(
    "text, kana",
    [("3 日間", "ミッカカン"), ("5 分間", "ゴフンカン"), ("10 年間", "ジュウネンカン")],
)
def test_a_duration_is_kan(text, kana):
    # Arrange
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == kana


@pytest.mark.parametrize(
    "text, kana",
    [
        ("3 分の 1 が", "サンブンノイチが"),
        ("1 万分の 1 です", "イチマンブンノイチです"),
        ("10 分の 1 回", "ジュップンの イッカイ"),
    ],
)
def test_a_fraction_is_no_time(text, kana):
    # Arrange
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == kana


def test_a_comma_between_two_numbers_stays():
    # Arrange
    text = "1, 2, 3 個"
    # Act
    result = plain(numbers(text))
    # Assert
    assert result == "イチ, ニ, サンコ"


def test_the_whole_sound_is_marked_for_the_voice():
    # Arrange
    text = "データ 2 日分です"
    # Act
    pieces = FIXED.split(numbers(text))
    # Assert
    assert pieces == ["データ ", "フツカブン", "です"]


if __name__ == "__main__":
    import os

    pytest.main([os.path.abspath(__file__)])

# EOF
