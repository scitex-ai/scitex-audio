"""Audio App transcript endpoints: transcript JSON, ranged audio, names, minutes, resume."""

import json
import shutil

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import Client  # noqa: E402

from scitex_audio._rest import PROJECT_JOBS_DIR

from . import _host  # configures Django first


@pytest.fixture
def finished(request):
    _host.use_fake_models()
    root = _host.new_project(f"t-{request.node.name[:40]}")
    client = Client()
    f = SimpleUploadedFile("定例会議.wav", _host.wav_bytes(), content_type="audio/wav")
    job = client.post(
        f"/transcriptions/?project={root.name}", {"file": f, "num_speakers": "2"}
    )
    job_id = job.json()["id"]
    _host.wait_done(
        lambda: client.get(f"/transcriptions/{job_id}/?project={root.name}").json()
    )
    return client, root.name, job_id


def _get(client, project, job_id, tail, **headers):
    return client.get(f"/transcriptions/{job_id}/{tail}?project={project}", **headers)


def test_transcript_lists_labelled_segments(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    data = _get(client, project, job_id, "transcript").json()
    # Assert
    assert [s["label"] for s in data["speakers"]] == ["人A", "人B"]


def test_upload_name_becomes_the_display_title(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    st = client.get(f"/transcriptions/{job_id}/?project={project}").json()
    # Assert
    assert st["options"]["title"] == "定例会議.wav"


def test_correction_survives_reload_beside_original(finished):
    # Arrange
    client, project, job_id = finished
    url = f"/transcriptions/{job_id}/corrections/0?project={project}"
    edit = client.get(url).json()
    # Act
    response = client.post(
        url,
        data=json.dumps({**edit, "text": "訂正した文"}),
        content_type="application/json",
    )
    segment = _get(client, project, job_id, "transcript").json()["segments"][0]
    # Assert
    assert (response.status_code, segment["text"], segment["corrected_text"]) == (
        200,
        edit["heard"],
        "訂正した文",
    )


def test_correction_rejects_stale_revision(finished):
    # Arrange
    client, project, job_id = finished
    url = f"/transcriptions/{job_id}/corrections/0?project={project}"
    edit = client.get(url).json()
    request = {"data": json.dumps(edit), "content_type": "application/json"}
    client.post(url, **request)
    # Act
    result = client.post(url, **request)
    # Assert
    assert result.status_code == 409


@pytest.mark.parametrize(
    "tail",
    ["transcript", "minutes.docx", "minutes.md", "minutes.txt", "result.txt"],
    ids=["screen", "word", "md", "text", "raw"],
)
def test_review_reports_moved_audio(finished, tail):
    # Arrange
    client, project, job_id = finished
    url = f"/transcriptions/{job_id}/corrections/0?project={project}"
    edit = client.get(url).json()
    client.post(url, data=json.dumps(edit), content_type="application/json")
    source = _host.PROJECT_ROOT / project / PROJECT_JOBS_DIR / job_id / "input.wav"
    source.rename(source.with_name("moved.wav"))
    # Act
    response = _get(client, project, job_id, tail)
    # Assert
    assert (response.status_code, response.json()["error"]) == (
        409,
        "Saved corrections cannot be checked because the recording is unavailable.",
    )


def test_audio_without_range_is_the_whole_file(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = _get(client, project, job_id, "audio")
    body = b"".join(r.streaming_content)
    # Assert
    assert (r.status_code, len(body), r["Accept-Ranges"]) == (
        200,
        len(_host.wav_bytes()),
        "bytes",
    )


def test_audio_range_returns_partial_content(finished):
    # Arrange
    client, project, job_id = finished
    size = len(_host.wav_bytes())
    # Act
    r = _get(client, project, job_id, "audio", HTTP_RANGE="bytes=100-199")
    # Assert
    assert (r.status_code, len(r.content), r["Content-Range"]) == (
        206,
        100,
        f"bytes 100-199/{size}",
    )


def test_audio_suffix_range_returns_the_tail(finished):
    # Arrange
    client, project, job_id = finished
    size = len(_host.wav_bytes())
    # Act
    r = _get(client, project, job_id, "audio", HTTP_RANGE="bytes=-50")
    # Assert
    assert r["Content-Range"] == f"bytes {size - 50}-{size - 1}/{size}"


def test_audio_unsatisfiable_range_is_416(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = _get(client, project, job_id, "audio", HTTP_RANGE="bytes=999999999-")
    # Assert
    assert r.status_code == 416


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="waveform needs ffmpeg")
def test_waveform_reflects_varying_audio_amplitudes(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    peaks = _get(client, project, job_id, "waveform").json()["peaks"]
    # Assert
    assert 1 < len(peaks) <= 480 and 0 <= min(peaks) < max(peaks) <= 1


def _rename(client, project, job_id, names):
    return client.post(f"/transcriptions/{job_id}/speakers?project={project}",
                       data=json.dumps({"names": names}), content_type="application/json")  # fmt: skip


def test_rename_speakers_updates_the_txt_result(finished):
    # Arrange
    client, project, job_id = finished
    _rename(client, project, job_id, {"人A": "渡辺"})
    # Act
    txt = _get(client, project, job_id, "result.txt").content.decode()
    # Assert
    assert "渡辺(" in txt


def test_rename_unknown_label_is_400(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = _rename(client, project, job_id, {"人Z": "誰"})
    # Assert
    assert r.status_code == 400


def test_rename_requires_csrf(finished):
    # Arrange
    _, project, job_id = finished
    strict = Client(enforce_csrf_checks=True)
    # Act
    r = _rename(strict, project, job_id, {"人A": "渡辺"})
    # Assert
    assert r.status_code == 403


def test_transcript_reports_saved_names_and_suggestions(finished):
    # Arrange
    client, project, job_id = finished
    _rename(client, project, job_id, {"人B": "新井"})
    # Act
    data = _get(client, project, job_id, "transcript").json()
    # Assert
    assert ([s["name"] for s in data["speakers"]], data["known_names"]) == (
        ["", "新井"],
        ["新井"],
    )


def test_minutes_md_downloads_with_names(finished):
    # Arrange
    client, project, job_id = finished
    _rename(client, project, job_id, {"人A": "渡辺"})
    # Act
    r = _get(client, project, job_id, "minutes.md")
    # Assert
    assert ("渡辺" in r.content.decode(), r["Content-Disposition"].startswith("attachment")) == (
        True, True,
    )  # fmt: skip


def test_minutes_docx_is_a_word_file(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = _get(client, project, job_id, "minutes.docx")
    # Assert
    assert (r.status_code, r.content[:2]) == (200, b"PK")


def test_minutes_unknown_format_is_404(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = _get(client, project, job_id, "minutes.pdf")
    # Assert
    assert r.status_code == 404


def test_resume_of_a_finished_job_is_409(finished):
    # Arrange
    client, project, job_id = finished
    # Act
    r = client.post(f"/transcriptions/{job_id}/resume?project={project}")
    # Assert
    assert r.status_code == 409


def test_page_ships_the_app_script_and_drop_zone(finished):
    # Arrange
    client, project, _ = finished
    # Act
    html = client.get(f"/?project={project}").content.decode()
    # Assert
    assert ("scitex_audio/audio-app.js" in html, 'id="audio-drop"' in html) == (
        True,
        True,
    )
