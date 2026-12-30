#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_japanese/_numbers.py

"""Japanese numbers with their counters, read by rule and not by a dictionary.

The dictionaries of the voices split numbers wrongly (「1.5」 as いちご) and miss most of the
sound changes: 6 件 is ロッケン, 3 本 サンボン, 14 人 ジュウヨニン, 2 日分 フツカブン.
"""

from __future__ import annotations

import re

__all__ = ["FIXED", "fixed", "numbers", "plain"]

# A sound between these two marks (private use area) goes to the voice as it is. Without
# them the voice's dictionary groups the kana again and can drop some of them.
OPEN, CLOSE = "\ue000", "\ue001"
FIXED = re.compile(f"{OPEN}([^{CLOSE}]*){CLOSE}")

ONES = " イチ ニ サン ヨン ゴ ロク ナナ ハチ キュウ".split(" ")
HUNDREDS = (
    " ヒャク ニヒャク サンビャク ヨンヒャク ゴヒャク"
    " ロッピャク ナナヒャク ハッピャク キュウヒャク"
).split(" ")
THOUSANDS = (
    " セン ニセン サンゼン ヨンセン ゴセン ロクセン ナナセン ハッセン キュウセン"
).split(" ")
POWERS = ((10**12, "チョウ"), (10**8, "オク"), (10**4, "マン"), (1, ""))

#: Endings of a number that become short before k and h.
SHORT = [
    ("ャク", "ャッ"),
    ("ジュウ", "ジュッ"),
    ("イチ", "イッ"),
    ("ロク", "ロッ"),
    ("ハチ", "ハッ"),
]
#: Before s and t: 6 stays ろく.
PLAIN = SHORT[1:3] + SHORT[4:]
#: Only 10, 20 ... become short: ジュッコウモク, but イチコウモク.
TENS = SHORT[1:2]
#: The counter itself changes after a short number: 1 本 イッポン ...
AFTER_SHORT = {
    "本": "ポン",
    "分": "プン",
    "拍": "パク",
    "泊": "パク",
    "匹": "ピキ",
    "杯": "パイ",
    "票": "ピョウ",
}
#: ... and after these ends: 3 本 サンボン, 1,000 軒 センゲン, 3 階 サンガイ, 4 分 ヨンプン.
_N = ("サン", "セン", "ゼン", "マン")
AFTER_N = {
    "本": ("ボン", _N),
    "軒": ("ゲン", _N),
    "拍": ("パク", _N),
    "泊": ("パク", (*_N, "ヨン")),
    "匹": ("ビキ", _N),
    "杯": ("バイ", _N),
    "票": ("ビョウ", _N),
    "足": ("ゾク", _N),
    "分": ("プン", (*_N, "ヨン")),
    "階": ("ガイ", ("サン",)),
}

#: Counter: (its reading, which numbers become short before it).
COUNTERS = {
    "本": ("ホン", SHORT),
    "分": ("フン", SHORT),
    "名": ("メイ", []),
    "台": ("ダイ", []),
    "段階": ("ダンカイ", []),
    "行": ("ギョウ", []),
    "秒": ("ビョウ", []),
    "倍": ("バイ", []),
    "番": ("バン", []),
    "枚": ("マイ", []),
    "問": ("モン", []),
    "項目": ("コウモク", TENS),
    "記録": ("キロク", []),
    "画面": ("ガメン", []),
    "度": ("ド", []),
    "週": ("シュウ", PLAIN),
    "字": ("ジ", []),
    "拍": ("ハク", SHORT),
    "件": ("ケン", SHORT),
    "個": ("コ", SHORT),
    "回": ("カイ", SHORT),
    "か所": ("カショ", SHORT),
    "か月": ("カゲツ", SHORT),
    "か国": ("カコク", SHORT),
    "階": ("カイ", SHORT),
    "軒": ("ケン", SHORT),
    "組": ("クミ", TENS),
    "匹": ("ヒキ", SHORT),
    "杯": ("ハイ", SHORT),
    "票": ("ヒョウ", SHORT),
    "泊": ("ハク", SHORT),
    "曲": ("キョク", SHORT),
    "ページ": ("ページ", TENS),
    "着": ("チャク", PLAIN),
    "足": ("ソク", PLAIN),
    "世紀": ("セイキ", PLAIN),
    "種類": ("シュルイ", PLAIN),
    "章": ("ショウ", PLAIN),
    "週間": ("シュウカン", PLAIN),
    "歳": ("サイ", PLAIN),
    "冊": ("サツ", PLAIN),
    "社": ("シャ", PLAIN),
    "点": ("テン", PLAIN),
    "頭": ("トウ", PLAIN),
    "通り": ("トオリ", PLAIN),
}
for _spelling in ("ヶ", "ケ", "ヵ", "カ", "箇"):  # 3 ヶ月, 3 カ所
    for _unit in ("月", "所", "国"):
        COUNTERS[_spelling + _unit] = COUNTERS["か" + _unit]
