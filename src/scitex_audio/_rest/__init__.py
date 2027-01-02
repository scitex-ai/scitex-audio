#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_rest/__init__.py

"""Web API of scitex-audio, declared through the SciTeX SDK (``scitex.apis``).

The SDK host serves these operations as REST under ``/api/v1/audio/`` and as
hosted MCP tools, and it handles auth, scopes, project access and
idempotency. Each handler calls one :class:`scitex_audio.TranscriptionJobs`
method.

========  =============================================  ==========================
Method    Path                                           Operation
========  =============================================  ==========================
POST      /api/v1/audio/transcriptions/submit               audio.transcriptions.submit
GET       /api/v1/audio/transcriptions                   audio.transcriptions.list
GET       /api/v1/audio/transcriptions/{transcription_id}   audio.transcriptions.get
DELETE    /api/v1/audio/transcriptions/{transcription_id}   audio.transcriptions.delete
========  =============================================  ==========================

Every operation is project-scoped (``project=owner/slug``):

- **Input:** ``audio`` is a path relative to the project, resolved through
  ``ProjectAccess.path``, so it cannot leave the project.
- **Storage:** jobs live in ``<project>/.scitex/audio/runtime/transcriptions/<id>/``,
  and every file has mode 0600.

A submission answers 202 with a job. The client polls ``get`` until ``state`` is
``done``; ``get`` with ``format=txt|srt|json`` also returns the transcript.

Because jobs run in the background, long recordings never block a request.
All projects share one worker, so one heavy job runs at a time.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

# PS-233: scitex-sdk is the optional [server] extra.
# The declaration imports stand alone so the SDK's static reader can prove
# the plugin without executing this module (sdk-web-api-contract).
try:
    from scitex_sdk.app.api_ops import ApiOperation, build_plugin
    from scitex_sdk.app.api_plugin import ApiField, ApiSchema
except ImportError as exc:
    raise ImportError(
        "scitex_audio._rest needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc
try:
    from scitex_sdk.app.api_exec import ApiJob, ApiPage, ApiProblem
except ImportError as exc:
    raise ImportError(
        "scitex_audio._rest needs scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from .._transcription._jobs import JobNotFound, TranscriptionJobs
from ..recording_review import CorrectionUnavailable

__all__ = ["PLUGIN", "OPERATIONS", "PROJECT_JOBS_DIR", "project_jobs", "configure_jobs"]

#: Project-relative job directory. Below ``runtime/``, the part of the project's
#: state that is never committed: recordings and transcripts must not leave with
#: a commit of the whole project.
PROJECT_JOBS_DIR = ".scitex/audio/runtime/transcriptions"

#: One worker shared by every project: transcription is GPU/CPU-heavy.
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stx-audio-api")
_JOBS: dict[Path, TranscriptionJobs] = {}
_DEFAULTS: dict[str, dict] = {"transcribe_options": {}, "diarize_options": {}}

#: API enum (snake_case, API-F001) -> package backend name.
_BACKENDS = {"faster_whisper": "faster-whisper", "whisper_cpp": "whisper.cpp"}


OPERATIONS = (
    ApiOperation(
        "audio",
        "transcriptions",
        "submit",
        "scitex_audio._rest:submit_transcription",
        summary=(
            "Transcribe a project audio file locally (faster-whisper or whisper.cpp) "
            "and optionally label speakers (人A/人B with top-k posteriors). Runs in "
            "the background: answers 202 with a job; poll audio.transcriptions.get."
        ),
        params=(
            ApiField("audio", "string", True, "Project-relative path of the audio file"),
            ApiField("language", "string", False, "Language code such as ja; omit to detect"),
            ApiField("backend", "string", False, "Speech-to-text backend",
                     enum=("faster_whisper", "whisper_cpp")),
            ApiField("model", "string", False, "Model name (default large-v3-turbo)"),
            ApiField("num_speakers", "integer", False, "Known number of speakers"),
            ApiField("diarize", "boolean", False, "Label speakers (implied by num_speakers)"),
            ApiField("top_k", "integer", False, "Speaker posterior entries per segment"),
            ApiField("labels", "string", False, "Speaker label style: ja, en or a {letter} format"),
            ApiField("low_confidence", "number", False, "Flag segments whose top-1 posterior is below this"),
            ApiField("on_loop", "string", False, "Hallucination-loop policy",
                     enum=("raise", "warn", "ignore")),
            ApiField("title", "string", False, "Title used for the minutes"),
            ApiField("webhook", "string", False, "Public http(s) URL that receives the final status"),
        ),  # fmt: skip
        response=ApiSchema("Job", (
            ApiField("id", "string", True, "Transcription job id"),
            ApiField("state", "string", True, "queued, running, done, failed, interrupted or cancelled",
                     enum=("queued", "running", "done", "failed", "interrupted", "cancelled")),
            ApiField("progress", "number", True, "Completed fraction, 0..1"),
        )),
        item=False,
        project_scoped=True,
        compute_cost="heavy",
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "get",
        "scitex_audio._rest:get_transcription",
        summary=(
            "Status of a transcription job (state, stage, progress 0..1, quality "
            "report, speakers). With format=txt|srt|json, also the transcript."
        ),
        params=(
            ApiField("format", "string", False, "Include the transcript (or md minutes)",
                     enum=("txt", "srt", "json", "md")),
        ),  # fmt: skip
        project_scoped=True,
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "list",
        "scitex_audio._rest:list_transcriptions",
        summary="Transcription jobs of the project, newest first.",
        project_scoped=True,
        paginated=True,
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "delete",
        "scitex_audio._rest:delete_transcription",
        summary="Delete a finished transcription job and its files.",
        project_scoped=True,
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "update",
        "scitex_audio._rest:update_transcription",
        summary=(
            "Name the speakers of a finished job after listening, e.g. "
            '{"人A": "渡辺"}. Saved with the job in the project; transcripts and '
            "minutes use the names. An empty name removes a mapping."
        ),
        params=(ApiField("speaker_names", "object", True, "Mapping from speaker label to name"),),
        project_scoped=True,
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "export",
        "scitex_audio._rest:export_transcription",
        summary=(
            "A finished job as minutes (md, docx) or a transcript (txt, srt, json). "
            "Text formats come back in content; docx in content_base64."
        ),
        params=(
            ApiField("format", "string", True, "Output format",
                     enum=("md", "docx", "txt", "srt", "json")),
            ApiField("title", "string", False, "Minutes title"),
        ),  # fmt: skip
        item=True,
        read_only=True,
        project_scoped=True,
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "resume",
        "scitex_audio._rest:resume_transcription",
        summary=(
            "Resume an interrupted or failed job: decoding continues after the last "
            "saved segment, then speakers are labelled again."
        ),
        item=True,
        project_scoped=True,
        compute_cost="heavy",
    ),
    ApiOperation(
        "audio",
        "transcriptions",
        "import",
        "scitex_audio._rest:import_transcriptions",
        summary=(
            "Queue one transcription job per audio file in a project folder "
            "(batch). Takes the same options as submit; returns the queued jobs."
        ),
        params=(
            ApiField("folder", "string", True, "Project-relative folder"),
            ApiField("recursive", "boolean", False, "Include subfolders"),
            ApiField("language", "string", False, "Language code; omit to detect"),
            ApiField("num_speakers", "integer", False, "Known number of speakers"),
            ApiField("diarize", "boolean", False, "Label speakers"),
            ApiField("labels", "string", False, "Speaker label style"),
            ApiField("webhook", "string", False, "Public http(s) URL notified per job"),
        ),  # fmt: skip
        item=False,
        project_scoped=True,
        compute_cost="heavy",
    ),
)

PLUGIN = build_plugin("audio", "SciTeX Audio API", "1", OPERATIONS)


def configure_jobs(
    transcribe_options: dict | None = None, diarize_options: dict | None = None
) -> None:
    """Set host-wide defaults for every project's jobs.

    For example, a GPU host calls
    ``configure_jobs({"device": "cuda", "model": "large-v3-turbo"})`` at
    startup. Job managers that already exist are discarded, so the new
    defaults apply to the next job.
    """
    _DEFAULTS["transcribe_options"] = dict(transcribe_options or {})
    _DEFAULTS["diarize_options"] = dict(diarize_options or {})
    _JOBS.clear()


def project_jobs(project: Any) -> TranscriptionJobs:
    """The job manager of ``project`` (a ``ProjectAccess``), created once."""
    root = project.path(PROJECT_JOBS_DIR)
    if root not in _JOBS:
        _JOBS[root] = TranscriptionJobs(
            root,
            input_roots=[project.path(".")],
            executor=_EXECUTOR,
            transcribe_options=_DEFAULTS["transcribe_options"],
            diarize_options=_DEFAULTS["diarize_options"],
            named_models_only=True,
        )
    return _JOBS[root]


def _job_view(project: Any, status: dict) -> dict:
    # Readers of the project need neither the server's paths nor where results are sent.
    shown = {k: v for k, v in status.items() if k not in ("source_path", "owner")}
    if (shown.get("options") or {}).get("webhook"):
        shown["options"] = {**shown["options"], "webhook": "set"}
    return {**shown, "project": project.id}


def submit_transcription(call) -> ApiJob:
    """Queue a transcription of a project file (202 + job)."""
    if not getattr(call.project, "can_write", False):
        raise ApiProblem(403, "api.forbidden", "write access to the project is required")
    params = dict(call.params)
    audio = call.project.path(params.pop("audio"))
    if not audio.is_file():
        raise ApiProblem(404, "api.not_found", "audio file not found in the project")
    params.pop("project", None)
    if "backend" in params:
        params["backend"] = _BACKENDS[params["backend"]]
    diarize = bool(params.pop("diarize", False))
    if diarize or params.get("num_speakers"):
        params["speakers"] = True
    if params.get("num_speakers") is not None and params["num_speakers"] < 1:
        raise ApiProblem(400, "api.invalid_parameter", "num_speakers must be >= 1")
    jobs = project_jobs(call.project)
    try:
        job_id = jobs.submit(path=audio, **params)
    except (ValueError, PermissionError) as error:
        raise ApiProblem(400, "api.invalid_parameter", str(error)) from error
    return ApiJob(job=_job_view(call.project, jobs.status(job_id)))


def get_transcription(call) -> dict:
    """Status (and optionally the transcript) of one job."""
    jobs = project_jobs(call.project)
    try:
        status = _job_view(call.project, jobs.status(call.id))
        fmt = call.params.get("format")
        if fmt:
            status["format"] = fmt
            if not status.get("formats"):
                status["result"] = None
            else:
                status["result"] = jobs.export(call.id, fmt).decode("utf-8")
    except JobNotFound as error:
        raise ApiProblem(404, "api.not_found", "transcription not found") from error
    except CorrectionUnavailable as error:
        raise ApiProblem(409, "api.conflict", str(error)) from error
    return status


def list_transcriptions(call) -> ApiPage:
    """One page of the project's jobs, newest first."""
    jobs = project_jobs(call.project).list_jobs()
    end = call.offset + (call.limit or len(jobs))
    page = [_job_view(call.project, s) for s in jobs[call.offset:end]]
    return ApiPage(items=page, has_more=end < len(jobs), total=len(jobs))


