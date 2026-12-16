"""Root URLconf for the standalone ``scitex-audio gui`` launcher.

A SciTeX host (the Hub) does not use this module: it includes
``scitex_audio._django.urls`` under its own prefix and serves the plugin
itself. Static files are served here regardless of DEBUG, because the SDK's
``run_standalone`` is Django's ``runserver``, which only serves /static/
when DEBUG is on.
"""

# PS-233: django / scitex-sdk are the [server] extra.
try:
    from django.contrib.staticfiles.views import serve as _serve_static
    from django.urls import include, path, re_path
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django._standalone_urls needs Django. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc
try:
    from scitex_sdk.app.api_serve import api_urlpatterns
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django._standalone_urls needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from ._api_host import AUDIO_API  # noqa: E402

urlpatterns = [
    re_path(r"^static/(?P<path>.*)$", _serve_static, {"insecure": True}),
    # /api/v1/audio/: the same operations the Hub serves, through the SDK.
    *api_urlpatterns([AUDIO_API], catch_all=False),
    path("", include("scitex_audio._django.urls")),
]
