#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_quiet_runtime.py

"""Keep onnxruntime from reporting its use.

``faster_whisper`` (voice detection) and ``sherpa_onnx`` bring ``onnxruntime``,
whose official Linux wheels send usage events to Microsoft unless
``ORT_DISABLE_TELEMETRY`` is set before the library is loaded. A local
transcription must not contact anybody.
"""

import os


def no_usage_events() -> None:
    """Switch the events off for this process, unless its environment already says something."""
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")


# EOF