def delete_transcription(call) -> None:
    """Remove a finished job."""
    if not getattr(call.project, "can_write", False):
        raise ApiProblem(403, "api.forbidden", "write access to the project is required")
    try:
        project_jobs(call.project).delete(call.id)
    except JobNotFound as error:
        raise ApiProblem(404, "api.not_found", "transcription not found") from error
    except RuntimeError as error:
        raise ApiProblem(409, "api.conflict", str(error)) from error
    return None


def _writable(call) -> None:
    if not getattr(call.project, "can_write", False):
        raise ApiProblem(403, "api.forbidden", "write access to the project is required")


def update_transcription(call) -> dict:
    """Save speaker names for a finished job."""
    _writable(call)
    names = call.params.get("speaker_names")
    if not isinstance(names, dict):
        raise ApiProblem(400, "api.invalid_parameter", "speaker_names must be an object")
    jobs = project_jobs(call.project)
    try:
        jobs.rename_speakers(call.id, names)
        return _job_view(call.project, jobs.status(call.id))
    except JobNotFound as error:
        raise ApiProblem(404, "api.not_found", "transcription not found") from error
    except FileNotFoundError as error:
        raise ApiProblem(409, "api.conflict", "the transcription has not finished") from error
    except ValueError as error:
        raise ApiProblem(400, "api.invalid_parameter", str(error)) from error


