"""Web surface of scitex-audio: browser assets and the transcription HTTP API.

``browser_asset`` serves the recording / waveform JavaScript mounted by the
Hub. ``create_transcription_router`` / ``create_web_app`` expose
:class:`scitex_audio.TranscriptionJobs` over HTTP (needs the ``[web]``
extra; imported lazily so the asset helper has no FastAPI dependency).
"""

from importlib.resources import files

ASSETS = frozenset(("waveform-player.js", "pcm-capture.js", "recorder.js"))


def browser_asset(name: str) -> bytes:
    """Read one of the supported JavaScript assets by its public filename."""
    if name not in ASSETS:
        raise ValueError("Unknown browser audio asset")
    return files("scitex_audio").joinpath("web_assets", name).read_bytes()


def create_transcription_router(jobs=None, prefix: str = "", dependencies=None):
    """FastAPI router for background transcription jobs (see ``_web_api``)."""
    from ._transcription._web_api import create_transcription_router as _create

    return _create(jobs=jobs, prefix=prefix, dependencies=dependencies)


def create_web_app(jobs=None):
    """Standalone FastAPI app: ``uvicorn --factory scitex_audio.web:create_web_app``."""
    from ._transcription._web_api import create_web_app as _create

    return _create(jobs=jobs)
