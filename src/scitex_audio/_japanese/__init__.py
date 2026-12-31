#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_japanese/__init__.py

"""How a Japanese text is read aloud, settled before anything is spoken.

- :func:`normalize_japanese` — numbers with their counters, and given readings, as kana.
- :func:`check_japanese_readings` — words whose reading is in doubt.
- :func:`kokoro_phonemes` — raw phoneme string before synthesis.

Nothing heavy is loaded at import; the check loads its dictionaries when first called.
"""

from ._readings import (
    ReadingInDoubtError,
    check_japanese_readings,
    kokoro_phonemes,
    normalize_japanese,
)

__all__ = [
    "ReadingInDoubtError",
    "check_japanese_readings",
    "kokoro_phonemes",
    "normalize_japanese",
]

# EOF
