#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_round_trip.py

"""Round trip: text -> speech -> text, to find words the voice says wrongly.

The recording is transcribed on this machine and compared with the text that was to be
said. Japanese is compared by its reading (kana), so another kanji with the same sound is
no difference; that needs ``pyopenjtalk-plus`` (``pip install 'scitex-audio[round-trip]'``).

A difference is a place to listen to, not proof of an error: the recognizer mishears words
too, and it can hide an error by writing the word it expected: 数 (かず) spoken as すう
is written 数 again. Nothing is corrected.

>>> from scitex_audio import speak, check_speech
>>> speak("18 件を選びました。", voice="ja", round_trip=True)["round_trip"]["differences"]
>>> check_speech("narration.wav", "18 件を選びました。")["ok"]
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Callable, Optional

__all__ = ["check_speech", "compare_speech", "reading_of"]

_JAPANESE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
#: 「6 つ」 with its space is read ろく つ; Whisper writes none.
_SPACE = re.compile(
    r"(?<=[\d\u3040-\u30ff\u3400-\u9fff])\s+(?=[\d\u3040-\u30ff\u3400-\u9fff])"
)
#: One long vowel, two spellings: ギョウ and ギョー, メイ and メー.
_LONG = re.compile(
    "(?<=[オコソトノホモヨロゴゾドボポョォ])ウ|(?<=[エケセテネヘメレゲゼデベペェ])イ"
)
#: Equal letters between two differences that are too few to separate them.
_JOIN = 1


def reading_of(text: str) -> str:
    """How a Japanese text is read, in katakana."""
    try:
        import pyopenjtalk
    except ImportError as e:
        raise ImportError(
            "Japanese is compared by its reading, which needs pyopenjtalk-plus. "
            "Install with: pip install 'scitex-audio[round-trip]'"
        ) from e
    return _LONG.sub("ー", pyopenjtalk.g2p(_SPACE.sub("", text), kana=True))


def _letters(text: str) -> str:
    """Only what is heard: no spaces, punctuation or capital letters."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if c.isalnum() or c == "ー")


def compare_speech(
    text: str, heard: str, reading: Optional[Callable[[str], str]] = None
) -> dict[str, Any]:
    """Compare what was to be said with what was heard.

    ``reading`` turns a text into its reading; None takes :func:`reading_of` for
    Japanese and the letters themselves for every other language.

    Returns ``ok``, ``heard``, ``similarity`` (0..1) and ``differences``, a list of
    ``{"expected", "heard", "before", "after"}`` in the compared spelling.
    """
    if reading is None:
        reading = reading_of if _JAPANESE.search(text) else str
    a, b = _letters(reading(text)), _letters(reading(heard)) if heard else ""
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    spans: list[list[int]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if spans and i1 - spans[-1][1] <= _JOIN:
            spans[-1][1], spans[-1][3] = i2, j2
        else:
            spans.append([i1, i2, j1, j2])
    return {
        "ok": not spans,
        "heard": heard,
        "similarity": round(matcher.ratio(), 3),
        "differences": [
            {
                "expected": a[i1:i2],
                "heard": b[j1:j2],
                "before": a[max(0, i1 - 6) : i1],
                "after": a[i2 : i2 + 6],
            }
            for i1, i2, j1, j2 in spans
        ],
    }


def check_speech(
    audio: Any,
    text: str,
    language: Optional[str] = None,
    reading: Optional[Callable[[str], str]] = None,
    **transcribe_options: Any,
) -> dict[str, Any]:
    """Transcribe a recording of ``text`` and list where it sounds different.

    ``audio`` and ``transcribe_options`` (``model``, ``device``, ``backend`` ...) are
    those of :func:`scitex_audio.transcribe_audio`. See :func:`compare_speech` for the
    result. By default, faster-whisper uses a local or cached model. Pass a local
    folder as ``model`` to select the recognizer assets, or opt in to fetching with
    ``local_files_only=False``.
    """
    from ._transcribe import transcribe_audio

    if language is None and _JAPANESE.search(text):
        language = "ja"
    options = {"on_loop": "ignore", "local_files_only": True, **transcribe_options}
    heard = transcribe_audio(audio, language=language, **options).text
    return compare_speech(text, heard, reading)


# EOF
