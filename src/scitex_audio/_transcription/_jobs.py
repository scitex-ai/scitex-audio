#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_jobs.py

"""Background transcription jobs with on-disk status, for the API and the app.

A long recording takes minutes, so web requests must not run it inline.
:class:`TranscriptionJobs` runs :func:`transcribe_and_diarize` on a worker
thread and keeps everything for a job inside one directory::

    <output_dir>/<job_id>/
        status.json         state, stage, progress, error, quality summary
        input<.ext>         uploaded audio (only for uploads)
        transcript.txt/.srt/.json

Every file is created with mode 0600 and every path is derived from a
validated 32-hex job id under ``output_dir`` — client-supplied names never
become paths. A server-side ``path`` input is accepted only if it resolves
inside one of ``input_roots`` (none by default).

Status lives in ``status.json``, so any process sharing ``output_dir`` can
answer status / result requests.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from concurrent.futures import Executor, ThreadPoolExecutor
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Optional, Union

import scitex_logging as slogging

from .._state_paths import audio_runtime_dir
from ._jobs_ops import (
    ALIVE,
    AUDIO_SUFFIXES,
    CANCEL,
    OWNER,
    JobOpsMixin,
    read_partial,
    write_private,
)
from ._models import Transcript
from ._quality import TranscriptQualityError
from ._webhook import post_webhook, validate_webhook_url
from ._writers import FORMATS

__all__ = ["TranscriptionJobs", "JobNotFound", "transcription_output_dir"]

logger = slogging.getLogger(__name__)

_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
_AUDIO_SUFFIXES = AUDIO_SUFFIXES
_OPTION_KEYS = {
    "language", "backend", "model", "num_speakers", "speakers", "labels",
    "top_k", "low_confidence", "on_loop", "device", "webhook", "title",
}  # fmt: skip
DEFAULT_MAX_UPLOAD_BYTES = 2 * 1024**3


class JobCancelled(Exception):
    """Raised inside a running job once :meth:`TranscriptionJobs.cancel` was called."""


class JobNotFound(KeyError):
    """No job with that id exists under the output directory."""


def transcription_output_dir() -> Path:
    """``$SCITEX_AUDIO_TRANSCRIPTION_DIR`` or ``~/.scitex/audio/runtime/transcriptions``."""
    env = os.environ.get("SCITEX_AUDIO_TRANSCRIPTION_DIR")
    return Path(env).expanduser() if env else audio_runtime_dir() / "transcriptions"


class TranscriptionJobs(JobOpsMixin):
    """Submit, poll and fetch transcription(+speaker) jobs.

    Parameters
    ----------
    output_dir : str or Path, optional
        Root for all job directories (default
        :func:`transcription_output_dir`). Created with mode 0700.
    max_workers : int
        Concurrent jobs (default 1: one GPU / CPU-heavy job at a time;
        later submissions queue).
    input_roots : iterable of path
        Directories from which server-side ``path`` inputs are allowed.
        Empty (default) disables path inputs entirely.
    max_upload_bytes : int
        Upload size limit (default 2 GiB).
    transcribe_options, diarize_options : dict, optional
        Defaults forwarded to :func:`transcribe_and_diarize`
        (e.g. ``{"model": "large-v3-turbo", "device": "cuda"}``).
    executor : concurrent.futures.Executor, optional
        Shared worker pool (e.g. one GPU queue for every project's jobs);
        default: a private pool of ``max_workers`` threads.
    notify : callable, optional
        Called with the final status of every job (done or failed). Use it
        to hook in e-mail, chat or desktop notifications.
    allow_private_webhooks : bool
        Allow a job's ``webhook`` URL to point to loopback or private
        addresses. This is off by default so that a web caller cannot use
        the server to reach internal hosts.
    named_models_only : bool
        Accept a model only by its plain name (``large-v3-turbo``), not as a
        path or a repository. For hosts whose callers are not their admins.
    """

    def __init__(
        self,
        output_dir: Optional[Union[str, Path]] = None,
        max_workers: int = 1,
        input_roots: Iterable[Union[str, Path]] = (),
        max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
        transcribe_options: Optional[dict[str, Any]] = None,
        diarize_options: Optional[dict[str, Any]] = None,
        executor: Optional[Executor] = None,
        notify: Optional[Callable[[dict], None]] = None,
        allow_private_webhooks: bool = False,
        named_models_only: bool = False,
    ):
        self.output_dir = Path(output_dir or transcription_output_dir()).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.output_dir, 0o700)
        if not (self.output_dir / ".gitignore").exists():
            write_private(self.output_dir / ".gitignore", "*\n")  # recordings are never committed
        self.named_models_only = named_models_only
        self._active: set[str] = set()
        self._beating = False
        self._resume_lock = threading.Lock()
        self.input_roots = [Path(r).resolve() for r in input_roots]
        self.max_upload_bytes = max_upload_bytes
        self.transcribe_options = dict(transcribe_options or {})
        self.diarize_options = dict(diarize_options or {})
        self._own_pool = executor is None
        self._pool = executor or ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="stx-stt"
        )
        self._lock = threading.Lock()
        self.notify = notify
        self.allow_private_webhooks = allow_private_webhooks
        self._recover_interrupted()

    # ------------------------------------------------------------ paths
    def _job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not _JOB_ID.match(job_id):
            raise JobNotFound(job_id)
        d = self.output_dir / job_id
        if not (d / "status.json").is_file():
            raise JobNotFound(job_id)
        return d

    def _allowed_input(self, path: Union[str, Path]) -> Path:
        p = Path(path).resolve()
        if not any(p == r or r in p.parents for r in self.input_roots):
            raise PermissionError(
                "server-side paths are only accepted inside the configured input roots"
            )
        if not p.is_file():
            raise FileNotFoundError(f"audio file not found: {p}")
        if p.suffix.lower() not in _AUDIO_SUFFIXES:
            raise ValueError(f"not a recording: {p.name} (accepted: {', '.join(sorted(_AUDIO_SUFFIXES))})")
        return p

    # ----------------------------------------------------------- status
    def _update(self, job_dir: Path, **fields: Any) -> dict[str, Any]:
        with self._lock:
            status_path = job_dir / "status.json"
            st = json.loads(status_path.read_text("utf-8")) if status_path.exists() else {}
            st.update(fields, updated=time.time())
            write_private(status_path, json.dumps(st, ensure_ascii=False, indent=1))
            return st

    def status(self, job_id: str) -> dict[str, Any]:
        """Return the job's status dict (state, stage, progress, ...)."""
        return self._checked_status(self._job_dir(job_id))

    def list_jobs(self) -> list[dict[str, Any]]:
        """Status of every job under ``output_dir``, newest first."""
        out = []
        for d in self.output_dir.iterdir():
            if _JOB_ID.match(d.name) and (d / "status.json").is_file():
                out.append(self._checked_status(d))
        return sorted(out, key=lambda s: s.get("created", 0), reverse=True)

    # ----------------------------------------------------------- submit
    def submit(
        self,
        upload: Optional[BinaryIO] = None,
        filename: Optional[str] = None,
        path: Optional[Union[str, Path]] = None,
        **options: Any,
    ) -> str:
        """Queue a job and return its id immediately.

        Give either ``upload`` (a binary stream, e.g. an HTTP upload; its
        ``filename`` only contributes a known audio suffix) or ``path``
        (server-side file inside ``input_roots``). ``options`` are
        ``language``, ``backend``, ``model``, ``num_speakers``,
        ``speakers`` (bool), ``labels``, ``top_k``, ``low_confidence``,
        ``on_loop``, ``device``, ``title`` (used for minutes) and ``webhook``
        (an http(s) URL that receives the final status as JSON).
        """
        unknown = set(options) - _OPTION_KEYS
        if unknown:
            raise ValueError(f"unknown option(s): {sorted(unknown)}")
        if (upload is None) == (path is None):
            raise ValueError("give exactly one of an upload or a server-side path")
        if self.named_models_only and re.search(r"[/\\\\]", str(options.get("model") or "")):
            raise ValueError("name the model, for example large-v3-turbo; paths and repositories are not accepted here")
        source = self._allowed_input(path) if path is not None else None
        if options.get("webhook"):
            validate_webhook_url(options["webhook"], self.allow_private_webhooks)

        job_id = uuid.uuid4().hex
        job_dir = self.output_dir / job_id
        job_dir.mkdir(mode=0o700)
        try:
            if upload is not None:
                suffix = Path(filename or "").suffix.lower()
                source = job_dir / ("input" + (suffix if suffix in _AUDIO_SUFFIXES else ""))
                self._store_upload(upload, source)
            self._update(job_dir, id=job_id, state="queued", stage="queued", progress=0.0,
                         created=time.time(), options=options, error=None,
                         formats=[], source=source.name, owner=OWNER,
                         source_path=str(source) if path is not None else None)  # fmt: skip
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        self._start(job_id, job_dir, source, options)
        return job_id

    def _store_upload(self, upload: BinaryIO, dest: Path) -> None:
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        written = 0
        with os.fdopen(fd, "wb") as f:
            while chunk := upload.read(1 << 20):
                written += len(chunk)
                if written > self.max_upload_bytes:
                    raise ValueError(f"upload exceeds {self.max_upload_bytes} bytes")
                f.write(chunk)
        if written == 0:
            raise ValueError("empty upload")

    # -------------------------------------------------------------- run
    def _start(self, job_id: str, job_dir: Path, source: Path, options: dict,
               resume: bool = False) -> None:  # fmt: skip
        """Queue the work and keep a sign of life beside it until it ends."""
        (job_dir / CANCEL).unlink(missing_ok=True)
        (job_dir / ALIVE).touch(mode=0o600)
        self._active.add(job_id)
        with self._lock:
            if not self._beating:
                self._beating = True
                threading.Thread(target=self._beat, name="stx-stt-alive", daemon=True).start()
        self._pool.submit(self._run, job_id, job_dir, source, options, resume)

    def _run(self, job_id: str, job_dir: Path, source: Path, options: dict,
             resume: bool = False) -> None:  # fmt: skip
        """The work of one job; whatever goes wrong, the job does not stay "running"."""
        ended = False
        try:
            self._stop_if_cancelled(job_dir)
            self._work(job_id, job_dir, source, options, resume)
            ended = True
        except JobCancelled:
            pass  # cancel() has written the state; what was decoded is dropped
        except Exception as error:  # noqa: BLE001 - e.g. a full disk while writing the result
            if (job_dir / CANCEL).exists() or not job_dir.is_dir():
                return
            logger.exception("transcription job %s failed", job_id)
            try:
                self._finish(job_id, job_dir, state="failed", stage="failed", finished=time.time(),
                             error=f"{type(error).__name__}: {error}")  # fmt: skip
                ended = True
            except OSError:  # not even that can be written: the missing sign of life tells it
                logger.error("job %s: its state could not be written", job_id)
        finally:
            if not ended:  # else it may be resumed already, and the sign of life is the new run's
                self._no_longer_active(job_id, job_dir)

    def _no_longer_active(self, job_id: str, job_dir: Path) -> None:
        self._active.discard(job_id)
        with contextlib.suppress(OSError):
            (job_dir / ALIVE).unlink(missing_ok=True)

    def _finish(self, job_id: str, job_dir: Path, **fields: Any) -> None:
        """Write a job's last state, as the last thing its run does.

        Whoever reads it may resume, move or delete the job at once.
        """
        self._update(job_dir)  # a fresh time: without the sign of life, this one counts
        self._no_longer_active(job_id, job_dir)
        self._update(job_dir, **fields)

    def _stop_if_cancelled(self, job_dir: Path) -> None:
        if (job_dir / CANCEL).exists() or not job_dir.is_dir():
            raise JobCancelled(job_dir.name)

    def cancel(self, job_id: str) -> dict[str, Any]:
        """Stop a queued or running job.

        The state is ``cancelled`` at once. Decoding stops at the next segment
        (faster-whisper); a whisper.cpp run ends by itself and its text is
        dropped. The recording stays until :meth:`delete`.
        """
        job_dir = self._job_dir(job_id)
        if self.status(job_id).get("state") not in ("queued", "running"):
            raise RuntimeError("only queued or running jobs can be cancelled")
        (job_dir / CANCEL).touch(mode=0o600)
        (job_dir / "partial.jsonl").unlink(missing_ok=True)
        return self._update(job_dir, state="cancelled", stage="cancelled", finished=time.time())

    def _work(self, job_id: str, job_dir: Path, source: Path, options: dict,
              resume: bool = False) -> None:  # fmt: skip
        from . import transcribe_and_diarize

        self._update(job_dir, state="running", stage="decoding", started=time.time(),
                     owner=OWNER, error=None)  # fmt: skip
        last = [0.0]

        def progress(stage: str, frac: float) -> None:
            self._stop_if_cancelled(job_dir)
            # transcription 0-60 %, speaker labelling 60-100 %
            overall = 0.6 * frac if stage == "transcribing" else 0.6 + 0.4 * frac
            if overall - last[0] >= 0.01 or frac >= 1.0:
                last[0] = overall
                self._update(job_dir, stage=stage, progress=round(min(overall, 1.0), 3))

        opts = dict(options)
        webhook = opts.pop("webhook", None)
        opts.pop("title", None)
        topts = dict(self.transcribe_options)
        for k in ("backend", "model", "on_loop", "device"):
            if k in opts:
                topts[k] = opts.pop(k)
        partial = job_dir / "partial.jsonl"
        if resume:
            topts["resume_segments"] = read_partial(partial)
        else:
            partial.unlink(missing_ok=True)
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        checkpoint = os.fdopen(fd, "a", encoding="utf-8")

        def on_segment(seg) -> None:  # checkpoint for resume
            self._stop_if_cancelled(job_dir)
            row = {"start": seg.start, "end": seg.end, "text": seg.text}
            checkpoint.write(json.dumps(row, ensure_ascii=False) + "\n")
            checkpoint.flush()

        if topts.get("backend", "faster-whisper") == "faster-whisper":
            topts["on_segment"] = on_segment
        else:
            topts.pop("resume_segments", None)
            # The 120 s of transcribe() are for short voice notes; a job may be an
            # interview of hours. It can be cancelled.
            topts.setdefault("timeout", 0)
        speakers = bool(opts.pop("speakers", False) or opts.get("num_speakers"))
        state, error, tr = "done", None, None
        try:
            tr = transcribe_and_diarize(
                str(source), speakers=speakers, transcribe_options=topts,
                diarize_options=self.diarize_options, progress=progress, **opts,
            )  # fmt: skip
        except JobCancelled:
            raise
        except TranscriptQualityError as e:
            state, error, tr = "failed", str(e), e.transcript
        except Exception as e:  # reported through status, never raised in the worker
            state, error = "failed", f"{type(e).__name__}: {e}"
        finally:
            checkpoint.close()
        self._stop_if_cancelled(job_dir)
        summary: dict[str, Any] = {}
        if tr is not None:
            write_private(job_dir / "raw.json",
                          json.dumps(tr.to_dict(), ensure_ascii=False, indent=1))  # fmt: skip
            self._render(job_dir, tr)
            partial.unlink(missing_ok=True)
            summary = {"quality": tr.quality, "duration": tr.duration,
                       "language": tr.language,
                       "speakers": tr.meta.get("diarization", {}).get("speakers")}  # fmt: skip
        fields = dict(state=state, stage=state, error=error,
                      progress=1.0 if state == "done" else last[0], finished=time.time(),
                      formats=list(FORMATS) if tr is not None else [], **summary)  # fmt: skip
        current = json.loads((job_dir / "status.json").read_text("utf-8"))
        notes = self._announce({**current, **fields}, webhook)
        # One write, so a poller never sees "done" before the notifications.
        self._finish(job_id, job_dir, **fields, **({"notifications": notes} if notes else {}))

    def _announce(self, final: dict, webhook: Optional[str]) -> dict:
        """Call ``notify`` and the job's webhook; return their outcome."""
        notes = {}
        if self.notify is not None:
            try:
                self.notify(final)
                notes["notify"] = "ok"
            except Exception as e:  # a broken notifier must not lose the job
                notes["notify"] = f"failed: {type(e).__name__}: {e}"
        if webhook:
            notes["webhook"] = post_webhook(webhook, final, self.allow_private_webhooks)
        return notes

    # ----------------------------------------------------------- result
    def result_path(self, job_id: str, fmt: str = "json") -> Path:
        """Path of a finished job's ``txt`` / ``srt`` / ``json`` output.

        Raises JobNotFound, ValueError (bad format) or FileNotFoundError
        (job has no output yet).
        """
        if fmt not in FORMATS:
            raise ValueError(f"format must be one of {FORMATS}")
        p = self._job_dir(job_id) / f"transcript.{fmt}"
        if not p.is_file():
            raise FileNotFoundError(f"job {job_id} has no {fmt} output yet")
        return p

    def result(self, job_id: str, fmt: str = "json") -> str:
        """Text of a finished job's output in ``fmt``."""
        return self.result_path(job_id, fmt).read_text("utf-8")

    def transcript(self, job_id: str) -> Transcript:
        """Finished job's output as a :class:`Transcript`."""
        return Transcript.from_dict(json.loads(self.result(job_id, "json")))

    def delete(self, job_id: str) -> None:
        """Remove a job with its recording and transcript; an active job is cancelled first."""
        d = self._job_dir(job_id)
        if self.status(job_id).get("state") in ("queued", "running"):
            self.cancel(job_id)
        for _ in range(5):  # the worker may write its last line meanwhile
            shutil.rmtree(d, ignore_errors=True)
            if not d.exists():
                return
            time.sleep(0.1)
        shutil.rmtree(d)

    def wait(self, job_id: str, timeout: float = 60.0, poll: float = 0.05) -> dict:
        """Block until the job leaves queued/running (for scripts and tests)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            st = self.status(job_id)
            if st.get("state") not in ("queued", "running"):
                return st
            time.sleep(poll)
        raise TimeoutError(f"job {job_id} still running after {timeout}s")

    def shutdown(self, wait: bool = True) -> None:
        """Stop the private worker pool (a shared executor is left running)."""
        if self._own_pool:
            self._pool.shutdown(wait=wait)


# EOF