def export_transcription(call) -> dict:
    """Minutes (md/docx) or a transcript format of a finished job."""
    import base64

    jobs = project_jobs(call.project)
    fmt = call.params["format"]
    try:
        data = jobs.export(call.id, fmt, title=call.params.get("title"))
    except JobNotFound as error:
        raise ApiProblem(404, "api.not_found", "transcription not found") from error
    except CorrectionUnavailable as error:
        raise ApiProblem(409, "api.conflict", str(error)) from error
    except FileNotFoundError as error:
        raise ApiProblem(
            409, "api.conflict", "the transcription has not finished"
        ) from error
    except ImportError as error:
        raise ApiProblem(503, "api.unavailable", str(error)) from error
    if fmt == "docx":
        return {"id": call.id, "format": fmt,
                "content_base64": base64.b64encode(data).decode("ascii")}  # fmt: skip
    return {"id": call.id, "format": fmt, "content": data.decode("utf-8")}


def resume_transcription(call) -> dict:
    """Re-queue an interrupted or failed job; returns its (queued) status."""
    _writable(call)
    jobs = project_jobs(call.project)
    try:
        jobs.resume(call.id)
    except JobNotFound as error:
        raise ApiProblem(404, "api.not_found", "transcription not found") from error
    except RuntimeError as error:
        raise ApiProblem(409, "api.conflict", str(error)) from error
    except (FileNotFoundError, PermissionError) as error:
        raise ApiProblem(409, "api.conflict", str(error)) from error
    return _job_view(call.project, jobs.status(call.id))


def import_transcriptions(call) -> dict:
    """Queue every audio file of a project folder."""
    _writable(call)
    params = dict(call.params)
    params.pop("project", None)
    folder = call.project.path(params.pop("folder"))
    recursive = bool(params.pop("recursive", False))
    if params.pop("diarize", False) or params.get("num_speakers"):
        params["speakers"] = True
    jobs = project_jobs(call.project)
    try:
        ids = jobs.submit_folder(folder, recursive=recursive, **params)
    except (NotADirectoryError, FileNotFoundError) as error:
        raise ApiProblem(404, "api.not_found", str(error)) from error
    except (ValueError, PermissionError) as error:
        raise ApiProblem(400, "api.invalid_parameter", str(error)) from error
    return {"jobs": [_job_view(call.project, jobs.status(i)) for i in ids]}


# EOF
