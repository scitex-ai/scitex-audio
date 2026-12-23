"""Configure Django once as a real standalone SciTeX host for the app/API tests.

Uses the SDK's own single-user providers (``scitex_sdk.local``): a project
is a folder under ``SCITEX_LOCAL_PROJECT_ROOT``. No host behaviour is faked.
Transcription runs on the small, real stand-ins from ``_synthetic`` through
``scitex_audio._rest.configure_jobs``, so no model is downloaded.
"""

from __future__ import annotations

import io
import tempfile
import time
from pathlib import Path

import pytest

pytest.importorskip("django")
pytest.importorskip("scitex_sdk")

import django  # noqa: E402
import soundfile as sf  # noqa: E402
from django.conf import settings  # noqa: E402

PROJECT_ROOT = Path(tempfile.mkdtemp(prefix="stx-audio-projects-"))

if not settings.configured:
    settings.configure(
        SECRET_KEY="scitex-audio-test",
        ALLOWED_HOSTS=["testserver"],
        INSTALLED_APPS=[
            "django.contrib.contenttypes",
            "django.contrib.staticfiles",
            "scitex_sdk.app",
            "scitex_sdk.ui",
            "scitex_audio._django.apps.AudioConfig",
        ],
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
        ],
        SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
        ROOT_URLCONF="scitex_audio._django.urls",
        TEMPLATES=[{
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "APP_DIRS": True,
            "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
        }],
        DATABASES={},
        STATIC_URL="/static/",
        USE_I18N=False,
        SCITEX_APP_MODE="standalone",
        SCITEX_PROJECT_PROVIDER="scitex_sdk.local.LocalProjectProvider",
        SCITEX_PROJECT_STORAGE="scitex_sdk.local.LocalProjectStorage",
        SCITEX_LOCAL_PROJECT_ROOT=str(PROJECT_ROOT),
    )  # fmt: skip
    django.setup()

from scitex_audio._rest import configure_jobs  # noqa: E402

from .._transcription._synthetic import RecordingWhisper, ToneEngine, make_audio  # noqa: E402

SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 14, 0)]


def use_fake_models() -> None:
    """Route every project's jobs to the synthetic Whisper + tone diarizer."""
    configure_jobs(
        transcribe_options={"model": RecordingWhisper(["一つ目", "二つ目", "三つ目"], step=4.0)},
        diarize_options={"engine": ToneEngine()},
    )


def wav_bytes() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_audio(SCHEDULE), 16000, format="WAV")
    return buf.getvalue()


def new_project(name: str) -> Path:
    path = PROJECT_ROOT / name
    path.mkdir()
    return path


def wait_done(status_fn, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = status_fn()
        if st["state"] not in ("queued", "running"):
            return st
        time.sleep(0.05)
    raise TimeoutError("job did not finish")
