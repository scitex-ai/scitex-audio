"""The audio Web API plugin: SDK contract and handlers on a real project."""

import stat

import pytest
from scitex_sdk.app.api_exec import ApiCall, ApiCaller, ApiJob, ApiProblem  # noqa: E402
from scitex_sdk.app.api_ops import operations  # noqa: E402
from scitex_sdk.host import AccessError, ProjectAccess  # noqa: E402

from scitex_audio._rest import (  # noqa: E402
    PLUGIN,
    PROJECT_JOBS_DIR,
    delete_transcription,
    get_transcription,
    list_transcriptions,
    submit_transcription,
)

from .._django import _host  # configures Django as a standalone host first

CALLER = ApiCaller(user=None, scopes=("audio:*:write",), via="session", tier="member")


def _op(verb):
    return next(o for o in operations(PLUGIN) if o.verb == verb)


def _call(verb, project, params=None, id=None, limit=0):
    return ApiCall(operation=_op(verb), caller=CALLER, params=dict(params or {}),
                   id=id, project=project, limit=limit)  # fmt: skip


@pytest.fixture
def project(request):
    _host.use_fake_models()
    root = _host.new_project(f"p-{request.node.name[:40]}")
    (root / "rec").mkdir()
    (root / "rec" / "meeting.wav").write_bytes(_host.wav_bytes())
    return ProjectAccess(root.name, root.name, root.resolve(), can_write=True)


def _run(project, **params):
    job = submit_transcription(_call("submit", project, {"audio": "rec/meeting.wav", **params}))
    return job.job["id"]


def test_the_plugin_meets_the_api_contract():
    # Arrange
    from django.test import override_settings
    from scitex_sdk.testing.api_contract import assert_contract

    # Act
    with override_settings(SCITEX_API_PUBLIC_TIER={}):
        outcome = assert_contract(PLUGIN, target="scitex_audio._rest:PLUGIN")
    # Assert
    assert outcome is None


def test_operation_table_lists_four_operations():
    # Arrange
    ops = operations(PLUGIN)
    # Act
    table = sorted((o.method, o.operation_id, o.is_async) for o in ops)
    # Assert
    assert table == [
        ("DELETE", "audio.transcriptions.delete", False),
        ("GET", "audio.transcriptions.get", False),
        ("GET", "audio.transcriptions.list", False),
        ("POST", "audio.transcriptions.submit", True),
    ]


def test_every_operation_is_project_scoped():
    # Arrange
    ops = operations(PLUGIN)
    # Act
    scoped = {o.project_scoped for o in ops}
    # Assert
    assert scoped == {True}


def test_submit_answers_with_a_job(project):
    # Arrange
    call = _call("submit", project, {"audio": "rec/meeting.wav", "num_speakers": 2})
    # Act
    result = submit_transcription(call)
    # Assert
    assert (isinstance(result, ApiJob), result.job["state"], result.job["project"]) == (
        True, "queued", project.id,
    )  # fmt: skip


def test_get_after_completion_returns_txt_with_speakers(project):
    # Arrange
    job_id = _run(project, num_speakers=2)
    _host.wait_done(lambda: get_transcription(_call("get", project, id=job_id)))
    # Act
    st = get_transcription(_call("get", project, {"format": "txt"}, id=job_id))
    # Assert
    assert (st["state"], "人A(" in st["result"]) == ("done", True)


def test_backend_enum_maps_to_package_names(project):
    # Arrange
    job_id = _run(project, backend="faster_whisper")
    # Act
    st = _host.wait_done(lambda: get_transcription(_call("get", project, id=job_id)))
    # Assert
    assert st["options"]["backend"] == "faster-whisper"


def test_jobs_live_in_project_state_dir_with_private_files(project):
    # Arrange
    job_id = _run(project)
    _host.wait_done(lambda: get_transcription(_call("get", project, id=job_id)))
    # Act
    files = list((project.root / PROJECT_JOBS_DIR / job_id).iterdir())
    # Assert
    assert {stat.S_IMODE(f.stat().st_mode) for f in files} == {0o600}


def test_audio_outside_the_project_is_refused(project):
    # Arrange
    call = _call("submit", project, {"audio": "../elsewhere.wav"})
    # Act
    # Assert
    with pytest.raises(AccessError):
        submit_transcription(call)


def test_missing_audio_is_404(project):
    # Arrange
    call = _call("submit", project, {"audio": "rec/none.wav"})
    # Act
    # Assert
    with pytest.raises(ApiProblem, match="not found"):
        submit_transcription(call)


def test_read_only_project_cannot_run(project):
    # Arrange
    ro = ProjectAccess(project.id, project.name, project.root, can_write=False)
    # Act
    # Assert
    with pytest.raises(ApiProblem, match="write access"):
        submit_transcription(_call("submit", ro, {"audio": "rec/meeting.wav"}))


def test_unknown_job_is_404(project):
    # Arrange
    call = _call("get", project, id="0" * 32)
    # Act
    # Assert
    with pytest.raises(ApiProblem, match="not found"):
        get_transcription(call)


def test_list_pages_newest_first(project):
    # Arrange
    first = _run(project)
    _host.wait_done(lambda: get_transcription(_call("get", project, id=first)))
    second = _run(project)
    _host.wait_done(lambda: get_transcription(_call("get", project, id=second)))
    # Act
    page = list_transcriptions(_call("list", project, limit=1))
    # Assert
    assert ([j["id"] for j in page.items], page.has_more, page.total) == ([second], True, 2)


def test_delete_removes_the_job(project):
    # Arrange
    job_id = _run(project)
    _host.wait_done(lambda: get_transcription(_call("get", project, id=job_id)))
    delete_transcription(_call("delete", project, id=job_id))
    # Act
    # Assert
    with pytest.raises(ApiProblem):
        get_transcription(_call("get", project, id=job_id))
