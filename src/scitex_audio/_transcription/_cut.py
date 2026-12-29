#!/usr/bin/env python3
"""Remove passages from a recording and join what is left into one file.

A cut only ever moves outward, into the nearest silence: the removed passage
can grow but never shrinks, and no word is halved. The original is only read.
Transcripts are shifted by their time stamps alone.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence, Union

import numpy as np
import soundfile as sf

from ._audio import FFMPEG_INPUT

__all__ = ["cut_recording"]

Range = tuple[float, float]
TimeLike = Union[str, float, int]

FRAME_S = 0.01
FADE_S = 0.005
_STAMP = r"(\d+):([0-5]\d):([0-5]\d(?:\.\d+)?)"
_LINE = re.compile(rf"^\[{_STAMP}(?:-{_STAMP})?\](.*)$")
_SRT_TIMES = re.compile(r"^(\d+:\d\d:\d\d,\d+) --> (\d+:\d\d:\d\d,\d+)$")
_LOCAL = "# times are local time"
_LEGEND = "# 話者(p)"


def seconds(value: TimeLike) -> float:
    """Read ``90``, ``"90.5"``, ``"1:30"`` or ``"0:01:30"`` as seconds."""
    if isinstance(value, str):
        parts = value.strip().split(":")
        if not 1 <= len(parts) <= 3:
            raise ValueError(f"not a time: {value!r}")
        total = 0.0
        for part in parts:
            total = total * 60 + float(part)
    else:
        total = float(value)
    if not total >= 0 or total == float("inf"):
        raise ValueError(f"not a time: {value!r}")
    return total


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@contextmanager
def _readable(audio: Path, beside: Path) -> Iterator[Path]:
    """``audio`` itself, or for what soundfile cannot open a private decoded copy, removed afterwards."""
    try:
        sf.info(str(audio))
    except sf.LibsndfileError:
        with tempfile.TemporaryDirectory(dir=beside) as folder:
            copy = Path(folder) / "decoded.w64"
            command = [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                *FFMPEG_INPUT,
                "-i",
                str(audio),
                "-c:a",
                "pcm_s24le",
                str(copy),
            ]
            subprocess.run(command, check=True, capture_output=True)
            yield copy
        return
    yield audio


def _loudness(path: Path) -> tuple[np.ndarray, int, int]:
    """Level of every 10 ms frame in dBFS, the frame size in samples, and the number of samples."""
    with sf.SoundFile(str(path)) as sound:
        size = max(1, int(sound.samplerate * FRAME_S))
        levels = []
        total = 0
        for block in sound.blocks(
            blocksize=size * 1000, dtype="float32", always_2d=True
        ):
            total += len(block)
            whole = len(block) // size * size
            frames = [block[:whole].reshape(-1, size, block.shape[1])] if whole else []
            if whole < len(block):
                frames.append(block[whole:][None])
            for group in frames:
                power = np.mean(np.square(group, dtype=np.float64), axis=(1, 2))
                levels.append(10 * np.log10(power + 1e-12))
    return (np.concatenate(levels) if levels else np.zeros(0)), size, total


def _silences(levels: np.ndarray, below: float, at_least: int) -> list[tuple[int, int]]:
    """Runs of at least ``at_least`` frames under ``below`` dBFS, as (first, after)."""
    edges = np.flatnonzero(
        np.diff(np.concatenate(([0], (levels < below).astype(np.int8), [0])))
    )
    return [
        (int(a), int(b)) for a, b in zip(edges[::2], edges[1::2]) if b - a >= at_least
    ]


def _outward(
    frame: int, step: int, silences, levels, inset: int, reach: int
) -> tuple[int, bool]:
    """The cut for a boundary at ``frame``, looking only towards ``step`` (-1 earlier, +1 later).

    Returns the frame and whether it lies in a silence; without one within
    ``reach`` the quietest frame there is taken.
    """
    last = len(levels)
    if frame <= 0 or frame >= last:
        return max(0, min(frame, last)), True
    for first, after in silences if step > 0 else reversed(silences):
        low, high = first + inset, after - inset
        if step > 0 and after >= frame:
            cut = max(frame, low)
        elif step < 0 and first <= frame:
            cut = min(frame, high)
        else:
            continue
        if abs(cut - frame) <= reach:
            return cut, True
        break
    if (step < 0 and frame <= reach) or (step > 0 and last - frame <= reach):
        return (0 if step < 0 else last), True  # the end of the recording is near
    window = (
        levels[frame - reach : frame] if step < 0 else levels[frame : frame + reach]
    )
    start = frame - reach if step < 0 else frame
    return start + int(np.argmin(window)), False


def _merge(ranges: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _complement(ranges: Sequence[tuple], end) -> list[tuple]:
    edges = [0, *[x for pair in ranges for x in pair], end]
    return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b > a]


def _asked(remove, keep, length: float) -> list[Range]:
    """The passages to remove, in seconds, from whichever of the two lists is given."""
    if bool(remove) == bool(keep):
        raise ValueError(
            "give the passages to remove or the passages to keep, one of the two"
        )
    ranges = []
    for start, end in remove or keep:
        a, b = seconds(start), seconds(end)
        if not a < b:
            raise ValueError(
                f"a passage must end after it starts: {start!r} to {end!r}"
            )
        if a >= length or b > length + 1:
            raise ValueError(
                f"a passage lies past the end of the recording ({length:.1f} s): {start!r} to {end!r}"
            )
        ranges.append((a, min(b, length)))
    ranges.sort()
    if remove:
        return ranges
    return _complement(_merge(ranges), length)


def _write_private(path: Path, text: str) -> None:
    with open(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as handle:
        handle.write(text)


def _join(source: Path, out: Path, kept: Sequence[tuple[int, int]]) -> int:
    """Write the kept sample ranges one after the other; short fades only where two meet."""
    fd, name = tempfile.mkstemp(
        prefix=f".{out.stem}.", suffix=out.suffix, dir=out.parent
    )
    os.close(fd)
    part = Path(name)
    written = 0
    try:
        with sf.SoundFile(str(source)) as sound:
            kind = out.suffix.lstrip(".").upper()
            subtype = sound.subtype if sf.check_format(kind, sound.subtype) else None
            fade = int(sound.samplerate * FADE_S)
            with sf.SoundFile(
                str(part), "w", sound.samplerate, sound.channels, subtype, format=kind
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
                            raise OSError(
                                "the recording ended before its stated length"
                            )
                        place = np.arange(done, done + len(block))
                        gain = np.ones(len(block))
                        if index and ramp:
                            gain = np.minimum(gain, place / ramp)
                        if index < len(kept) - 1 and ramp:
                            gain = np.minimum(gain, (length - 1 - place) / ramp)
                        new.write(block * gain[:, None])
                        done += len(block)
                    written += done
        os.link(
            part, out
        )  # fails, and overwrites nothing, if the name was taken meanwhile
    finally:
        part.unlink(missing_ok=True)
    return written


def _clock(t: float) -> str:
    whole = int(t)
    return f"{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d}"


class _Timeline:
    def __init__(self, removed: Sequence[Range], length: float):
        self.removed = removed
        self.length = length

    def gone(self, start: float, end: float) -> bool:
        # A time past the end means another recording or a wrong start: a line of a removed passage could stay.
        if start > self.length + 1:
            raise ValueError(
                "a transcript time lies past the end of the recording: is it this recording and start time?"
            )
        return any(start < b - 0.01 and end > a + 0.01 for a, b in self.removed)

    def new(self, t: float) -> float:
        return max(0.0, t - sum(max(0.0, min(t, b) - a) for a, b in self.removed))


def _shift_json(text: str, timeline: _Timeline, new_length: float) -> tuple[str, int]:
    data = json.loads(text)
    segments = data["segments"]
    kept = [
        {
            **s,
            "start": round(timeline.new(s["start"]), 3),
            "end": round(timeline.new(s["end"]), 3),
        }
        for s in segments
        if not timeline.gone(s["start"], s["end"])
    ]
    # Nothing else is carried over: other fields may repeat what was said.
    out = {
        "language": data.get("language"),
        "duration": round(new_length, 3),
        "segments": kept,
    }
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n", len(segments) - len(
        kept
    )


def _shift_srt(text: str, timeline: _Timeline) -> tuple[str, int]:
    def stamp(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{_clock(ms // 1000)},{ms % 1000:03d}"

    blocks, dropped = [], 0
    for block in re.split(r"\n\s*\n", text.strip()):
        rows = block.splitlines()
        match = _SRT_TIMES.match(rows[1].strip()) if len(rows) > 1 else None
        if not match:
            raise ValueError(
                "a subtitle block without its time line: it cannot be shifted safely"
            )
        start, end = (seconds(t.replace(",", ".")) for t in match.groups())
        if timeline.gone(start, end):
            dropped += 1
            continue
        body = "\n".join(rows[2:])
        blocks.append(
            f"{len(blocks) + 1}\n{stamp(timeline.new(start))} --> {stamp(timeline.new(end))}\n{body}\n"
        )
    return "\n".join(blocks), dropped


def _shift_lines(
    text: str, timeline: _Timeline, begins: Optional[float], length: float
) -> tuple[str, int]:
    """``[time] words`` or ``[time-time] words`` lines; headings are left out, as they may repeat what was said."""
    head, rows = [], []
    local = False
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("#"):
            local = local or line.startswith(_LOCAL)
            if line.startswith(_LEGEND):
                head.append(line)
            continue
        match = _LINE.match(line)
        if not match:
            raise ValueError(
                "a line without a time: the transcript cannot be shifted safely"
            )
        h, m, s, h2, m2, s2, rest = match.groups()
        start = int(h) * 3600 + int(m) * 60 + float(s)
        end = None if h2 is None else int(h2) * 3600 + int(m2) * 60 + float(s2)
        rows.append([start, end, rest])
    offset = 0.0
    if local:
        if begins is None:
            raise ValueError(
                "the transcript has clock times: say at what time the recording starts"
            )
        offset = begins
        head.append("# times are from the start of the cut recording")
    out, dropped = list(head), 0
    for index, (start, end, rest) in enumerate(rows):
        a = (start - offset) % 86400 if local else start
        if end is None:  # the line reaches to the next one
            following = rows[index + 1][0] if index + 1 < len(rows) else None
            b = (
                length
                if following is None
                else ((following - offset) % 86400 if local else following) + 1
            )
        else:
            b = (
                (end - offset) % 86400 if local else end
            ) + 1  # stamps are whole seconds
        if timeline.gone(a, max(b, a + 1)):
            dropped += 1
            continue
        times = _clock(timeline.new(a))
        if end is not None:
            times += f"-{_clock(timeline.new(b - 1))}"
        out.append(f"[{times}]{rest}")
    return "\n".join(out) + "\n", dropped


def cut_recording(
    audio: Union[str, Path],
    out: Union[str, Path],
    remove: Sequence[tuple[TimeLike, TimeLike]] = (),
    keep: Sequence[tuple[TimeLike, TimeLike]] = (),
    transcripts: Sequence[Union[str, Path]] = (),
    transcript_start: Optional[TimeLike] = None,
    silence_db: float = -38.0,
    min_silence: float = 0.15,
    max_move: float = 10.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Write ``audio`` without some passages into the new file ``out``.

    Parameters
    ----------
    audio : path
        The recording. It is only read.
    out : path
        The new file; its suffix (``.wav``, ``.flac``, ...) chooses the format.
        Nothing is overwritten.
    remove, keep : sequence of (start, end)
        One of the two, as seconds or ``"h:mm:ss"`` from the start.
    transcripts : sequence of paths
        ``.txt``, ``.srt`` or ``.json`` transcripts of ``audio``. Each is written
        beside ``out`` as ``<out name>.<suffix>`` with shifted times and without
        the lines that touch a removed passage. Their words are not looked at.
    transcript_start : time of day, optional
        When the recording began, for a transcript with clock times.
    silence_db, min_silence : float
        What counts as silence: below so many dBFS for so long.
    max_move : float
        How far outward a cut looks for silence; else the quietest place there
        is taken and the report says so.
    dry_run : bool
        Work out the cuts and write nothing.

    Returns
    -------
    dict
        The removed and kept passages, the lengths and checksums. It is also
        written beside ``out`` as ``<out name>.cuts.json`` (mode 0600).
    """
    audio, out = Path(audio), Path(out)
    begins = None if transcript_start is None else seconds(transcript_start)
    report_path = out.with_name(f"{out.name}.cuts.json")
    texts = [Path(p) for p in transcripts]
    targets = [out.with_name(f"{out.name}{p.suffix.lower()}") for p in texts]
    if any(p.suffix.lower() not in (".txt", ".srt", ".json") for p in texts):
        raise ValueError("a transcript is a .txt, .srt or .json file")
    if len(set(targets)) != len(targets):
        raise ValueError("one transcript of each kind at most")
    for target in (out, report_path, *targets):
        if os.path.lexists(target):
            raise FileExistsError(f"{target} exists; nothing is overwritten")
    before = _sha256(audio)
    if not dry_run:
        out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _readable(
        audio, out.parent if out.parent.is_dir() else Path(tempfile.gettempdir())
    ) as source:
        rate = sf.info(str(source)).samplerate
        levels, size, total = _loudness(source)
        length = total / rate
        asked = _asked(remove, keep, length)
        silences = _silences(
            levels, silence_db, max(1, int(round(min_silence / FRAME_S)))
        )
        inset, reach = (
            int(round(min_silence / FRAME_S)) // 3,
            max(1, int(round(max_move / FRAME_S))),
        )
        frames, loud = [], 0
        for a, b in asked:
            first, quiet_a = _outward(
                int(a * rate // size), -1, silences, levels, inset, reach
            )
            after, quiet_b = (
                (len(levels), True) if b >= length
                else _outward(int(np.ceil(b * rate / size)), 1, silences, levels, inset, reach)
            )  # fmt: skip
            loud += (not quiet_a) + (not quiet_b)
            frames.append((first, after))
        removed = [(a * size, min(b * size, total)) for a, b in _merge(frames)]
        kept = _complement(removed, total)
        if not kept:
            raise ValueError("nothing would be left of the recording")
        removed_s = [(a / rate, b / rate) for a, b in removed]
        new_total = sum(b - a for a, b in kept)
        report = {
            "source": audio.name,
            "output": out.name,
            "source_sha256": before,
            "old_length_s": round(length, 3),
            "new_length_s": round(new_total / rate, 3),
            "removed_total_s": round(sum(b - a for a, b in removed) / rate, 3),
            "asked_to_remove": [[round(a, 3), round(b, 3)] for a, b in asked],
            "removed": [[round(a, 3), round(b, 3)] for a, b in removed_s],
            "kept": [[round(a / rate, 3), round(b / rate, 3)] for a, b in kept],
            "cuts_without_silence": loud,
        }
        timeline = _Timeline(removed_s, length)
        shifted = []
        for text_path, target in zip(texts, targets):
            text = text_path.read_text(encoding="utf-8")
            if target.suffix == ".json":
                new_text, dropped = _shift_json(text, timeline, new_total / rate)
            elif target.suffix == ".srt":
                new_text, dropped = _shift_srt(text, timeline)
            else:
                new_text, dropped = _shift_lines(text, timeline, begins, length)
            shifted.append((target, new_text, dropped))
        report["transcripts"] = [
            {"file": t.name, "lines_dropped": n} for t, _, n in shifted
        ]
        if dry_run:
            return report
        written = _join(source, out, kept)
    read_back = sf.info(str(out)).frames
    exact = out.suffix.lower() in (".wav", ".flac", ".w64", ".aiff")
    if written != new_total or abs(read_back - new_total) > (
        0 if exact else rate // 10
    ):
        raise RuntimeError(
            f"the new file has {read_back} samples, the kept passages have {new_total}: do not use it"
        )
    if _sha256(audio) != before:
        raise RuntimeError(
            "the original changed while it was read: do not use the new file"
        )
    report["length_checked"] = True
    report["output_sha256"] = _sha256(out)
    for target, new_text, _ in shifted:
        _write_private(target, new_text)
    _write_private(report_path, json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    return report


# EOF
