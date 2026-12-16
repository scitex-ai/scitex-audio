"""URL patterns relative to where the host mounts the Audio App."""

try:
    from django.urls import path
except ImportError as exc:  # PS-233: [server] extra
    raise ImportError(
        "scitex_audio._django needs Django. "
        "Install with: pip install 'scitex-audio[server]'"
    ) from exc

from . import views

app_name = "audio"

urlpatterns = [
    path("", views.index, name="index"),
    path("transcriptions/", views.create_transcription, name="transcription-create"),
    path("transcriptions/<slug:job_id>/", views.transcription_status, name="transcription"),
    path("transcriptions/<slug:job_id>/result.<str:fmt>", views.transcription_result,
         name="transcription-result"),  # fmt: skip
    path("assets/<str:name>", views.asset, name="asset"),
]