#: Small numbers that have their own word.
WHOLE = {
    "つ": "ゼロ ヒトツ フタツ ミッツ ヨッツ イツツ ムッツ ナナツ ヤッツ ココノツ".split(),
    "人": "ゼロニン ヒトリ フタリ".split(),
    "通り": "ゼロトオリ ヒトトオリ フタトオリ".split(),
    "時": ["レエジ"],
    "度": ["レエド"],
    "組": "ゼロクミ ヒトクミ フタクミ".split(),
    "日": (
        "ゼロニチ イチニチ フツカ ミッカ ヨッカ イツカ ムイカ ナノカ ヨウカ ココノカ トオカ"
    ).split(),
}
DAYS = {
    14: "ジュウヨッカ",
    17: "ジュウシチニチ",
    19: "ジュウクニチ",
    20: "ハツカ",
    24: "ニジュウヨッカ",
    27: "ニジュウシチニチ",
    29: "ニジュウクニチ",
}
#: Only the last digit has its own word.
LAST = {
    "月": {4: "シガツ", 7: "シチガツ", 9: "クガツ"},
    "時": {4: "ヨジ", 7: "シチジ", 9: "クジ"},
    "時間": {4: "ヨジカン", 7: "シチジカン", 9: "クジカン"},
    "人": {4: "ヨニン"},
    "年": {4: "ヨネン"},
    "円": {4: "ヨエン"},
}
AFTER = {
    "月": "ガツ",
    "時": "ジ",
    "時間": "ジカン",
    "人": "ニン",
    "年": "ネン",
    "円": "エン",
    "日": "ニチ",
}
LARGE = {"万": "マン", "億": "オク", "兆": "チョウ"}
PERCENT = ("%", "％", "パーセント")

_DIGITS = r"\d+(?:,\d{3}(?!\d))*"
#: 「分」 can count minutes or portions, but leave words like 「分割」 intact.
_PORTION = "分(?![担割解析科類布野配岐離断母子散業室館校署隊団会身裂別冊法]|音符)"
_UNIT = "|".join(
    _PORTION if unit == "分" else unit
    for unit in sorted(
        {*COUNTERS, *WHOLE, *AFTER, *LARGE, *PERCENT}, key=len, reverse=True
    )
)
#: 「3 日間」: カン. Not 「間際」 and the like.
_DURING = "間(?![際近口違])"
_SUFFIX = f"目|{_PORTION}"
#: Consume whitespace only when it joins a number to its counter or suffix.
NUMBER = re.compile(
    rf"(?<![\d.])({_DIGITS}(?:\.\d+)?)(?:\s*(?={_UNIT}|{_SUFFIX}))?"
    rf"(?:({_UNIT})({_DURING})?)?({_SUFFIX})?"
)
#: 「3 分の 1」 is a fraction and no time. 「3 分の 1 回」 can be both and is left alone.
FRACTION = re.compile(
    rf"(?<![\d.])({_DIGITS})\s*(万|億|兆)?\s*分の\s*(?=\d+(?![\d,.]|\s*(?:{_UNIT})))"
)


