"""Store approved handover text by subject without opening a recording."""

from __future__ import annotations

import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path


class _AlreadyRecorded(Exception):
    """The existing entry is identical, so the file needs no write."""


def append_approved_subject_note(
    directory: Path,
    subject_id: str,
    *,
    recording_id: str,
    started_at: datetime,
    summary: str,
    excerpt: str,
) -> bool:
    """Add one approved passage. Return whether a new entry was written.

    The caller supplies only screened text approved for handover and chooses
    an existing private directory for this subject. Use a stable subject ID
    without personal or customer information.
    Distinct passages can share a recording time. Repeating the same entry
    is safe, including after a partial write of several approved passages.
    """
    try:
        from scitex_sdk.file_versions import update_below
    except ImportError as exc:
        raise RuntimeError(
            "Subject notes require the scitex-audio[server] extra."
        ) from exc

    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", subject_id):
        raise ValueError("Invalid subject ID.")
    if not re.fullmatch(r"[0-9]{1,24}", recording_id):
        raise ValueError("Invalid recording ID.")
    if started_at.utcoffset() is None:
        raise ValueError("Recording time must include its time zone.")
    if not summary.strip() or not excerpt.strip():
        raise ValueError("An approved summary and excerpt are required.")

    root = directory.lstat()
    if not stat.S_ISDIR(root.st_mode) or stat.S_IMODE(root.st_mode) != 0o700:
        raise PermissionError("Subject notes require a private directory (0700).")

    name = f"{subject_id}.txt"
    target = directory / name
    # The SDK preserves the mode of an existing file. Reserve an empty
    # private file first so no note is ever created with the default mode.
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    mode = target.lstat().st_mode
    if not stat.S_ISREG(mode) or stat.S_IMODE(mode) != 0o600:
        raise PermissionError("Subject notes require a private file (0600).")

    instant = started_at.astimezone(timezone.utc).isoformat()
    header = f"録音番号 {recording_id} / 開始時刻 {instant}"
    body = [
        "要約",
        *summary.strip().splitlines(),
        "該当の文",
        *excerpt.strip().splitlines(),
    ]
    entry = header + "\n" + "\n".join("  " + line for line in body)

    def add(old: bytes | None) -> bytes:
        if old is None:
            raise FileNotFoundError(
                "The private subject file disappeared before writing."
            )
        existing = old.decode("utf-8")
        if entry in existing.split("\n\n"):
            raise _AlreadyRecorded
        return (existing + entry + "\n\n").encode("utf-8")

    try:
        update_below(directory, name, add)
    except _AlreadyRecorded:
        return False
    return True
