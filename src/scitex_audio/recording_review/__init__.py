"""Build local recording review interfaces with waveforms and human edits.

Transcription corrections and subject notes require the ``server`` extra. The calling
application is responsible for authorizing access to its recordings and jobs.
"""

from .._recorder._subject_handover import archive_selected_subject_notes
from .._recorder._subject_notes import append_approved_subject_note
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
    "append_approved_subject_note",
    "archive_selected_subject_notes",
    "latest_corrections",
    "load_reviewed_transcript",
    "save_correction",
    "sentence_key",
    "waveform_peaks",
]
