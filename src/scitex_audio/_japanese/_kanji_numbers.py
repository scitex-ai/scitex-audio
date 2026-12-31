#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_japanese/_kanji_numbers.py

"""Numbers in kanji as digits, so that they are read by the same rules: 二日分 as 2日分.

Only a number with a counter is touched, and only where it cannot be the beginning of
another word: 一般, 三角, 二重, 二日酔い, 一人前, 二人三脚 and 十分な stay as they are.
"""

from __future__ import annotations

import re

from ._numbers import AFTER, COUNTERS, fixed

__all__ = ["kanji_numbers", "kanji_words"]

_DIGIT = {c: i for i, c in enumerate("〇一二三四五六七八九")}
_SMALL = {"十": 10, "百": 100, "千": 1_000}
_LARGE = {"万": 10**4, "億": 10**8, "兆": 10**12}

_SECTION = "(?:[一二三四五六七八九]?千)?(?:[二三四五六七八九]?百)?(?:[二三四五六七八九]?十)?[一二三四五六七八九]?"
#: 三百六十五, or digit by digit with a 〇 or at least three of them: 二〇二六.
_NUMBER = (
    "(?=[一二三四五六七八九十百千])"
    "(?:[一二三四五六七八九][〇一二三四五六七八九]{2,}|[一二三四五六七八九]〇"
    f"|(?:{_SECTION}兆)?(?:{_SECTION}億)?(?:{_SECTION}万)?{_SECTION})"
)
_UNIT = "|".join(sorted({*COUNTERS, *AFTER}, key=len, reverse=True))
_PAIR = f"{_NUMBER}(?:{_UNIT})"
#: Kanji that may stand before a number without making one word with it.
_BEFORE = "約計全各他第後前月年日時成和治正"
#: Kanji that may follow the counter: 三日後, 二度以上, 三時半.
_FOLLOWS = "分間目後前以未程弱強超半増減当"
_SEQUENCE = re.compile(
    rf"(?<![ァ-ヴー\d.])(?<![〇一二三四五六七八九十][、・〜～])"
    rf"(?:(?<![一-龯々〇])|(?<=[{_BEFORE}]))"
    rf"(?:{_PAIR})+(?=[^一-龯々〇]|[{_FOLLOWS}]|$)"
)
_ONE = re.compile(f"({_NUMBER})({_UNIT})")
#: 三分の一. 十分の時間 is no fraction.
_FRACTION = re.compile(rf"(?<![一-龯々〇])({_NUMBER})分の({_NUMBER})(?![一-龯々〇])")

#: Words with one reading that the dictionaries miss or split. 中 only at the end of its
#: word: not 今日中国で.
_END = r"(?=[ぁ-ん、。\s]|$)"
_WORDS = [
    (re.compile(rf"(?<![一-龯々〇\d])(?:一|1\s*)日中{_END}"), "イチニチジュウ"),
    (re.compile(rf"(?<![一-龯々〇\d])(?:一|1\s*)年中{_END}"), "イチネンジュウ"),
    (re.compile(rf"今日中{_END}"), "キョウジュウ"),
    (re.compile("(?<![一-龯々〇])二日酔い"), "フツカヨイ"),
    (re.compile("(?<![一-龯々〇])三日月(?!曜)"), "ミカヅキ"),
    (re.compile("(?<![一-龯々〇])二十歳(?!代)"), "ハタチ"),
    (re.compile("大人気(?=な[いかくさ])"), "オトナゲ"),
]


def kanji_words(text: str) -> str:
    """A few words with a number or 中, as fixed sounds."""
    for pattern, kana in _WORDS:
        text = pattern.sub(fixed(kana), text)
    return text


def _value(number: str) -> int:
    if all(c in _DIGIT for c in number):
        return int("".join(str(_DIGIT[c]) for c in number))
    total = section = digit = 0
    for c in number:
        if c in _DIGIT:
            digit = _DIGIT[c]
        elif c in _SMALL:
            section, digit = section + (digit or 1) * _SMALL[c], 0
        else:
            total, section, digit = total + (section + digit) * _LARGE[c], 0, 0
    return total + section + digit


def _is_other_word(value: int, unit: str, after: str) -> bool:
    """Whether the pair can have another meaning with another reading."""
    if unit == "分":  # 十分 ジュウブン, 五分 ゴブ, 三分の一
        return value <= 10 and not re.match("[間後前以]", after)
    if unit == "人":  # 一人前
        return after.startswith("前")
    if unit == "回":  # 一回り ヒトマワリ
        return after.startswith(("り", "る"))
    if unit == "行":  # 一行 イッコウ, a party of people
        return value == 1 and not re.match("目|ず|ご", after)
    if unit == "足":  # 一足 ヒトアシ
        return value == 1
    if unit == "月":
        return value > 12
    return False


def kanji_numbers(text: str) -> str:
    """Write 三件 as 3件 and 三分の一 as 3分の1; every other word stays."""

    def sequence(match: re.Match) -> str:
        pairs = list(_ONE.finditer(match[0]))
        out = ""
        for i, pair in enumerate(pairs):
            value, unit = _value(pair[1]), pair[2]
            rest = match[0][pair.end() :] + text[match.end() : match.end() + 1]
            minutes = unit == "分" and i and pairs[i - 1][2] in ("時", "時間")
            if _is_other_word(value, unit, rest) and not minutes:
                return match[0]
            out += f"{value}{unit}"
        return out

    text = _FRACTION.sub(lambda m: f"{_value(m[1])}分の{_value(m[2])}", text)
    return _SEQUENCE.sub(sequence, text)


# EOF
