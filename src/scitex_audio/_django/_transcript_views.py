"""Audio App views for one finished job: transcript, audio, names, minutes, resume.

These sit next to ``views.py`` and use the same project-scoped job manager
(``scitex_audio._rest.project_jobs``). Every response comes from inside the
project's job folder.
"""

from __future__ import annotations

import json
import math
import mimetypes
import re
import subprocess

try:
    from django.conf import settings
    from django.http import FileResponse, HttpResponse, JsonResponse
    from django.views.decorators.csrf import csrf_protect
    from django.views.decorators.http import (
        require_http_methods,
        require_POST,
        require_safe,
    )
except ImportError as exc:  # PS-233: [server] extra
    raise ImportError(
        "scitex_audio._django needs Django. Install with: pip install 'scitex-audio[server]'"
    ) from exc

try:
    from scitex_sdk.file_versions import FileBusy, file_version
    from scitex_sdk.host import AccessError
except ImportError as exc:
    raise ImportError(
        "Audio App transcript views require scitex-audio[server]."
    ) from exc

from .._rest import project_jobs
from .._transcription._corrections import (
    CorrectionConflict,
    latest_corrections,
    save_correction,
    sentence_key,
)
from .._transcription._jobs import JobNotFound
from .._transcription._minutes import speaker_minutes
from .views import _problem, _project

__all__ = [
    "transcript",
    "correction",
    "audio",
    "waveform",
    "speakers",
    "minutes",
    "resume",
]

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
#: Largest slice answered for an open-ended Range request.
_CHUNK = 4 * 1024 * 1024
_MINUTES_MEDIA = {
    "md": "text/markdown; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _jobs_or_error(request, write: bool = False):
    project, error = _project(request, write=write)
    return (None, error) if error else (project_jobs(project), None)


@require_safe
def transcript(request, job_id: str):
    """Segments with machine labels and display names, plus the speaker list."""
    jobs, error = _jobs_or_error(request)
    if error:
        return error
    try:
        raw = jobs.labelled_transcript(job_id)
        names = jobs.speaker_names(job_id)
    except JobNotFound:
        return _problem(404, "transcription not found")
    except FileNotFoundError:
        return _problem(409, "the transcription has not finished")
    labels = []
    for s in raw.segments:
        if s.speaker and s.speaker not in labels:
            labels.append(s.speaker)
    mins = speaker_minutes(raw)
    edits = latest_corrections(jobs.output_dir / job_id)
    recording_version = None
    if edits:
        try:
            recording_version = file_version(jobs.source_path(job_id))
        except (JobNotFound, FileNotFoundError, PermissionError):
            pass
    segments = []
    for index, segment in enumerate(raw.segments):
        row = {
            "start": segment.start,
            "end": segment.end,
            "text": segment.text,
            "label": segment.speaker,
            "p": segment.confidence,
            "low": segment.low_confidence,
        }
        if recording_version is not None:
            edit = edits.get(sentence_key(recording_version, index, segment))
            if edit:
                row["corrected_text"] = edit["text"]
        segments.append(row)
    return JsonResponse({
        "id": job_id,
        "language": raw.language,
        "duration": raw.duration,
        "quality": raw.quality,
        "speakers": [{"label": k, "name": names.get(k, ""), "index": i,
                      "minutes": mins.get(k, 0.0)} for i, k in enumerate(labels)],
        "known_names": jobs.known_speaker_names(),
        "segments": segments,
    }, json_dumps_params={"ensure_ascii": False})  # fmt: skip


def _editor(request) -> str:
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return str(user.get_username())
    if getattr(settings, "SCITEX_APP_MODE", None) == "standalone":
        return "local"
    return ""


@require_http_methods(["GET", "POST"])
@csrf_protect
def correction(request, job_id: str, index: int):
    """Open or edit one sentence through the interactive project workspace."""
    jobs, error = _jobs_or_error(request, write=request.method == "POST")
    if error:
        return error
    editor = _editor(request)
    if not editor:
        return _problem(403, "Sign in to review a correction.")
    try:
        transcript = jobs.labelled_transcript(job_id)
        segment = transcript.segments[index]
        source = jobs.source_path(job_id)
        job_dir = jobs.output_dir / job_id
        key = sentence_key(file_version(source), index, segment)
    except (JobNotFound, IndexError):
        return _problem(404, "sentence not found")
    except (FileNotFoundError, PermissionError):
        return _problem(409, "recording or transcript unavailable")

    try:
        if request.method == "GET":
            edit = latest_corrections(job_dir).get(key)
        else:
            payload = json.loads(request.body)
            if not isinstance(payload, dict):
                return _problem(400, "Send the sentence, revision and correction.")
            if payload.get("sentence") != key:
                raise CorrectionConflict("The sentence changed. Reopen it.")
            edit = save_correction(
                job_dir,
                key,
                expected_revision=payload.get("revision"),
                text=payload.get("text"),
                editor=editor,
            )
    except CorrectionConflict as err:
        return _problem(409, str(err))
    except FileBusy:
        return _problem(503, "Another correction is being saved. Try again.")
    except AccessError:
        return _problem(403, "Correction storage is unavailable for this project.")
    except ValueError as err:
        return _problem(400, str(err))

    response = JsonResponse({
        "sentence": key, "heard": segment.text, "revision": 0, "text": segment.text,
        **(edit or {}),
    })  # fmt: skip
    response["Cache-Control"] = "private, no-store"
    return response


@require_safe
def audio(request, job_id: str):
    """The recording, with HTTP Range support so the player can seek."""
    jobs, error = _jobs_or_error(request)
    if error:
        return error
    try:
        path = jobs.source_path(job_id)
    except (JobNotFound, FileNotFoundError, PermissionError):
        return _problem(404, "audio not found")
    size = path.stat().st_size
    content_type = mimetypes.guess_type(path.name)[0] or ""
    if not content_type.startswith(("audio/", "video/")):
        content_type = "application/octet-stream"  # never a page of ours
    header = request.headers.get("Range")
    if not header:
        resp = FileResponse(open(path, "rb"), content_type=content_type)
        resp["Accept-Ranges"] = "bytes"
        resp["Cache-Control"] = "private, max-age=0"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
    m = _RANGE.match(header)
    first, last = m.groups() if m else ("", "")
    if first == "" and last == "":
        start, end = -1, -1  # malformed -> 416 below
    elif first == "":  # suffix range: the last N bytes
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), int(last) if last else size - 1
    end = min(end, size - 1, start + _CHUNK - 1)
    if start < 0 or start >= size or start > end:
        resp = HttpResponse(status=416)
        resp["Content-Range"] = f"bytes */{size}"
        return resp
    with open(path, "rb") as f:
        f.seek(start)
        body = f.read(end - start + 1)
    resp = HttpResponse(body, status=206, content_type=content_type)
    resp["Accept-Ranges"] = "bytes"
    resp["Content-Range"] = f"bytes {start}-{end}/{size}"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=0"
    return resp


