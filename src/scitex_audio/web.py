"""Browser recording and waveform assets shipped by scitex-audio.

The transcription Web API is declared in :mod:`scitex_audio._rest`
(``scitex.apis``) and the Audio App UI in :mod:`scitex_audio._django`
(``scitex.apps``); both are served by a SciTeX host.
"""

from importlib.resources import files

ASSETS = frozenset(
    ("waveform-player.js", "pcm-capture.js", "recorder.js", "recording-review.js")
)


def browser_asset(name: str) -> bytes:
    """Read one of the supported JavaScript assets by its public filename."""
    if name not in ASSETS:
        raise ValueError("Unknown browser audio asset")
    root = files("scitex_audio")
    if name == "recording-review.js":
        return root.joinpath("_django", "static", "scitex_audio", name).read_bytes()
    return root.joinpath("web_assets", name).read_bytes()
