"""Host hooks for serving ``/api/v1/audio/`` from the standalone launcher.

A SciTeX host such as the Hub decides who is calling. The standalone
``scitex-audio gui`` server is a single-user local app, so its answer is
fixed: the local user, who may read and write transcriptions of the local
projects and nothing outside ``audio``. The Hub never loads this module; it
mounts the plugin with its own caller.
"""

from __future__ import annotations

from types import SimpleNamespace

# PS-233: scitex-sdk is the [server] extra, like every module of _django.
try:
    from scitex_sdk.app.api_exec import ApiCaller
    from scitex_sdk.app.api_plugin import ApiPluginRef
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django._api_host needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

#: The audio plugin, mounted explicitly (no entry-point discovery needed).
AUDIO_API = ApiPluginRef(
    name="audio", target="scitex_audio._rest:PLUGIN", distribution="scitex-audio"
)
_LOCAL_USER = SimpleNamespace(username="local", pk="local", is_authenticated=True)


def local_caller(request) -> ApiCaller:
    """``SCITEX_API_CALLER`` of the standalone server: the local user."""
    return ApiCaller(
        user=_LOCAL_USER,
        scopes=("audio:transcriptions:read", "audio:transcriptions:write"),
        via="session",
        tier="member",
    )
