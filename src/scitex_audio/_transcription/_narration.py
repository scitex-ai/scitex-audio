"""Offline pronunciation comparison for finished narration."""

from __future__ import annotations

import math
import os
import re
import subprocess
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from .._japanese._readings import _sound, normalize_japanese
from ._audio import FFMPEG_INPUT
from ._round_trip import _SPACE

_INT = re.compile(r"\b(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\b")
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_HIRAGANA_TO_KATAKANA = {n: n + 96 for n in range(0x3041, 0x3097)}


@lru_cache(maxsize=1)
def _english_dictionary():
    try:
        import cmudict
    except ImportError as exc:
        raise ImportError(
            "Install scitex-audio[round-trip] for English readings"
        ) from exc

    return cmudict.dict()


def _english_units(text):
    try:
        from num2words import num2words
    except ImportError as exc:
        raise ImportError(
            "Install scitex-audio[round-trip] for English readings"
        ) from exc

    text = text.casefold().replace("’", "'")
    text = _INT.sub(lambda m: num2words(int(m[0].replace(",", "")), lang="en"), text)
    words = _WORD.findall(text)
    units, owners = [], []
    dictionary = _english_dictionary()
    for index, word in enumerate(words):
        variants = dictionary.get(word)
        sounds = [phone.rstrip("012") for phone in variants[0]] if variants else [word]
        units.extend(sounds)
        owners.extend([index] * len(sounds))
    return units, words, owners


def _japanese_units(text, reading, readings):
    if reading:
        kana = text.translate(_HIRAGANA_TO_KATAKANA)
        if any(c.isalnum() and c != "ー" and not ("ァ" <= c <= "ヺ") for c in kana):
            raise ValueError("An intended Japanese reading must be in kana")
    elif text:
        import pyopenjtalk

        dictionary = Path(os.fsdecode(pyopenjtalk.OPEN_JTALK_DICT_DIR))
        if not (dictionary / "sys.dic").is_file():
            raise ValueError("The local Open JTalk dictionary is required")
        normalized = _SPACE.sub("", normalize_japanese(text, readings))
        words, owners, kana = [], [], []
        for token in pyopenjtalk.run_frontend(normalized):
            sounds = token["pron"]
            length = len(_sound(sounds))
            if length:
                owners.extend([len(words)] * length)
                words.append(token["string"])
                kana.append(sounds)
        return list(_sound("".join(kana))), words, owners
    else:
        kana = ""
    if text and not _sound(kana):
        raise ValueError("The Japanese reading contains no kana")
    return list(_sound(kana)), [], []


def compare_narration(text, heard, *, language, reading=None, readings=None):
    """Return the transcription, its reading, similarity and changed reading spans.

    An explicit Japanese reading is kana. An explicit English reading uses
    ordinary phonetic spellings or homophones (e.g. `red` for past-tense
    `read`). English readings use unstressed CMU phonemes, using the first
    listed pronunciation and retaining unknown words as literal tokens.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A sentence needs nonempty text")
    if reading is not None and (not isinstance(reading, str) or not reading.strip()):
        raise ValueError("The intended reading must be nonempty text")
    if not isinstance(heard, str):
        raise ValueError("The transcription must be text")
    expected = unicodedata.normalize("NFKC", reading or text)
    spoken = unicodedata.normalize("NFKC", heard).strip()
    if language == "ja":
        a, aw, ai = _japanese_units(expected, reading is not None, readings)
        b, bw, bi = _japanese_units(spoken, False, readings)
        join = ""
    elif language == "en":
        a, aw, ai = _english_units(expected)
        b, bw, bi = _english_units(spoken)
        join = " "
    else:
        raise ValueError("language must be 'ja' or 'en'")
    if not a:
        raise ValueError("The intended reading contains no sounds")

    def changed_words(words, owners, start, stop):
        return (
            " ".join(words[owners[start] : owners[stop - 1] + 1])
            if owners and start < stop
            else ""
        )

    matcher = SequenceMatcher(None, a, b, autojunk=False)
    differences = [
        {
            "expected": join.join(a[i:j]),
            "heard": join.join(b[k:m]),
            "expected_word": changed_words(aw, ai, i, j) if aw else join.join(a[i:j]),
            "heard_word": changed_words(bw, bi, k, m) if bw else join.join(b[k:m]),
        }
        for tag, i, j, k, m in matcher.get_opcodes()
        if tag != "equal"
    ]
    return {
        "ok": not differences,
        "text": text,
        "heard": heard,
        "expected_reading": join.join(a),
        "heard_reading": join.join(b),
        "similarity": matcher.ratio(),
        "differences": differences,
    }


def _sentence_clip(path, sentence, output):
    if "start" not in sentence and "end" not in sentence:
        return path
    start, end = sentence.get("start"), sentence.get("end")
    if (
        not all(type(t) in (int, float) and math.isfinite(t) for t in (start, end))
        or not 0 <= start < end
    ):
        raise ValueError("Sentence times must satisfy 0 <= start < end")
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "1",
            "-ss",
            str(start),
            *FFMPEG_INPUT,
            "-i",
            str(path),
            "-t",
            str(end - start),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-y",
            str(output),
        ],
        check=True,
        timeout=60,
    )
    return output


def check_narration(sentences, *, model, language="ja", audio=None, readings=None):
    """Transcribe with a local faster-whisper model and compare each sentence.

    Each sentence is a mapping with `text`, optional `reading`, and either its
    own `audio` path or a shared `audio` argument. For a shared recording,
    include `start` and `end` in seconds for each spoken sentence. Blank text
    with no intended reading marks a pause and is skipped. Result numbers
    refer to the original input rows.
    """
    directory = Path(model).resolve()
    if not all((directory / f).is_file() for f in ("model.bin", "tokenizer.json")):
        raise ValueError("The local model needs model.bin and tokenizer.json")
    if language not in {"ja", "en"}:
        raise ValueError("language must be 'ja' or 'en'")
    sentences = list(sentences)
    if not sentences:
        raise ValueError("Supply at least one sentence")
    clips = []
    for index, sentence in enumerate(sentences, 1):
        if not isinstance(sentence, dict):
            raise ValueError("Each sentence must be an object")
        text = sentence.get("text")
        if not isinstance(text, str):
            raise ValueError("A sentence needs text")
        if not text.strip() and sentence.get("reading") is None:
            continue
        source = sentence.get("audio", audio)
        if source is None or not Path(source).is_file():
            raise ValueError("Each sentence needs an existing audio file")
        clips.append((index, Path(source), sentence))
    if not clips:
        return
    if len(clips) > 1 and any(
        "audio" not in sentence and "start" not in sentence for _, _, sentence in clips
    ):
        raise ValueError(
            "Each sentence in a shared recording needs start and end times"
        )

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ImportError(
            "Install scitex-audio[round-trip] for narration transcription"
        ) from exc

    from ._transcribe import transcribe_audio

    recognizer = WhisperModel(
        str(directory),
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        local_files_only=True,
    )
    with TemporaryDirectory(prefix="scitex-narration-") as scratch:
        for index, source, sentence in clips:
            clip = _sentence_clip(source, sentence, Path(scratch) / f"{index}.wav")
            heard = transcribe_audio(
                clip,
                model=recognizer,
                language=language,
                vad=False,
                local_files_only=True,
                on_loop="ignore",
            ).text
            result = compare_narration(
                sentence.get("text"),
                heard,
                language=language,
                reading=sentence.get("reading"),
                readings=readings,
            )
            yield {"sentence": index, **result}
