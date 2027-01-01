#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_engines/_kokoro_engine.py

"""
Kokoro backend - offline Japanese TTS that checks its readings first.

Kokoro v1.0 (Apache-2.0) runs on the CPU with onnxruntime. The model is never downloaded:
put ``kokoro-v1.0.onnx`` and ``voices-v1.0.bin`` (release ``model-files-v1.0`` of
https://github.com/thewh1teagle/kokoro-onnx) in a folder and name it in
``SCITEX_AUDIO_KOKORO_MODEL_DIR``.

Nothing is spoken while a reading is in doubt, see ``scitex_audio._japanese``.

Install:
    pip install 'scitex-audio[all]'
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import List, Mapping, Optional

from .._japanese._readings import ReadingInDoubtError, _marked, reader
from ._base import BaseTTS

__all__ = ["KokoroTTS"]

ENV_MODEL_DIR = "SCITEX_AUDIO_KOKORO_MODEL_DIR"
MODEL, VOICES = "kokoro-v1.0.onnx", "voices-v1.0.bin"
SAMPLE_RATE = 24_000
#: Tokens the model takes at once, and how many sentences are joined up to.
LIMIT, JOINED = 509, 400
PAUSE = 0.3  # seconds between two pieces of a long text
SLOWEST, FASTEST = 0.9, 1.4  # speeds of the model that sound natural

#: Adapted from the vocab in hexgrad/Kokoro-82M config.json (Apache-2.0).
#: SciTeX Audio groups consecutive token IDs into ranges.
#: See docs/licenses/Kokoro-Apache-2.0.txt in the source tree.
VOCAB = {
    symbol: first + i
    for first, symbols in {
        1: ";:,.!?",
        9: '—…"()“” \u0303ʣʥʦʨᵝꭧAI',
        31: "O",
        33: "Q",
        35: "ST",
        39: "W",
        41: "Yᵊabcdef",
        50: "hijklmnopqrstuvwxyzɑɐɒæ",
        75: "βɔɕç",
        80: "ɖðʤə",
        85: "ɚɛɜ",
        90: "ɟ",
        92: "ɡ",
        99: "ɥ",
        101: "ɨɪʝ",
        110: "ɯɰŋɳɲɴø",
        118: "ɸθœ",
        123: "ɹ",
        125: "ɾɻ",
        128: "ʁɽʂʃʈʧ",
        135: "ʊʋ",
        138: "ʌɣɤ",
        142: "χʎ",
        147: "ʒʔ",
        156: "ˈˌː",
        162: "ʰ",
        164: "ʲ",
        169: "↓",
        171: "→↗↘",
        177: "ᵻ",
    }.items()
    for i, symbol in enumerate(symbols)
}


def model_dir(folder: Optional[str] = None) -> Path:
    """The folder with the model; a clear error if it is not there."""
    given = folder or os.environ.get(ENV_MODEL_DIR)
    how = (
        f"Set {ENV_MODEL_DIR} to a folder with {MODEL} and {VOICES}. They are in the "
        "release model-files-v1.0 of https://github.com/thewh1teagle/kokoro-onnx; "
        "scitex-audio does not download them."
    )
    if not given:
        raise FileNotFoundError(f"No folder for the Kokoro model is given. {how}")
    path = Path(given).expanduser()
    missing = [name for name in (MODEL, VOICES) if not (path / name).is_file()]
    if missing:
        raise FileNotFoundError(f"{' and '.join(missing)} not found in {path}. {how}")
    return path


@lru_cache(maxsize=1)
def _load(folder: Path, threads: int):
    """The model and its voices, loaded once."""
    try:
        import numpy as np
        import onnxruntime as ort
    except ImportError as e:
        raise ImportError(
            f"The kokoro backend needs {e.name}. "
            "Install with: pip install 'scitex-audio[all]'"
        ) from e
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(
        str(folder / MODEL), sess_options=options, providers=["CPUExecutionProvider"]
    )
    return session, np.load(folder / VOICES)


def _morae(kana: str) -> int:
    """Beats of spoken Japanese: small vowels and ャュョ count with the kana before."""
    return len(re.sub(r"[^ァ-ヴー]|[ァィゥェォャュョヮ]", "", kana))


def _pieces(text: str, length) -> List[str]:
    """Sentences, joined as long as ``length`` of the piece stays within JOINED."""
    pieces: List[str] = []
    for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]*", text):
        if not sentence.strip():
            continue
        if pieces and length(pieces[-1] + sentence) <= JOINED:
            pieces[-1] += sentence
        else:
            pieces.append(sentence)
    return pieces


class KokoroTTS(BaseTTS):
    """Japanese voice, offline.

    Args:
        voice: A voice of the model, or a blend: ``"jf_alpha:0.62+jf_tebukuro:0.38"``.
        readings: Words with their reading in katakana: ``{"数": "カズ"}``.
        pace: Morae a minute to aim at; None keeps the model's own pace. The speed of the
            model stays within 0.9 and 1.4, where it sounds natural, so some sentences
            stay a little faster or slower.
        model_dir: Folder with the model; None takes ``SCITEX_AUDIO_KOKORO_MODEL_DIR``.
        num_threads: CPU threads.

    Raises
    ------
        ReadingInDoubtError: Before anything is spoken, if a reading is in doubt.
        FileNotFoundError: If the model is not there.
    """

    VOICE = "jf_alpha:0.62+jf_tebukuro:0.38"

    def __init__(
        self,
        voice: str = VOICE,
        readings: Optional[Mapping[str, str]] = None,
        pace: Optional[int] = 430,
        model_dir: Optional[str] = None,
        num_threads: int = 4,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.voice = voice
        self.readings = dict(readings or {})
        self.pace = pace
        self.model_dir = model_dir
        self.num_threads = num_threads

    @property
    def name(self) -> str:
        return "kokoro"

    @staticmethod
    def is_ready() -> bool:
        """Whether the packages and the model folder are there; loads nothing."""
        try:
            model_dir()
        except FileNotFoundError:
            return False
        needed = ("onnxruntime", "misaki", "fugashi", "pyopenjtalk", "sudachipy")
        return all(find_spec(package) for package in needed)

    def _style(self, voices, voice: str):
        """The style of one voice or of a weighted blend."""
        style = 0
        for part in voice.split("+"):
            name, _, weight = part.partition(":")
            if name.strip() not in voices.files:
                raise ValueError(
                    f"Kokoro has no voice '{name.strip()}'. Japanese voices: "
                    + ", ".join(v for v in voices.files if v.startswith("j"))
                )
            style = style + voices[name.strip()] * float(weight or 1)
        return style

    def _checked(self, text: str) -> List[tuple[List[int], int]]:
        """Tokens and morae of each piece; refuses while a reading is in doubt."""
        japanese = reader()

        def marked(piece: str) -> str:
            return _marked(piece, self.readings)

        found, wrong = [], []
        for piece in _pieces(text, lambda p: len(japanese.phonemes(marked(p)))):
            check = japanese.check(marked(piece))
            phonemes = japanese.phonemes(marked(piece))
            lost = {p for p in phonemes if p not in VOCAB}
            lost -= set("".join(check["unreadable"]))
            if lost:
                check["unreadable"] += sorted(lost)
            if check["doubts"] or check["unreadable"]:
                wrong.append({**check, "ok": False, "text": piece})
                continue
            if len(phonemes) > LIMIT:
                raise ValueError(
                    f"This sentence is too long for Kokoro ({len(phonemes)} of at most "
                    f"{LIMIT} phonemes), divide it with 。: {piece}"
                )
            found.append(([VOCAB[p] for p in phonemes], _morae(check["kana"])))
        if wrong:
            raise ReadingInDoubtError(wrong)
        if not sum(morae for _, morae in found):
            raise ValueError(f"There is nothing to say in {text!r}")
        return found

    def _speak_piece(self, session, style, tokens: List[int], morae: int):
        """Speak up to three times to come near the pace: the model hurries at times."""
        import numpy as np

        speed = 1.15 if self.pace else 1.0
        for _ in range(3 if self.pace else 1):
            inputs = {
                "tokens": np.array([[0, *tokens, 0]], np.int64),
                "style": style[len(tokens)],
                "speed": np.array([speed], np.float32),
            }
            audio = session.run(None, inputs)[0].reshape(-1)
            loud = np.flatnonzero(np.abs(audio) > 0.01)
            if not self.pace or not morae or len(loud) < 2:
                break
            pace = 60 * morae * SAMPLE_RATE / (loud[-1] - loud[0])
            if abs(pace - self.pace) <= 0.02 * self.pace:
                break
            speed = min(max(speed * self.pace / pace, SLOWEST), FASTEST)
        return audio

    def synthesize(self, text: str, output_path: str) -> Path:
        """Speak ``text`` into a file; its ending chooses the format (wav, mp3, ogg, flac)."""
        folder = model_dir(self.model_dir)
        pieces = self._checked(text)

        import numpy as np
        import soundfile as sf

        session, voices = _load(folder, self.num_threads)
        style = self._style(voices, self.config.get("voice") or self.voice)
        silence = np.zeros(int(PAUSE * SAMPLE_RATE), np.float32)
        audio = []
        for tokens, morae in pieces:
            audio += [silence] if audio else []
            audio.append(self._speak_piece(session, style, tokens, morae))
        out_path = Path(output_path)
        sf.write(str(out_path), np.clip(np.concatenate(audio), -1, 1), SAMPLE_RATE)
        return out_path

    def get_voices(self) -> List[dict]:
        """The Japanese voices of the model."""
        _, voices = _load(model_dir(self.model_dir), self.num_threads)
        return [
            {"name": v, "id": v, "type": "kokoro"}
            for v in voices.files
            if v.startswith("j")
        ]


# EOF
