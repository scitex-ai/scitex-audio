"""HTTP API over TranscriptionJobs (FastAPI TestClient, in-process, no network)."""

import io
import time

import pytest
import soundfile as sf

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from scitex_audio import TranscriptionJobs  # noqa: E402
from scitex_audio.web import create_transcription_router, create_web_app  # noqa: E402

from ._synthetic import RecordingWhisper, ToneEngine, make_audio  # noqa: E402

SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 14, 0)]


def _wav() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_audio(SCHEDULE), 16000, format="WAV")
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    jobs = TranscriptionJobs(
        tmp_path / "jobs",
        input_roots=[tmp_path / "in"],
        transcribe_options={"model": RecordingWhisper(["一つ目", "二つ目", "三つ目"], step=4.0)},
        diarize_options={"engine": ToneEngine()},
    )
    (tmp_path / "in").mkdir()
    with TestClient(create_web_app(jobs)) as c:
        yield c
    jobs.shutdown()


def _submit(client, **data):
    return client.post("/transcriptions", files={"file": ("m.wav", _wav(), "audio/wav")},
                       data=data)  # fmt: skip


def _poll(client, job_id, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = client.get(f"/transcriptions/{job_id}").json()
        if st["state"] not in ("queued", "running"):
            return st
        time.sleep(0.05)
    raise TimeoutError(job_id)


def test_post_returns_202_with_job_id(client):
    # Arrange
    # Act
    r = _submit(client, num_speakers="2")
    # Assert
    assert (r.status_code, len(r.json()["id"])) == (202, 32)


def test_polling_reaches_done(client):
    # Arrange
    job_id = _submit(client, num_speakers="2").json()["id"]
    # Act
    st = _poll(client, job_id)
    # Assert
    assert (st["state"], st["progress"]) == ("done", 1.0)


def test_txt_result_has_speaker_lines(client):
    # Arrange
    job_id = _submit(client, num_speakers="2").json()["id"]
    _poll(client, job_id)
    # Act
    r = client.get(f"/transcriptions/{job_id}/result", params={"format": "txt"})
    # Assert
    assert "[00:00:00] 人A(" in r.text


def test_srt_result_media_type(client):
    # Arrange
    job_id = _submit(client).json()["id"]
    _poll(client, job_id)
    # Act
    r = client.get(f"/transcriptions/{job_id}/result", params={"format": "srt"})
    # Assert
    assert r.headers["content-type"].startswith("application/x-subrip")


def test_json_result_has_segments(client):
    # Arrange
    job_id = _submit(client, diarize="true", labels="en").json()["id"]
    _poll(client, job_id)
    # Act
    body = client.get(f"/transcriptions/{job_id}/result").json()
    # Assert
    assert body["segments"][0]["speaker"] == "Speaker A"


def test_unknown_job_is_404_with_envelope(client):
    # Arrange
    # Act
    r = client.get("/transcriptions/" + "0" * 32)
    # Assert
    assert (r.status_code, r.json()["code"]) == (404, "job-not-found")


def test_bad_result_format_is_422(client):
    # Arrange
    job_id = _submit(client).json()["id"]
    # Act
    r = client.get(f"/transcriptions/{job_id}/result", params={"format": "exe"})
    # Assert
    assert r.status_code == 422


def test_path_outside_input_roots_is_403(client, tmp_path):
    # Arrange
    outside = tmp_path / "x.wav"
    outside.write_bytes(_wav())
    # Act
    r = client.post("/transcriptions", data={"path": str(outside)})
    # Assert
    assert (r.status_code, r.json()["code"]) == (403, "path-not-allowed")


def test_path_inside_input_root_is_accepted(client, tmp_path):
    # Arrange
    src = tmp_path / "in" / "x.wav"
    src.write_bytes(_wav())
    # Act
    r = client.post("/transcriptions", data={"path": str(src)})
    # Assert
    assert _poll(client, r.json()["id"])["state"] == "done"


def test_missing_input_is_400(client):
    # Arrange
    # Act
    r = client.post("/transcriptions", data={"language": "ja"})
    # Assert
    assert r.status_code == 400


def test_unknown_backend_is_422(client):
    # Arrange
    # Act
    r = _submit(client, backend="cloud")
    # Assert
    assert r.status_code == 422


def test_delete_then_404(client):
    # Arrange
    job_id = _submit(client).json()["id"]
    _poll(client, job_id)
    client.delete(f"/transcriptions/{job_id}")
    # Act
    r = client.get(f"/transcriptions/{job_id}")
    # Assert
    assert r.status_code == 404


def test_list_shows_submitted_job(client):
    # Arrange
    job_id = _submit(client).json()["id"]
    _poll(client, job_id)
    # Act
    ids = [j["id"] for j in client.get("/transcriptions").json()]
    # Assert
    assert ids == [job_id]


def test_router_mounts_under_prefix_with_host_dependency(tmp_path):
    # Arrange: a host-side dependency stands in for the Hub's auth
    from fastapi import Depends, FastAPI, HTTPException, Request

    def require_header(request: Request):
        if request.headers.get("x-user") != "alice":
            raise HTTPException(401)

    jobs = TranscriptionJobs(tmp_path / "jobs")
    app = FastAPI()
    app.include_router(create_transcription_router(jobs, prefix="/audio",
                                                   dependencies=[Depends(require_header)]))
    # Act
    with TestClient(app) as c:
        codes = (c.get("/audio/health").status_code,
                 c.get("/audio/health", headers={"x-user": "alice"}).status_code)  # fmt: skip
    jobs.shutdown()
    # Assert
    assert codes == (401, 200)
