"""Append human edits beside a machine transcript in its private job folder."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ._models import Segment

CORRECTIONS_FILE = "corrections.json"
MAX_CORRECTION_LENGTH = 4096


class CorrectionConflict(ValueError):
    """The sentence or its correction changed after it was opened."""


def sentence_key(recording_version: str, index: int, segment: Segment) -> str:
    """Identify the exact sentence shown to the editor, including its source."""
    try:
        from scitex_sdk.file_versions import file_version
    except ImportError as exc:
        raise ImportError(
            "Transcript corrections require scitex-audio[server]."
        ) from exc

    fields = [recording_version, index, segment.start, segment.end, segment.text]
    return file_version(json.dumps(fields, ensure_ascii=False).encode())


def _history(content: bytes | None) -> list[dict]:
    return [] if content is None else json.loads(content)["corrections"]


def latest_corrections(job_dir: Path) -> dict[str, dict]:
    """Read the latest edit for each key, leaving every earlier decision intact."""
    try:
        from scitex_sdk.files_below import read_below
    except ImportError as exc:
        raise ImportError(
            "Transcript corrections require scitex-audio[server]."
        ) from exc

    try:
        content = read_below(job_dir, CORRECTIONS_FILE)
    except FileNotFoundError:
        return {}
    return {edit["sentence"]: edit for edit in _history(content)}


def save_correction(
    job_dir: Path,
    sentence: str,
    *,
    expected_revision: int,
    text: str,
    editor: str,
) -> dict:
    """Append one edit under the SDK lock if the editor saw the latest revision."""
    try:
        from scitex_sdk.file_versions import update_below
    except ImportError as exc:
        raise ImportError(
            "Transcript corrections require scitex-audio[server]."
        ) from exc

    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > MAX_CORRECTION_LENGTH
    ):
        raise ValueError(f"Enter a correction of 1–{MAX_CORRECTION_LENGTH} characters.")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("Enter the revision you opened.")
    if not editor:
        raise ValueError("A signed-in editor is required.")
    edit = {
        "sentence": sentence,
        "revision": expected_revision + 1,
        "text": text.strip(),
        "editor": editor,
        "edited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    def append_edit(old: bytes | None) -> bytes:
        history = _history(old)
        revision = sum(item["sentence"] == sentence for item in history)
        if revision != expected_revision:
            raise CorrectionConflict("The correction changed. Reopen the sentence.")
        return (
            json.dumps({"corrections": [*history, edit]}, ensure_ascii=False) + "\n"
        ).encode()

    update_below(job_dir, CORRECTIONS_FILE, append_edit)
    return edit
