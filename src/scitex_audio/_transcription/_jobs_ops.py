#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_jobs_ops.py

"""Job operations beyond submit/status: resume, speaker names, minutes, folders.

These methods are mixed into :class:`TranscriptionJobs`; they live here to
keep each module short. Files they add to a job folder:

``raw.json``
    The transcript with machine labels (人A, ...). This is the source that
    every rendered output is rebuilt from.
``speaker_names.json``
    ``{"人A": "渡辺", ...}``, kept in the job folder (and so in the
    project). Renaming rewrites ``transcript.{txt,srt,json}``.
``partial.jsonl``
    One decoded segment per line while a job runs. If the process dies,
    :meth:`resume` continues decoding from the last saved segment.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from ._corrections import (
    CorrectionUnavailable,
    apply_saved_corrections,
    has_saved_corrections,
)
from ._minutes import apply_speaker_names, minutes_bytes
from ._models import Segment, Transcript
from ._writers import format_transcript, save_transcript

__all__ = ["ALIVE", "CANCEL", "JobOpsMixin", "OWNER", "write_private", "read_partial", "AUDIO_SUFFIXES"]

#: This process. Jobs left queued/running by another, dead owner become
#: ``interrupted`` and can be resumed.
OWNER = f"{os.uname().nodename}:{os.getpid()}"

AUDIO_SUFFIXES = {
    ".wav", ".mp3", ".m4a", ".mp4", ".aac", ".flac", ".ogg", ".oga", ".opus",
    ".webm", ".wma", ".mov", ".mkv",
}  # fmt: skip


def write_private(path: Path, data: Union[str, bytes]) -> None:
    """Atomically write ``data`` to ``path`` with mode 0600."""
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)
    os.replace(tmp, path)


def read_partial(path: Path) -> list[Segment]:
    """Segments checkpointed by an interrupted run (a torn last line is dropped)."""
    out: list[Segment] = []
    if not path.is_file():
        return out
    for line in path.read_text("utf-8").splitlines():
        try:
            d = json.loads(line)
            out.append(Segment(float(d["start"]), float(d["end"]), d.get("text", "")))
        except (ValueError, KeyError):
            break
    return out


def _owner_alive(owner: Optional[str]) -> bool:
    if not owner or ":" not in owner:
        return False
    host, pid = owner.rsplit(":", 1)
    if host != os.uname().nodename:
        return True  # another machine or a container before this one: its sign of life decides
    try:
        os.kill(int(pid), 0)
    except (ProcessLookupError, ValueError):
        return False
    except PermissionError:
        return True
    return True


#: Touched while a job is queued or running; older than ``SILENT_SECONDS``, its worker is gone.
ALIVE = "alive"
#: Present once a job was cancelled; the worker looks for it at every segment.
CANCEL = "cancel"
BEAT_SECONDS = 20.0
SILENT_SECONDS = 120.0


class JobOpsMixin:
    """Recovery, resume, speaker naming, minutes and folder submission."""

    def _beat(self) -> None:
        """Keep the sign of life of every active job fresh; needs no free disk space."""
        while True:
            for job_id in list(self._active):
                try:
                    os.utime(self.output_dir / job_id / ALIVE)
                except OSError:
                    continue
            time.sleep(BEAT_SECONDS)

    # -------------------------------------------------------- rendering
    def _names_path(self, job_dir: Path) -> Path:
        return job_dir / "speaker_names.json"

    def _render(self, job_dir: Path, raw: Transcript) -> None:
        names_path = self._names_path(job_dir)
        names = json.loads(names_path.read_text("utf-8")) if names_path.is_file() else {}
        save_transcript(apply_speaker_names(raw, names) if names else raw, job_dir,
                        stem="transcript")  # fmt: skip

    def labelled_transcript(self, job_id: str) -> Transcript:
        """The finished transcript with machine labels (人A ...), before naming."""
        return self._raw(job_id)

    def _raw(self, job_id: str) -> Transcript:
        p = self._job_dir(job_id) / "raw.json"
        if not p.is_file():
            raise FileNotFoundError(f"job {job_id} has no transcript yet")
        return Transcript.from_dict(json.loads(p.read_text("utf-8")))

    # ------------------------------------------------------- recovery
    def _recover_interrupted(self) -> None:
        """Mark jobs whose worker is gone as ``interrupted`` (reading them does it)."""
        self.list_jobs()

    def _checked_status(self, job_dir: Path) -> dict[str, Any]:
        """The stored status; an active job without a living worker becomes ``interrupted``."""
        st = json.loads((job_dir / "status.json").read_text("utf-8"))
        if st.get("state") not in ("queued", "running"):
            return st
        try:
            silent = time.time() - (job_dir / ALIVE).stat().st_mtime
        except FileNotFoundError:
            silent = time.time() - st.get("updated", 0)
        if _owner_alive(st.get("owner")) and silent < SILENT_SECONDS:
            return st
        return self._update(job_dir, state="interrupted", stage="interrupted",
                            error="the process running this job stopped; resume it")  # fmt: skip

    def resume(self, job_id: str) -> str:
        """Re-queue an interrupted or failed job, continuing from its checkpoint.

        Segments decoded before the interruption (``partial.jsonl``) are
        kept, and decoding continues after the last one (faster-whisper).
        Speaker labelling then runs again over the whole recording.
        """
        with self._resume_lock:  # two calls at once must not start it twice
            return self._resume(job_id)

    def _resume(self, job_id: str) -> str:
        job_dir = self._job_dir(job_id)
        st = self.status(job_id)
        if st.get("state") not in ("interrupted", "failed"):
            raise RuntimeError(f"only interrupted or failed jobs can be resumed (state={st.get('state')})")
        inputs = [p for p in job_dir.iterdir() if p.name.startswith("input")]
        source = inputs[0] if inputs else None
        if source is None and st.get("source_path"):
            source = self._allowed_input(st["source_path"])
        if source is None:
            raise FileNotFoundError("the job's audio is no longer available")
        kept = len(read_partial(job_dir / "partial.jsonl"))
        self._update(job_dir, state="queued", stage="queued", owner=self._owner(),
                     resumed_from_segments=kept)  # fmt: skip
        self._start(job_id, job_dir, source, st.get("options", {}), resume=True)
        return job_id

    @staticmethod
    def _owner() -> str:
        return OWNER

    # ---------------------------------------------------- speaker names
    def speaker_names(self, job_id: str) -> dict[str, str]:
        """The job's saved ``{label: name}`` mapping (empty if none)."""
        p = self._names_path(self._job_dir(job_id))
        return json.loads(p.read_text("utf-8")) if p.is_file() else {}

    def rename_speakers(self, job_id: str, names: Mapping[str, str]) -> dict[str, str]:
        """Name speakers of a finished job, e.g. ``{"人A": "渡辺"}``.

        The names are merged into ``speaker_names.json``; an empty name
        removes a mapping. ``transcript.{txt,srt,json}`` are rewritten with the
        names. Returns the full mapping.
        """
        raw = self._raw(job_id)
        labels = {s.speaker for s in raw.segments if s.speaker}
        unknown = set(names) - labels
        if unknown:
            raise ValueError(f"unknown speaker label(s): {sorted(unknown)}; known: {sorted(labels)}")
        job_dir = self._job_dir(job_id)
        merged = {**self.speaker_names(job_id)}
        for label, name in names.items():
            name = str(name).strip()
            if name:
                merged[label] = name[:80]
            else:
                merged.pop(label, None)
        write_private(self._names_path(job_dir), json.dumps(merged, ensure_ascii=False, indent=1))
        self._render(job_dir, raw)
        self._update(job_dir, speaker_names=merged)
        return merged

    def known_speaker_names(self) -> list[str]:
        """Every name given to a speaker in any job here (for suggestions)."""
        names: set[str] = set()
        for st in self.list_jobs():
            names.update((st.get("speaker_names") or {}).values())
        return sorted(names)

    # ---------------------------------------------------------- minutes
    def reviewed_transcript(
        self, job_id: str, *, original: Transcript | None = None
    ) -> tuple[Transcript, list[bool]]:
        """Reviewed text and per-segment flags, with the original speaker labels."""
        folder = self._job_dir(job_id)
        source = None
        if original is None:
            original = self._raw(job_id)
        if has_saved_corrections(folder):
            try:
                source = self.source_path(job_id)
            except (OSError, ValueError) as exc:
                raise CorrectionUnavailable(
                    "Saved corrections cannot be checked because the recording is unavailable."
                ) from exc
        return apply_saved_corrections(folder, original, source=source)

    def minutes(
        self, job_id: str, fmt: str = "md", title: Optional[str] = None
    ) -> bytes:
        """Reviewed meeting minutes of a finished job as Markdown, text or Word."""
        st = self.status(job_id)
        reviewed, _ = self.reviewed_transcript(job_id)
        tr = apply_speaker_names(reviewed, self.speaker_names(job_id))
        title = title or st.get("options", {}).get("title") or st.get("source")
        return minutes_bytes(tr, fmt, title=title)

    def export(self, job_id: str, fmt: str, title: Optional[str] = None) -> bytes:
        """Export reviewed minutes or a transcript, preserving the requested format."""
        if fmt in ("md", "docx"):
            return self.minutes(job_id, fmt, title=title)
        result_path = self.result_path(job_id, fmt)
        if has_saved_corrections(result_path.parent):
            reviewed, checked = self.reviewed_transcript(job_id)
            if any(checked):
                named = apply_speaker_names(reviewed, self.speaker_names(job_id))
                return format_transcript(named, fmt).encode("utf-8")
        return result_path.read_text("utf-8").encode("utf-8")

    # ------------------------------------------------------------ input
    def source_path(self, job_id: str) -> Path:
        """The audio a job transcribes (uploaded copy, or the allowed server file)."""
        job_dir = self._job_dir(job_id)
        for p in job_dir.iterdir():
            if p.name.startswith("input"):
                return p
        st = self.status(job_id)
        if st.get("source_path"):
            return self._allowed_input(st["source_path"])
        raise FileNotFoundError("the job's audio is not available")

    def submit_folder(self, folder: Union[str, Path], recursive: bool = False,
                      **options: Any) -> list[str]:  # fmt: skip
        """Queue one job per audio file in ``folder`` (inside ``input_roots``).

        Files are queued in name order; other files are ignored. Returns the
        job ids.
        """
        root = Path(folder).resolve()
        if not any(root == r or r in root.parents for r in self.input_roots):
            raise PermissionError("folders are only accepted inside the configured input roots")
        if not root.is_dir():
            raise NotADirectoryError(f"not a folder: {root}")
        files = sorted(p for p in (root.rglob("*") if recursive else root.iterdir())
                       if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES
                       and self.output_dir not in p.resolve().parents)  # fmt: skip
        if not files:
            raise FileNotFoundError(f"no audio files in {root}")
        return [self.submit(path=f, **options) for f in files]


# EOF
