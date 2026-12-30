#!/usr/bin/env python3
"""Tests for scitex_audio._japanese._kanji_numbers: numbers in kanji and the words around."""

import pytest

from scitex_audio import normalize_japanese
from scitex_audio._japanese._kanji_numbers import kanji_numbers


@pytest.mark.parametrize(
    "text, digits",
    [
        ("二日分", "2日分"),
        ("三件", "3件"),
        ("十四人", "14人"),
        ("三百六十五日", "365日"),
        ("二〇二六年", "2026年"),
        ("二〇件", "20件"),
        ("一一〇番", "110番"),
        ("四月一日", "4月1日"),
        ("二万三千円", "23000円"),
        ("一億二千万円", "120000000円"),
        ("第三回", "第3回"),
        ("三日後", "3日後"),
        ("三時五分", "3時5分"),
        ("十分後", "10分後"),
        ("十五分", "15分"),
        ("三分の一", "3分の1"),
        ("百分の一", "100分の1"),
        ("一人一台", "1人1台"),
    ],
)
def test_a_number_with_a_counter_becomes_digits(text, digits):
    # Arrange
    # Act
    result = kanji_numbers(text)
    # Assert
    assert result == digits


@pytest.mark.parametrize(
    "text",
    """一般 三角 二重 第三者 四季 十分な 十分に 五分五分 二人三脚 十人十色 百人一首 一人前
    三人組 一石二鳥 三日坊主 十三日月曜 三日月曜日 八百屋 万一 唯一人 数十人 何十人 五十音
    千円札 一本道 一行の旅 一足先に 一回り 一段落 一匹狼 一時的 一年生 二の次 二、三日
    二三日 四、五人 一切 一緒 一部 一定 統一 三味線 千本桜 世界一 一つ""".split(),
)
def test_other_words_stay_as_they_are(text):
    # Arrange
    # Act
    result = kanji_numbers(text)
    # Assert
    assert result == text


@pytest.mark.parametrize(
    "text, said",
    [
        ("二日分", "フツカブン"),
        ("三階", "サンガイ"),
        ("三匹", "サンビキ"),
        ("三ヶ月", "サンカゲツ"),
        ("一日中", "イチニチジュウ"),
        ("1 日中", "イチニチジュウ"),
        ("一年中", "イチネンジュウ"),
        ("今日中に", "キョウジュウに"),
        ("今日中国で", "今日中国で"),
        ("11 日中に", "ジュウイチニチ中に"),
        ("二日酔い", "フツカヨイ"),
        ("三日月", "ミカヅキ"),
        ("二十歳", "ハタチ"),
        ("二十歳代", "二十歳代"),
        ("大人気ない", "オトナゲない"),
        ("大人気の本", "大人気の本"),
    ],
)
def test_what_the_voice_gets(text, said):
    # Arrange
    # Act
    result = normalize_japanese(text)
    # Assert
    assert result == said


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
