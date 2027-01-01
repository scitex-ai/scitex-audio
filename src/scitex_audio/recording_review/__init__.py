"""Build local recording review interfaces with waveforms and human edits.

Transcription corrections require the ``server`` extra. The calling
application is responsible for authorizing access to its recordings and jobs.
"""

from .._transcription._corrections import (
    CorrectionConflict,
    CorrectionUnavailable,
    latest_corrections,
    load_reviewed_transcript,
    save_correction,
    sentence_key,
)
from ._waveform import waveform_peaks

__all__ = [
    "CorrectionConflict",
    "CorrectionUnavailable",
    "latest_corrections",
    "load_reviewed_transcript",
    "save_correction",
    "sentence_key",
    "waveform_peaks",
]
