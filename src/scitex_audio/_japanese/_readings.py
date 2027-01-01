#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_japanese/_readings.py

"""The reading of a Japanese text, checked before it is spoken.

Transcribing the speech again (:func:`scitex_audio.check_speech`) misses most wrong
readings: 数 (かず) spoken as すう is written 数 again. So the kana that the voice really
uses are compared with two other dictionaries, OpenJTalk and Sudachi. Where both of them
agree on another reading, the word is in doubt until somebody gives its reading.

>>> from scitex_audio import normalize_japanese, check_japanese_readings
>>> normalize_japanese("2 日分のデータ 110 件")
'フツカブンのデータ ヒャクジュッケン'
>>> check_japanese_readings("数を数える", readings={"数える": "カゾエル"})["ok"]
True
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache
from types import SimpleNamespace
from typing import Any, Iterable, Mapping, Optional, Sequence

from ._kanji_numbers import kanji_numbers, kanji_words
from ._numbers import FIXED, fixed, numbers, plain

__all__ = [
    "ReadingInDoubtError",
    "check_japanese_readings",
    "kokoro_phonemes",
    "normalize_japanese",
]

#: Readings that every text gets; the caller's own readings come before them.
DEFAULT_READINGS = {
    "AI": "エーアイ",
    "IP": "アイピー",
    "PDF": "ピーディーエフ",
    "URL": "ユーアールエル",
    "API": "エーピーアイ",
    "日本語": "ニホンゴ",
    "「": "",
    "」": "",
    "（": "、",
    "）": "",
}
#: 数 alone is かず; the voice says すう at the start of a sentence.
_KAZU = re.compile(r"(?<![一-龯々])数(?=[はがをもにのとでや、。]|から|まで|だけ)")

_VOWEL = {
    kana: vowel
    for vowel, group in {
        "ア": "アカサタナハマヤラワガザダバパャァヮ",
        "イ": "イキシチニヒミリギジビピィ",
        "ウ": "ウクスツヌフムユルグズブプュゥヴ",
        "エ": "エケセテネヘメレゲゼデベペェ",
        "オ": "オコソトノホモヨロゴゾドボポョォ",
    }.items()
    for kana in group
}


class ReadingInDoubtError(ValueError):
    """Nothing was spoken, because the reading of a word is not certain.

    ``checks`` holds the results of :func:`check_japanese_readings` that were not ok.
    """

    def __init__(self, checks: Sequence[Mapping[str, Any]]):
        self.checks = list(checks)
        lines = []
        for check in self.checks:
            for d in check["doubts"]:
                lines.append(
                    f"「{d['word']}」: the voice says {d['voice']}, "
                    f"both dictionaries say {d['dictionaries']}"
                )
            for letters in check["unreadable"]:
                lines.append(f"「{letters}」: the voice cannot say these letters")
        super().__init__(
            "Not spoken, these readings are in doubt:\n  "
            + "\n  ".join(lines)
            + "\nGive each right reading in katakana, for example readings={'数': 'カズ'} "
            "in Python or --reading 数=カズ on the command line."
        )


def _marked(text: str, readings: Optional[Mapping[str, str]] = None) -> str:
    """The text for the voice: given readings and numbers are fixed sounds."""
    given = {**DEFAULT_READINGS, **(readings or {})}
    if "" in given:
        raise ValueError("readings has an empty word")

    def pattern(word: str) -> str:
        # 「1 件」 is no part of 「341 件」, and AI no part of MAIL.
        before = r"(?<![\d,.])" if word[0].isdigit() else ""
        before = "(?<![A-Za-z])" if re.match("[A-Za-z]", word) else before
        after = "(?![A-Za-z])" if re.search("[A-Za-z]$", word) else ""
        return before + re.escape(word) + after

    def spoken(match: re.Match) -> str:
        kana = given[match[0]]
        return fixed(kana) if re.fullmatch("[ァ-ヴー]+", kana) else kana

    longest_first = sorted(given, key=len, reverse=True)
    text = re.sub("|".join(map(pattern, longest_first)), spoken, text)
    text = kanji_numbers(kanji_words(_KAZU.sub(fixed("カズ"), text)))
    return numbers(text)


def normalize_japanese(text: str, readings: Optional[Mapping[str, str]] = None) -> str:
    """Write numbers with their counters, and the given readings, as they are spoken.

    Args:
        text: Japanese text.
        readings: Words with their reading, in katakana: ``{"数": "カズ"}``. A reading in
            another script replaces the word and is then read by the dictionaries.

    Returns
    -------
        The text with those places in katakana; the rest is unchanged. No dictionary and
        no model is needed.
    """
    return plain(_marked(text, readings))


def _sound(kana: str) -> str:
    """One spelling for one sound: long vowels, ヂ and ジ, ヲ and オ."""
    out = ""
    for k in kana.translate(str.maketrans("ヂヅヲ", "ジズオ")):
        if not re.match("[ァ-ヴー]", k):
            continue
        before = _VOWEL.get(out[-1:], "")
        long = k == "ー" or (k, before) in (("ウ", "オ"), ("イ", "エ"))
        out += before if before and long else k
    return out


def _differences(mine, other) -> dict:
    """Where another dictionary says something else: {(from, to, its kana): its words}."""
    a, b, owner = "".join(k for _, k in mine), "", []
    for i, (_, k) in enumerate(other):
        b += k
        owner += [i] * len(k)
    found = {}
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            words = sorted(set(owner[j1:j2] or owner[max(j1 - 1, 0) : j1 + 1]))
            found[(i1, i2, b[j1:j2])] = "".join(other[w][0] for w in words)
    return found


def _doubts(voice, others, given: Iterable[tuple[int, int]] = ()) -> list[dict]:
    """Words that all other dictionaries read in the same way, and the voice in another.

    ``voice`` and each of ``others`` are lists of (word, kana). ``given`` holds the places
    (from, to) of sounds that somebody has fixed; there is no doubt about them.
    """
    found = [_differences(voice, other) for other in others]
    said = "".join(k for _, k in voice)
    return [
        {
            "word": word,
            "voice": said[max(a - 3, 0) : b + 3],
            "dictionaries": said[max(a - 3, 0) : a] + kana + said[b : b + 3],
        }
        for (a, b, kana), word in found[0].items()
        if all((a, b, kana) in f for f in found[1:])
        and not any(x <= a and b <= y for x, y in given)
    ]


class _FixedSounds:
    """The word splitter of the voice, which leaves the fixed sounds alone."""

    def __init__(self, tagger):
        self.tagger = tagger

    def __call__(self, text: str) -> list:
        words, number = [], False
        for i, piece in enumerate(FIXED.split(text)):
            if i % 2:
                words.append(
                    SimpleNamespace(
                        surface=piece,
                        feature=SimpleNamespace(pron=piece, kana=piece),
                        char_type=7,  # katakana
                        is_unk=False,
                        fixed=True,
                    )
                )
                number = True
            elif piece.strip():
                words += self._after(piece) if number else self._split(piece)
        return words

    def _after(self, piece: str) -> list:
        """は after a word is わ, 名 after a number めい: read them with a word before."""
        body = piece.lstrip()
        kanji, hiragana = re.match("[一-龯々]", body), re.match("[ぁ-ん]", body)
        before = "三" if kanji else "これ" if hiragana else ""
        found = self._split(before + body)
        if before and found[0].surface == before:
            return found[1:]
        return self._split(body)

    def _split(self, text: str) -> list:
        """The words are copied at once: the next call of the splitter writes over them."""
        return [
            SimpleNamespace(
                surface=str(w.surface),
                feature=SimpleNamespace(pron=w.feature.pron, kana=w.feature.kana),
                char_type=w.char_type,
                is_unk=w.is_unk,
            )
            for w in self.tagger(text)
        ]


class JapaneseReader:
    """The reading of the voice (misaki), and of the two dictionaries it is held against."""

    def __init__(self):
        try:
            import jaconv
            import pyopenjtalk
            from misaki.ja import JAG2P
            from sudachipy import Dictionary, SplitMode
        except ImportError as e:
            raise ImportError(
                f"Checking Japanese readings needs {e.name}. Install with: "
                "pip install 'scitex-audio[all]' (misaki supports Python 3.12 and below)"
            ) from e
        self._g2p = JAG2P()
        self._voice = self._g2p.cutlet
        self._voice.tagger = _FixedSounds(self._voice.tagger)
        self._katakana, self._openjtalk = jaconv.hira2kata, pyopenjtalk
        self._sudachi = Dictionary().tokenizer(SplitMode.C)

    def phonemes(self, marked: str) -> str:
        """The phonemes the voice speaks, for a text of :func:`_marked`."""
        return self._g2p(marked)[0]

    def check(self, marked: str) -> dict[str, Any]:
        """What the voice says for this text, and the words to look at."""
        words = self._voice.tagger(self._voice._normalize_text(marked))
        mine, given, at = [], [], 0
        for w in words:
            kana = w.feature.pron or w.feature.kana or w.surface
            mine.append((w.surface, _sound(self._katakana(kana))))
            end = at + len(mine[-1][1])
            if getattr(w, "fixed", False):
                given.append((at, end))
            at = end
        bare = re.sub(r"\s+", "", plain(marked))
        openjtalk = [
            (w["string"], _sound(w["pron"])) for w in self._openjtalk.run_frontend(bare)
        ]
        doubts = _doubts(mine, [openjtalk, self._by_sudachi(bare)], given)
        letters = re.findall("[A-Za-z]+", plain(marked))
        return {
            "ok": not doubts and not letters,
            "kana": "".join(k for _, k in mine),
            "doubts": doubts,
            "unreadable": sorted(set(letters)),
        }

    def _by_sudachi(self, text: str) -> list[tuple[str, str]]:
        found = []
        for m in self._sudachi.tokenize(text):
            silent = m.part_of_speech()[0] in ("補助記号", "空白")
            kana = {"は": "ワ", "へ": "エ"}.get(m.surface(), m.reading_form())
            found.append((m.surface(), "" if silent else _sound(self._katakana(kana))))
        return found


@lru_cache(maxsize=1)
def reader() -> JapaneseReader:
    """The dictionaries, loaded once."""
    return JapaneseReader()


def kokoro_phonemes(text: str, readings: Optional[Mapping[str, str]] = None) -> str:
    """Return the raw Kokoro phoneme string for one Japanese utterance.

    Accepts original text and the same katakana overrides as
    :func:`normalize_japanese`. Requires the Japanese dictionaries from
    ``scitex-audio[all]``; no voice model is loaded and no audio is generated.

    The result is before synthesis splits long text or checks the reading,
    vocabulary, and model length limit. Use one utterance at a time when
    inspecting symbols or measuring the input length.
    """
    return reader().phonemes(_marked(text, readings))


def check_japanese_readings(
    text: str, readings: Optional[Mapping[str, str]] = None
) -> dict[str, Any]:
    """List the words of ``text`` whose reading by the ``kokoro`` voice is in doubt.

    Speaks nothing and needs no voice model, only ``pip install 'scitex-audio[all]'``.
    See :func:`normalize_japanese` for ``readings``.

    Returns
    -------
        ``ok``; ``kana``, what the voice says; ``doubts``, a list of ``{"word", "voice",
        "dictionaries"}`` where both dictionaries agree on another reading;
        ``unreadable``, letters the voice would leave out without a word.

    No doubt is no proof: all three dictionaries can be wrong in the same way.
    """
    return reader().check(_marked(text, readings))


# EOF
