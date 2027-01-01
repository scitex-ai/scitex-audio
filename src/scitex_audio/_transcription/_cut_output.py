#!/usr/bin/env python3
"""Write and publish the files produced by a recording cut."""

import os
from pathlib import Path
from typing import Sequence

import numpy as np
import soundfile as sf

FADE_S = 0.005


def _write_private(path: Path, text: str) -> None:
    path.touch(mode=0o600, exist_ok=False)
    path.write_text(text, encoding="utf-8")


def _join(source: Path, out: Path, kept: Sequence[tuple[int, int]]) -> int:
    """Write kept sample ranges with short fades where they meet."""
    out.touch(mode=0o600, exist_ok=False)
    written = 0
    with sf.SoundFile(str(source)) as sound:
        kind = out.suffix.lstrip(".").upper()
        subtype = sound.subtype if sf.check_format(kind, sound.subtype) else None
        fade = int(sound.samplerate * FADE_S)
        with sf.SoundFile(
            str(out), "w", sound.samplerate, sound.channels, subtype, format=kind
        ) as new:
            for index, (first, after) in enumerate(kept):
                sound.seek(first)
                done, length = 0, after - first
                ramp = min(fade, length // 2)
                while done < length:
                    block = sound.read(
                        min(1 << 18, length - done), dtype="float64", always_2d=True
                    )
                    if not len(block):
                        raise OSError("the recording ended before its stated length")
                    place = np.arange(done, done + len(block))
                    gain = np.ones(len(block))
                    if index and ramp:
                        gain = np.minimum(gain, place / ramp)
                    if index < len(kept) - 1 and ramp:
                        gain = np.minimum(gain, (length - 1 - place) / ramp)
                    new.write(block * gain[:, None])
                    done += len(block)
                written += done
    return written


def _publish_outputs(stage: Path, targets: Sequence[Path]) -> None:
    """Link staged files without overwriting; roll back our links on failure."""
    published = []
    try:
        for target in targets:
            os.link(stage / target.name, target)
            published.append(target)
    except BaseException:
        for target in reversed(published):
            try:
                if os.path.samestat(target.lstat(), (stage / target.name).stat()):
                    target.unlink()
            except FileNotFoundError:
                pass
        raise
