"""``SCITEX_API_IDEMPOTENCY_STORE`` of the standalone server.

The Web API answers a repeated write (same ``Idempotency-Key``) with the first
answer instead of doing the work again. The answers are kept for a day as small
JSON files in the working directory, next to the projects they belong to, so
they survive a restart of the server::

    <working dir>/.scitex/audio/runtime/idempotency/<sha256 of the key>.json

The Hub never loads this module; it brings its own store.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import tempfile
import threading
import time
from pathlib import Path

# PS-233: django / scitex-sdk are the [server] extra.
try:
    from django.conf import settings
    from scitex_sdk.app.api_exec import ApiProblem
except ImportError as exc:
    raise ImportError(
        "scitex_audio._django._idempotency needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from .._transcription._jobs_ops import write_private

#: Below the working directory, beside the SDK's own ``.scitex`` state.
STORE_DIR = ".scitex/audio/runtime/idempotency"
KEEP_SECONDS = 24 * 3600
_ONE_WRITE = threading.Lock()


class LocalIdempotencyStore:
    """Answers of write calls, one private file per key."""

    @property
    def folder(self) -> Path:
        return Path(settings.SCITEX_LOCAL_PROJECT_ROOT) / STORE_DIR

    def _file(self, key) -> Path:
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not (self.folder / ".gitignore").exists():
            write_private(self.folder / ".gitignore", "*\n")  # like the job folder
        name = hashlib.sha256(repr(key).encode("utf-8")).hexdigest()
        return self.folder / f"{name}.json"

    def get(self, key):
        """The stored ``(digest, status, body)``, or None for a new key.

        The SDK does the work after this call, so a folder that cannot be
        written is refused here, before anything has started.
        """
        try:
            record = self._file(key)
            with tempfile.TemporaryFile(dir=self.folder):
                pass
            if not record.is_file() or self._expired(record):
                return None
            return tuple(json.loads(record.read_text(encoding="utf-8")))
        except (OSError, ValueError) as error:
            raise ApiProblem(
                503,
                "api.unavailable",
                f"nothing was started: the server cannot use {self.folder} ({error}). "
                "It remembers requests there so that none runs twice. Make the "
                "folder writable, or start the server with another --working-dir.",
            ) from error

    def put(self, key, digest, status, body):
        """Remember an answer, and drop the ones older than a day."""
        try:
            write_private(
                self._file(key), json.dumps([digest, status, body], default=str)
            )
        except OSError as error:
            raise ApiProblem(
                500,
                "api.internal_error",
                f"the request was carried out, but {self.folder} could not record it "
                f"({error}). Do not send it again; list the transcriptions instead.",
            ) from error
        # The answer is stored. An old one that stays is not used either way.
        with contextlib.suppress(OSError):
            for record in self.folder.glob("*.json"):
                if self._expired(record):
                    record.unlink(missing_ok=True)

    @staticmethod
    def _expired(record: Path) -> bool:
        return time.time() - record.stat().st_mtime > KEEP_SECONDS


def one_write_at_a_time(get_response):
    """Middleware: a repeat that arrives early waits for the first answer.

    Looking a key up and storing its answer are two steps of the SDK. Without
    this, two equal requests at the same moment would both find a new key.
    Writes only queue work, so waiting for one is short.
    """

    def middleware(request):
        if "Idempotency-Key" not in request.headers:
            return get_response(request)
        with _ONE_WRITE:
            return get_response(request)

    return middleware
