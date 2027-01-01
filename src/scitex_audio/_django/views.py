"""Audio App views: upload a recording, watch progress, download the transcript.

Every view resolves the project through ``scitex_sdk.host.project_access``,
so the host's login and project permissions apply. Jobs live in the same
project directory the Web API uses (``scitex_audio._rest.project_jobs``),
which means a job started in the page can be polled through the API and the
other way round.
"""

from __future__ import annotations

try:
    from django.http import HttpResponse, JsonResponse
    from django.shortcuts import render
    from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
    from django.views.decorators.http import require_POST, require_safe
    from scitex_sdk.host import AccessError, CapabilityUnavailable, project_access
    from scitex_sdk.ui.branding import shell_context
except ImportError as exc:  # PS-233: [server] extra
    raise ImportError(
        "scitex_audio._django needs Django and scitex-sdk. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from .. import __version__, web
from .._rest import project_jobs
from .._transcription._jobs import JobNotFound
from .._transcription._writers import FORMATS
from ..recording_review import CorrectionUnavailable

_MEDIA = {
    "txt": "text/plain; charset=utf-8",
    "srt": "application/x-subrip; charset=utf-8",
    "json": "application/json",
}
_BACKENDS = ("faster-whisper", "whisper.cpp")

# The Audio App fills only the module pane; the shell's AI / files / viewer
# panes stay closed (as in scitex-stats). Left visible, the standalone shell
# renders the AI pane without its hub styling.
SHELL_PANES = {"ai": "unused", "files": "unused", "viewer": "unused"}


def _problem(status: int, message: str) -> JsonResponse:
    return JsonResponse({"error": message, "status": status}, status=status)


def _project(request, write: bool = False):
    """``(project, None)`` or ``(None, error response)``."""
    try:
        return project_access(request, write=write, remember=not write), None
    except AccessError as error:
        return None, _problem(getattr(error, "status", 403), str(error))
    except CapabilityUnavailable as error:
        return None, _problem(503, str(error) or "project access is unavailable")


def _options(post) -> dict:
    """Form fields -> TranscriptionJobs options (validated)."""
    opts: dict = {}
    if post.get("language") and post["language"] != "auto":
        opts["language"] = post["language"]
    backend = post.get("backend") or "faster-whisper"
    if backend not in _BACKENDS:
        raise ValueError(f"backend must be one of {_BACKENDS}")
    opts["backend"] = backend
    if post.get("model"):
        opts["model"] = post["model"]
    if post.get("num_speakers"):
        n = int(post["num_speakers"])
        if n < 1:
            raise ValueError("num_speakers must be >= 1")
        opts["num_speakers"] = n
    opts["speakers"] = bool(post.get("diarize")) or "num_speakers" in opts
    if post.get("top_k"):
        opts["top_k"] = int(post["top_k"])
    if post.get("labels"):
        opts["labels"] = post["labels"]
    if post.get("title"):
        opts["title"] = post["title"][:200]
    return opts


@require_safe
@ensure_csrf_cookie
def index(request):
    """Upload form and the project's transcription jobs."""
    project, error = _project(request)
    if error:
        return error
    return render(request, "scitex_audio/index.html", {
        **shell_context("Audio", panes=SHELL_PANES),
        "project": project,
        "jobs": project_jobs(project).list_jobs(),
        "formats": FORMATS,
        "app_version": __version__,
    })  # fmt: skip


@require_POST
@csrf_protect
def create_transcription(request):
    """Store the uploaded recording and queue a job (202 + job status)."""
    project, error = _project(request, write=True)
    if error:
        return error
    upload = request.FILES.get("file")
    if upload is None:
        return _problem(400, "attach an audio file as 'file'")
    jobs = project_jobs(project)
    try:
        opts = _options(request.POST)
        opts.setdefault("title", upload.name[:200])  # display name; never used as a path
        job_id = jobs.submit(upload=upload, filename=upload.name, **opts)
    except ValueError as err:
        return _problem(400, str(err))
    return JsonResponse(jobs.status(job_id), status=202)


@require_safe
def transcription_status(request, job_id: str):
    """State, stage, progress and quality of one job (polled by the page)."""
    project, error = _project(request)
    if error:
        return error
    try:
        return JsonResponse(project_jobs(project).status(job_id))
    except JobNotFound:
        return _problem(404, "transcription not found")


@require_safe
def transcription_result(request, job_id: str, fmt: str):
    """Download the transcript as txt, srt or json."""
    project, error = _project(request)
    if error:
        return error
    if fmt not in FORMATS:
        return _problem(404, "unknown format")
    try:
        data = project_jobs(project).export(job_id, fmt)
    except JobNotFound:
        return _problem(404, "transcription not found")
    except CorrectionUnavailable as err:
        return _problem(409, str(err))
    except FileNotFoundError:
        return _problem(409, "the transcription has not finished")
    response = HttpResponse(data, content_type=_MEDIA[fmt])
    response["Content-Disposition"] = (
        f'attachment; filename="transcript-{job_id[:8]}.{fmt}"'
    )
    return response


@require_safe
def asset(request, name: str):
    """Browser recording / waveform JavaScript shipped by scitex-audio."""
    try:
        body = web.browser_asset(name)
    except ValueError:
        return _problem(404, "unknown asset")
    return HttpResponse(body, content_type="text/javascript; charset=utf-8")