@require_safe
def waveform(request, job_id: str):
    """Return peak amplitudes without buffering the decoded recording."""
    jobs, error = _jobs_or_error(request)
    if error:
        return error
    try:
        path = jobs.source_path(job_id)
        duration = jobs.labelled_transcript(job_id).duration
    except (JobNotFound, FileNotFoundError, PermissionError):
        return _problem(404, "audio not found")
    if not duration or not math.isfinite(duration) or duration <= 0:
        return _problem(422, "audio duration unavailable")
    sample_rate = 8000
    window = math.ceil(duration * sample_rate / 480)
    key = "lavfi.astats.Overall.Peak_level"
    filters = (
        f"aresample={sample_rate},asetnsamples=n={window}:p=0,"
        "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,"
        f"ametadata=print:key={key}:file=-"
    )
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-t", str(duration),
             "-i", str(path), "-map", "0:a:0", "-af", filters, "-f", "null", "-"],
            capture_output=True, text=True, timeout=20, check=True,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return _problem(503, "waveform unavailable")
    peaks = []
    for line in result.stdout.splitlines():
        if line.startswith(key + "="):
            level = min(0.0, float(line.split("=", 1)[1]))
            peaks.append(round(10 ** (level / 20), 4))
    if not peaks:
        return _problem(422, "audio samples unavailable")
    response = JsonResponse({"peaks": peaks})
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
@csrf_protect
def speakers(request, job_id: str):
    """Save speaker names: JSON body ``{"names": {"人A": "渡辺"}}``."""
    jobs, error = _jobs_or_error(request, write=True)
    if error:
        return error
    try:
        names = json.loads(request.body.decode("utf-8") or "{}").get("names")
    except (ValueError, AttributeError):
        names = None
    if not isinstance(names, dict):
        return _problem(400, 'send JSON {"names": {"label": "name"}}')
    try:
        merged = jobs.rename_speakers(job_id, names)
    except JobNotFound:
        return _problem(404, "transcription not found")
    except FileNotFoundError:
        return _problem(409, "the transcription has not finished")
    except ValueError as err:
        return _problem(400, str(err))
    return JsonResponse(
        {"speaker_names": merged}, json_dumps_params={"ensure_ascii": False}
    )


@require_safe
def minutes(request, job_id: str, fmt: str):
    """Download minutes as Markdown or Word."""
    if fmt not in _MINUTES_MEDIA:
        return _problem(404, "unknown format")
    jobs, error = _jobs_or_error(request)
    if error:
        return error
    try:
        data = jobs.minutes(job_id, fmt)
    except JobNotFound:
        return _problem(404, "transcription not found")
    except FileNotFoundError:
        return _problem(409, "the transcription has not finished")
    except ImportError as err:
        return _problem(503, str(err))
    resp = HttpResponse(data, content_type=_MINUTES_MEDIA[fmt])
    resp["Content-Disposition"] = f'attachment; filename="minutes-{job_id[:8]}.{fmt}"'
    return resp


@require_POST
@csrf_protect
def resume(request, job_id: str):
    """Resume an interrupted or failed job."""
    jobs, error = _jobs_or_error(request, write=True)
    if error:
        return error
    try:
        jobs.resume(job_id)
    except JobNotFound:
        return _problem(404, "transcription not found")
    except (RuntimeError, FileNotFoundError, PermissionError) as err:
        return _problem(409, str(err))
    return JsonResponse(jobs.status(job_id), status=202)
