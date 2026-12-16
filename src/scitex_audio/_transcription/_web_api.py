#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_transcription/_web_api.py

"""HTTP API for transcription jobs (FastAPI; ``pip install 'scitex-audio[web]'``).

A thin layer over :class:`scitex_audio.TranscriptionJobs` — each endpoint
delegates to one of its methods. Long recordings never block a request:
``POST /transcriptions`` stores the upload, queues a background job and
answers ``202`` with the job id; the client polls the job and then fetches
the result.

======  ==================================  ======================================
Method  Path                                Delegates to
======  ==================================  ======================================
POST    /transcriptions                     ``jobs.submit`` (multipart upload or
                                            server ``path`` inside input roots)
GET     /transcriptions                     ``jobs.list_jobs``
GET     /transcriptions/{id}                ``jobs.status`` (state, stage, progress)
GET     /transcriptions/{id}/result         ``jobs.result`` (``?format=txt|srt|json``)
DELETE  /transcriptions/{id}                ``jobs.delete``
GET     /health                             liveness
======  ==================================  ======================================

Auth follows the ecosystem rule (general skill, HTTP §auth): no auth code
here. Mount the router behind the host's auth — e.g. the Hub's login, or
``dependencies=[Depends(...)]`` — or run the standalone app on 127.0.0.1
behind a reverse proxy. All files stay under the jobs' ``output_dir`` with
mode 0600.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional, Sequence

try:
    from fastapi import APIRouter, FastAPI, File, Form, Query, UploadFile
    from fastapi.responses import JSONResponse, PlainTextResponse
except ImportError as e:  # optional extra
    raise ImportError(
        "the transcription HTTP API needs FastAPI. "
        "Install with: pip install 'scitex-audio[web]'"
    ) from e

from .. import __version__
from ._jobs import JobNotFound, TranscriptionJobs

__all__ = ["create_transcription_router", "create_web_app"]

_MEDIA = {"txt": "text/plain; charset=utf-8", "srt": "application/x-subrip; charset=utf-8"}


def _error(status: int, error: str, code: str, remediation: Optional[str] = None,
           detail: Any = None) -> JSONResponse:  # fmt: skip
    """Ecosystem error envelope (general skill, HTTP §error-envelope)."""
    return JSONResponse(
        status_code=status,
        content={
            "error": error,
            "code": code,
            "detail": detail,
            "remediation": remediation,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )


def _links(prefix: str, job_id: str) -> dict[str, str]:
    base = f"{prefix}/transcriptions/{job_id}"
    return {"status": base, "result": f"{base}/result?format=txt"}


def create_transcription_router(
    jobs: Optional[TranscriptionJobs] = None,
    prefix: str = "",
    dependencies: Optional[Sequence[Any]] = None,
) -> APIRouter:
    """Return an ``APIRouter`` exposing ``jobs`` over HTTP.

    Parameters
    ----------
    jobs : TranscriptionJobs, optional
        Job manager (default: one with the default output dir, no server
        path inputs).
    prefix : str
        Mount prefix (e.g. ``"/audio"``); also used in returned links.
    dependencies : sequence, optional
        FastAPI dependencies applied to every route — the host's auth hook.
    """
    jobs = jobs or TranscriptionJobs()
    router = APIRouter(prefix=prefix, dependencies=list(dependencies or []),
                       tags=["transcriptions"])  # fmt: skip

    @router.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @router.post("/transcriptions", status_code=202)
    def create_transcription(
        file: Optional[UploadFile] = File(None, description="Audio upload"),
        path: Optional[str] = Form(None, description="Server-side file inside input roots"),
        language: Optional[str] = Form(None, description="e.g. ja; empty = auto"),
        backend: str = Form("faster-whisper"),
        model: Optional[str] = Form(None),
        num_speakers: Optional[int] = Form(None, ge=1),
        diarize: bool = Form(False, description="Label speakers (implied by num_speakers)"),
        top_k: int = Form(3, ge=1),
        labels: str = Form("ja"),
        low_confidence: float = Form(0.6, ge=0.0, le=1.0),
        on_loop: str = Form("raise", pattern="^(raise|warn|ignore)$"),
    ):
        if backend not in ("faster-whisper", "whisper.cpp"):
            return _error(422, f"unknown backend {backend!r}", "invalid-option",
                          "use faster-whisper or whisper.cpp")  # fmt: skip
        options = {k: v for k, v in {
            "language": language or None, "backend": backend, "model": model,
            "num_speakers": num_speakers, "speakers": diarize or bool(num_speakers),
            "top_k": top_k, "labels": labels, "low_confidence": low_confidence,
            "on_loop": on_loop,
        }.items() if v is not None}  # fmt: skip
        try:
            job_id = jobs.submit(
                upload=file.file if file is not None else None,
                filename=file.filename if file is not None else None,
                path=path or None,
                **options,
            )
        except PermissionError as e:
            return _error(403, str(e), "path-not-allowed",
                          "upload the file instead, or configure input_roots")  # fmt: skip
        except FileNotFoundError as e:
            return _error(404, str(e), "audio-not-found")
        except ValueError as e:
            return _error(400, str(e), "invalid-request",
                          "send a multipart 'file' or a 'path', not both")  # fmt: skip
        return {"id": job_id, "state": "queued", "links": _links(prefix, job_id)}

    @router.get("/transcriptions")
    def list_transcriptions() -> list[dict]:
        return jobs.list_jobs()

    @router.get("/transcriptions/{job_id}")
    def get_transcription(job_id: str):
        try:
            return {**jobs.status(job_id), "links": _links(prefix, job_id)}
        except JobNotFound:
            return _error(404, f"no transcription job {job_id}", "job-not-found")

    @router.get("/transcriptions/{job_id}/result")
    def get_transcription_result(
        job_id: str, format: str = Query("json", pattern="^(txt|srt|json)$")
    ):
        try:
            text = jobs.result(job_id, format)
        except JobNotFound:
            return _error(404, f"no transcription job {job_id}", "job-not-found")
        except FileNotFoundError:
            st = jobs.status(job_id)
            return _error(409, f"job is {st.get('state')}; no result yet", "job-not-finished",
                          "poll GET /transcriptions/{id} until state is done",
                          {"state": st.get("state"), "error": st.get("error")})  # fmt: skip
        if format == "json":
            return PlainTextResponse(text, media_type="application/json")
        return PlainTextResponse(text, media_type=_MEDIA[format])

    @router.delete("/transcriptions/{job_id}", status_code=204)
    def delete_transcription(job_id: str):
        try:
            jobs.delete(job_id)
        except JobNotFound:
            return _error(404, f"no transcription job {job_id}", "job-not-found")
        except RuntimeError as e:
            return _error(409, str(e), "job-active", "wait until the job finishes")
        return None

    return router


def create_web_app(jobs: Optional[TranscriptionJobs] = None) -> FastAPI:
    """Standalone app: ``uvicorn --factory scitex_audio.web:create_web_app``.

    Bind to 127.0.0.1 or put it behind an authenticating reverse proxy;
    the app itself performs no authentication.
    """
    app = FastAPI(title="scitex-audio HTTP API", version=__version__)
    app.include_router(create_transcription_router(jobs))
    return app


# EOF
