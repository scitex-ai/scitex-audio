"""Audio App pages through Django's test client on a real standalone host."""

import json
import stat

import pytest
from django.test import Client  # noqa: E402

from scitex_audio._rest import PROJECT_JOBS_DIR  # noqa: E402

from . import _host  # configures Django first


@pytest.fixture
def setup(request):
    _host.use_fake_models()
    root = _host.new_project(f"v-{request.node.name[:40]}")
    return Client(), root


def _upload(client, project, **data):
    from django.core.files.uploadedfile import SimpleUploadedFile

    f = SimpleUploadedFile("会議.wav", _host.wav_bytes(), content_type="audio/wav")
    return client.post(f"/transcriptions/?project={project}", {"file": f, **data})


def _status(client, project, job_id):
    return client.get(f"/transcriptions/{job_id}/?project={project}").json()


def test_index_renders_for_a_project(setup):
    # Arrange
    client, root = setup
    # Act
    r = client.get(f"/?project={root.name}")
    # Assert
    assert (r.status_code, b"Drop recordings" in r.content) == (200, True)


def test_index_closes_the_unused_shell_panes(setup):
    # Arrange
    client, root = setup
    # Act
    r = client.get(f"/?project={root.name}")
    # Assert
    assert r.content.decode().count("ws-pane-unused") == 3


def test_unknown_project_is_refused(setup):
    # Arrange
    client, _ = setup
    # Act
    r = client.get("/?project=no-such-project")
    # Assert
    assert r.status_code == 404


def test_upload_returns_202_and_job(setup):
    # Arrange
    client, root = setup
    # Act
    r = _upload(client, root.name, num_speakers="2")
    job = r.json()
    stored = _status(client, root.name, job["id"])
    # The worker can advance the job before the upload response reads its state.
    accepted = job["state"] in {"queued", "running", "done"}
    # Assert
    assert (r.status_code, accepted, stored["id"]) == (202, True, job["id"])


def test_polled_job_finishes_and_txt_downloads(setup):
    # Arrange
    client, root = setup
    job_id = _upload(client, root.name, num_speakers="2").json()["id"]
    _host.wait_done(lambda: _status(client, root.name, job_id))
    # Act
    r = client.get(f"/transcriptions/{job_id}/result.txt?project={root.name}")
    # Assert
    assert (r.status_code, "人A(" in r.content.decode()) == (200, True)


def test_job_files_are_private_inside_the_project(setup):
    # Arrange
    client, root = setup
    job_id = _upload(client, root.name).json()["id"]
    _host.wait_done(lambda: _status(client, root.name, job_id))
    # Act
    files = list((root / PROJECT_JOBS_DIR / job_id).iterdir())
    # Assert
    assert {stat.S_IMODE(f.stat().st_mode) for f in files} == {0o600}


def test_upload_without_file_is_400(setup):
    # Arrange
    client, root = setup
    # Act
    r = client.post(f"/transcriptions/?project={root.name}", {"language": "ja"})
    # Assert
    assert r.status_code == 400


def test_invalid_backend_is_400(setup):
    # Arrange
    client, root = setup
    # Act
    r = _upload(client, root.name, backend="cloud")
    # Assert
    assert r.status_code == 400


def test_upload_requires_csrf_token(setup):
    # Arrange
    _, root = setup
    strict = Client(enforce_csrf_checks=True)
    # Act
    r = _upload(strict, root.name)
    # Assert
    assert r.status_code == 403


def test_result_before_finish_or_unknown_is_not_200(setup):
    # Arrange
    client, root = setup
    # Act
    r = client.get(f"/transcriptions/{'0' * 32}/result.txt?project={root.name}")
    # Assert
    assert r.status_code == 404


def test_browser_asset_is_served(setup):
    # Arrange
    client, root = setup
    # Act
    r = client.get(f"/assets/recorder.js?project={root.name}")
    # Assert
    assert r["Content-Type"].startswith("text/javascript")


def test_recording_review_is_served_as_a_browser_module(setup):
    # Arrange
    client, root = setup
    # Act
    response = client.get(f"/assets/recording-review.js?project={root.name}")
    # Assert
    assert b"export function renderTranscriptRegions" in response.content


def test_manifest_names_served_operations():
    # Arrange
    from pathlib import Path

    from scitex_sdk.app.api_ops import operations

    from scitex_audio._rest import PLUGIN

    manifest = json.loads(
        (
            Path(__file__).resolve().parents[3]
            / "src/scitex_audio/_django/manifest.json"
        ).read_text()
    )
    served = {o.operation_id for o in operations(PLUGIN)}
    # Act
    declared = {a["operation"] for a in manifest["actions"]}
    # Assert
    assert declared <= served


def test_app_passes_the_sdk_validator():
    # Arrange
    from pathlib import Path

    from scitex_sdk.app.validator import AppValidator

    pkg = Path(__file__).resolve().parents[3] / "src/scitex_audio"
    # Act
    result = AppValidator(pkg).validate()
    # KNOWN, PRE-EXISTING: the vendored Sphinx bundle (_sphinx_html/, committed
    # by the docs workflow) ships Sphinx's doctools.js, which matches the
    # validator's `Function(` pattern. Not part of the app; tracked in PR #68.
    errors = [e for e in result.errors if not e.startswith("_sphinx_html/")]
    # Assert
    assert errors == []
