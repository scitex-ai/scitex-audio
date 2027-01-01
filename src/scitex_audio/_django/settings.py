"""Django settings for the standalone ``scitex-audio gui`` launcher.

A SciTeX host such as the Hub ignores this module and mounts
``scitex_audio._django.urls`` under its own prefix. Here, each project is a
folder under the working directory (``SCITEX_WORKING_DIR``, set by the
launcher). The SDK's single-user providers resolve projects from those
folders.

There are no models, so ``DATABASES`` is empty. Sessions use signed
cookies.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

# PS-233: scitex-sdk is the [server] extra.
try:
    import scitex_sdk.app  # noqa: F401
    import scitex_sdk.ui  # noqa: F401
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django.settings needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

SECRET_KEY = os.environ.get("SCITEX_AUDIO_DJANGO_SECRET") or secrets.token_urlsafe(32)
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"] + [
    h.strip()
    for h in os.environ.get("SCITEX_AUDIO_ALLOWED_HOSTS", "").split(",")
    if h.strip()
]

SCITEX_APP_MODE = "standalone"
SCITEX_LOCAL_PROJECT_ROOT = str(
    Path(os.environ.get("SCITEX_WORKING_DIR") or os.getcwd()).resolve()
)
SCITEX_PROJECT_PROVIDER = "scitex_sdk.local.LocalProjectProvider"
SCITEX_PROJECT_STORAGE = "scitex_sdk.local.LocalProjectStorage"
SCITEX_API_CALLER = "scitex_audio._django._api_host.local_caller"
SCITEX_API_IDEMPOTENCY_STORE = (
    "scitex_audio._django._idempotency.LocalIdempotencyStore"
)
SCITEX_API_RATE_LIMITER = None
SCITEX_API_METER = None

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "scitex_sdk.app",
    "scitex_sdk.ui",
    "scitex_audio._django.apps.AudioConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "scitex_audio._django._idempotency.one_write_at_a_time",
]
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
ROOT_URLCONF = "scitex_audio._django._standalone_urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": ["django.template.context_processors.request"],
        },
    },
]
DATABASES: dict = {}
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
USE_I18N = False
# Uploads are streamed to the job folder; keep Django's in-memory cap small.
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = None