def fixed(kana: str) -> str:
    """The sound with the marks that keep it as it is."""
    return OPEN + kana + CLOSE


def plain(text: str) -> str:
    """The text without the marks around the fixed sounds."""
    return text.replace(OPEN, "").replace(CLOSE, "")


def whole(n: int) -> str:
    """A whole number in kana."""
    if n == 0:
        return "ゼロ"
    out = ""
    for size, name in POWERS:
        part, n = divmod(n, size)
        if not part:
            continue
        th, h, te, o = (int(c) for c in f"{part:04d}")
        tens = (ONES[te] if te > 1 else "") + ("ジュウ" if te else "")
        small = THOUSANDS[th] + HUNDREDS[h] + tens + ONES[o]
        if name == "チョウ":  # いっちょう
            small = shortened(small, PLAIN)
        out += ("イッ" if name and th == 1 else "") + small + name  # いっせんまん
    return out


def shortened(kana: str, pairs) -> str:
    """The number as it sounds before a counter: イチ to イッ."""
    for long, short in pairs:
        if kana.endswith(long):
            return kana[: -len(long)] + short
    return kana


def _in_kana(digits: str) -> tuple[str, int | None]:
    """The kana, and the value if it is a plain whole number."""
    if "." in digits:
        a, b = digits.split(".")
        head = "レエ" if int(a) == 0 else shortened(whole(int(a)), PLAIN)
        return head + "テン" + "".join(ONES[int(c)] or "レエ" for c in b), None
    if len(digits) > 1 and int(digits[0]) == 0:  # 007
        return "".join(ONES[int(c)] or "ゼロ" for c in digits), None
    return whole(int(digits)), int(digits)


def _own_word(n: int, counter: str, before: str) -> str:
    """The word of a small number that is not made of the number and its counter."""
    if counter == "日" and n == 1:  # the first of a month
        return "ツイタチ" if re.search(r"月\s*$|ガツ$", before) else "イチニチ"
    if counter == "組" and n in (1, 2) and re.search(r"年\s*$|ネン$", before):
        return ONES[n] + "クミ"  # a class: 1 年 2 組, not a pair
    if counter in WHOLE and n < len(WHOLE[counter]):
        return WHOLE[counter][n]
    return DAYS.get(n, "") if counter == "日" else ""


def counted(match: re.Match) -> str:
    """A number with its counter in kana."""
    counter = match[2] or ""
    kana, n = _in_kana(match[1].replace(",", ""))
    if counter in LARGE:
        kana = shortened(kana, PLAIN) if counter == "兆" else kana
        return ("イッ" if n and 1_000 <= n < 2_000 else "") + kana + LARGE[counter]
    if counter in PERCENT:
        return (kana if n is None else shortened(kana, TENS)) + "パーセント"
    if n is not None:
        word = _own_word(n, counter, match.string[: match.start()])
        if word:
            return word
        last = n % 10
        if last in LAST.get(counter, {}):
            return kana[: -len(ONES[last])] + LAST[counter][last]
    said, short = COUNTERS.get(counter) or (AFTER.get(counter, counter), [])
    brief = shortened(kana, short)
    if brief != kana:
        return brief + AFTER_SHORT.get(counter, said)
    voiced, ends = AFTER_N.get(counter, ("", ()))
    return kana + (voiced if kana.endswith(ends) else said)


def _one(match: re.Match) -> str:
    said = counted(match)
    if match[3]:  # 3 日間: ミッカカン
        said += "カン"
    if match[4]:  # 2 つ目: フタツメ, 2 日分: フツカブン
        said += "メ" if match[4] == "目" else "ブン"
    kana = re.match("[ァ-ヴー]*", said)[0]  # 「10 つ」 is no word: つ stays outside
    return fixed(kana) + said[len(kana) :]


def numbers(text: str) -> str:
    """Every number with its counter as a fixed sound. 「6 件」: ロッケン."""
    text = FRACTION.sub(lambda m: fixed(counted(m) + "ブンノ"), text)
    return NUMBER.sub(_one, text)


# EOF
