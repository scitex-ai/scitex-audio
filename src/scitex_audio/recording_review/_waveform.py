"""Peak amplitudes for displaying a local recording in the review interface."""

from __future__ import annotations

import math
import subprocess
from os import PathLike


def waveform_peaks(path: str | PathLike[str], duration: float) -> list[float]:
    """Return up to 480 normalized peaks for the first `duration` seconds.

    FFmpeg must be on PATH. It decodes in windows and emits peak metadata.
    A nonpositive or nonfinite duration raises ValueError. An audio stream
    with no samples returns an empty list. FFmpeg failures raise OSError
    or subprocess.SubprocessError.
    """
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("audio duration must be finite and positive")

    sample_rate = 8000
    samples = math.ceil(duration * sample_rate)
    window = math.ceil(samples / 480)
    key = "lavfi.astats.Overall.Peak_level"
    filters = (
        f"aresample={sample_rate},atrim=end_sample={samples},"
        f"asetnsamples=n={window}:p=0,"
        "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,"
        f"ametadata=print:key={key}:file=-"
    )
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(path),
         "-map", "0:a:0", "-af", filters, "-f", "null", "-"],
        capture_output=True, text=True, timeout=20, check=True,
    )  # fmt: skip
    peaks = []
    prefix = key + "="
    for line in result.stdout.splitlines():
        if line.startswith(prefix):
            level = min(0.0, float(line[len(prefix) :]))
            peaks.append(round(10 ** (level / 20), 4))
    return peaks[:480]
