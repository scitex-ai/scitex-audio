"""Application registration for the SciTeX SDK and Django (``scitex.apps``)."""

# PS-233: scitex-sdk / Django are the optional [server] extra.
try:
    from scitex_sdk.app.embed import ScitexAppConfig
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django needs scitex-sdk and Django. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc


class AudioConfig(ScitexAppConfig):
    """Mount the Audio App in a SciTeX host (e.g. the Hub under /apps/audio/)."""

    name = "scitex_audio._django"
    label = "audio"
    verbose_name = "Audio"
