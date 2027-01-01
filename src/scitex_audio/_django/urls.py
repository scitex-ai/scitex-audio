"""URL patterns relative to where the host mounts the Audio App."""

try:
    from django.urls import path
except ImportError as exc:  # PS-233: [server] extra
    raise ImportError(
        "scitex_audio._django needs Django. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from . import _transcript_views as tv
from . import views

app_name = "audio"

urlpatterns = [
    path("", views.index, name="index"),
    path("transcriptions/", views.create_transcription, name="transcription-create"),
    path(
        "transcriptions/<slug:job_id>/",
        views.transcription_status,
        name="transcription",
    ),
    path(
        "transcriptions/<slug:job_id>/result.<str:fmt>",
        views.transcription_result,
        name="transcription-result",
    ),  # fmt: skip
    path("transcriptions/<slug:job_id>/transcript", tv.transcript, name="transcript"),
    path(
        "transcriptions/<slug:job_id>/corrections/<int:index>",
        tv.correction,
        name="transcription-correction",
    ),
    path("transcriptions/<slug:job_id>/audio", tv.audio, name="transcription-audio"),
    path(
        "transcriptions/<slug:job_id>/waveform",
        tv.waveform,
        name="transcription-waveform",
    ),
    path(
        "transcriptions/<slug:job_id>/speakers",
        tv.speakers,
        name="transcription-speakers",
    ),
    path(
        "transcriptions/<slug:job_id>/minutes.<str:fmt>",
        tv.minutes,
        name="transcription-minutes",
    ),
    path("transcriptions/<slug:job_id>/resume", tv.resume, name="transcription-resume"),
    path("assets/<str:name>", views.asset, name="asset"),
]
