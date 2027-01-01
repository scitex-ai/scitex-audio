"""Append human edits beside a machine transcript in its private job folder."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from ._models import Segment, Transcript

CORRECTIONS_FILE = "corrections.json"
_CORRECTIONS_EXPECTED = "corrections.expected"
MAX_CORRECTION_LENGTH = 4096


class CorrectionConflict(ValueError):
    """The sentence or its correction changed after it was opened."""


class CorrectionUnavailable(ValueError):
    """Saved corrections cannot be safely applied to the current transcript."""


def has_saved_corrections(job_dir: Path) -> bool:
    """Detect both legacy history and jobs whose history should still exist."""
    return (job_dir / _CORRECTIONS_EXPECTED).exists() or (
        job_dir / CORRECTIONS_FILE
    ).exists()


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
    if content is None:
        return []
    try:
        records = json.loads(content)["corrections"]
    except (ValueError, KeyError, TypeError) as exc:
        raise CorrectionUnavailable("The saved correction file is invalid.") from exc
    if not isinstance(records, list):
        raise CorrectionUnavailable("The saved correction file is invalid.")
    for edit in records:
        if not isinstance(edit, dict):
            raise CorrectionUnavailable("The saved correction file is invalid.")
        sentence = edit.get("sentence")
        text = edit.get("text")
        revision = edit.get("revision")
        if (
            not isinstance(sentence, str)
            or not sentence
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > MAX_CORRECTION_LENGTH
            or type(revision) is not int
            or revision < 1
        ):
            raise CorrectionUnavailable("The saved correction file is invalid.")
    return records


def latest_corrections(job_dir: Path) -> dict[str, dict]:
    """Read the latest edit for each key, leaving every earlier decision intact."""
    try:
        from scitex_sdk.files_below import read_below
        from scitex_sdk.host import AccessError
    except ImportError as exc:
        raise ImportError(
            "Transcript corrections require scitex-audio[server]."
        ) from exc

    try:
        content = read_below(job_dir, CORRECTIONS_FILE)
    except FileNotFoundError as exc:
        if (job_dir / _CORRECTIONS_EXPECTED).exists():
            raise CorrectionUnavailable(
                "The saved correction file is missing."
            ) from exc
        return {}
    except (OSError, AccessError) as exc:
        raise CorrectionUnavailable(
            "The saved correction file cannot be read."
        ) from exc
    return {edit["sentence"]: edit for edit in _history(content)}


def load_reviewed_transcript(
    job_dir: str | Path, *, source: str | Path | None = None
) -> tuple[Transcript, list[bool]]:
    """Read a job's original transcript with saved edits and a checked flag per segment.

    For a job that uses audio outside its folder, pass the authorized audio path
    as ``source``. Edits are tied to the exact audio and original sentence.
    Raises :class:`CorrectionUnavailable` if saved edits cannot be verified.
    The calling application must authorize access to both the job and the audio.
    """
    folder = Path(job_dir)
    transcript = Transcript.from_dict(
        json.loads((folder / "raw.json").read_text("utf-8"))
    )
    return apply_saved_corrections(folder, transcript, source=source)


def apply_saved_corrections(
    folder: Path, transcript: Transcript, *, source: str | Path | None = None
) -> tuple[Transcript, list[bool]]:
    """Apply edits to a copy of the transcript only when every edit matches."""
    checked = [False] * len(transcript.segments)
    if not has_saved_corrections(folder):
        return transcript, checked
    edits = latest_corrections(folder)
    if not edits:
        raise CorrectionUnavailable("The saved correction file has no edits.")
    if source is None:
        source = next((path for path in folder.glob("input.*") if path.is_file()), None)
    try:
        from scitex_sdk.file_versions import NO_FILE, file_version
        from scitex_sdk.host import AccessError
    except ImportError as exc:
        raise ImportError(
            "Transcript corrections require scitex-audio[server]."
        ) from exc

    try:
        version = NO_FILE if source is None else file_version(Path(source))
    except (OSError, AccessError) as exc:
        raise CorrectionUnavailable(
            "Saved corrections cannot be checked because the recording is unavailable."
        ) from exc
    if version == NO_FILE:
        raise CorrectionUnavailable(
            "Saved corrections cannot be checked because the recording is unavailable."
        )
    segments = transcript.segments.copy()
    matched = set()
    for index, segment in enumerate(transcript.segments):
        key = sentence_key(version, index, segment)
        if key in edits:
            segments[index] = replace(segment, text=edits[key]["text"])
            checked[index] = True
            matched.add(key)
    if matched != edits.keys():
        raise CorrectionUnavailable(
            "Saved corrections do not match this recording or transcript."
        )
    return replace(transcript, segments=segments), checked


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
        from scitex_sdk.files_below import write_below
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
        marker = job_dir / _CORRECTIONS_EXPECTED
        if old is None and marker.exists():
            raise CorrectionUnavailable("The saved correction file is missing.")
        history = _history(old)
        revision = sum(item["sentence"] == sentence for item in history)
        if revision != expected_revision:
            raise CorrectionConflict("The correction changed. Reopen the sentence.")
        # The SDK already holds the job folder lock. Write the marker before
        # the history so a failed or interrupted write cannot hide saved edits.
        if not marker.exists():
            write_below(job_dir, _CORRECTIONS_EXPECTED, b"1\n")
        return (
            json.dumps({"corrections": [*history, edit]}, ensure_ascii=False) + "\n"
        ).encode()

    update_below(job_dir, CORRECTIONS_FILE, append_edit)
    return edit
