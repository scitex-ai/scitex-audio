"""Write calls to the Web API of the standalone server, with its own settings."""

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.test import Client, override_settings

from scitex_audio._rest import _EXECUTOR, PROJECT_JOBS_DIR

from . import _host  # configures Django first

SUBMIT = "/api/v1/audio/transcriptions/submit"
STORE_DIR = ".scitex/audio/runtime/idempotency"


@pytest.fixture
def work(tmp_path):
    """A working directory with one project, served with the shipped settings."""
    from scitex_audio._django import settings as shipped

    _host.use_fake_models()
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "clip.wav").write_bytes(_host.wav_bytes())
    names = [n for n in dir(shipped) if n.startswith("SCITEX_")]
    values = {n: getattr(shipped, n) for n in names}
    values["SCITEX_LOCAL_PROJECT_ROOT"] = str(tmp_path)
    with override_settings(
        ROOT_URLCONF=shipped.ROOT_URLCONF, MIDDLEWARE=shipped.MIDDLEWARE, **values
    ):
        yield tmp_path
        # Every project shares one worker: leave no queued jobs to the next test.
        _EXECUTOR.submit(lambda: None).result(timeout=120)


def _submit(key, **extra):
    return Client().post(
        SUBMIT,
        {"project": "demo", "audio": "clip.wav", **extra},
        HTTP_IDEMPOTENCY_KEY=key,
    )


def _job_count(work):
    folder = work / "demo" / PROJECT_JOBS_DIR
    return len(list(folder.glob("*/status.json")))


def _block_store(work):
    """A file where the folder of the store belongs: nobody can write there."""
    folder = work / STORE_DIR
    folder.parent.mkdir(parents=True)
    folder.write_text("in the way")


def test_submit_with_a_key_is_accepted(work):
    # Arrange
    key = uuid.uuid4().hex
    # Act
    answer = _submit(key)
    # Assert
    assert answer.status_code == 202


def test_same_request_twice_starts_one_job(work):
    # Arrange
    key = uuid.uuid4().hex
    _submit(key)
    # Act
    _submit(key)
    # Assert
    assert _job_count(work) == 1


def test_same_request_twice_gets_the_same_answer(work):
    # Arrange
    key = uuid.uuid4().hex
    first = _submit(key)
    # Act
    second = _submit(key)
    # Assert
    assert second.json() == first.json()


def test_same_request_sent_at_the_same_time_starts_one_job(work):
    # Arrange
    key = uuid.uuid4().hex
    together = Barrier(6)

    def send(_):
        together.wait()
        return _submit(key)

    # Act
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(send, range(6)))
    # Assert
    assert _job_count(work) == 1


def test_same_key_with_other_parameters_is_refused(work):
    # Arrange
    key = uuid.uuid4().hex
    _submit(key)
    # Act
    answer = _submit(key, title="other")
    # Assert
    assert answer.status_code == 409


def test_store_that_cannot_be_written_names_its_folder(work):
    # Arrange
    _block_store(work)
    # Act
    answer = _submit(uuid.uuid4().hex)
    # Assert
    assert str(work / STORE_DIR) in answer.json()["detail"]


def test_store_that_cannot_be_written_starts_no_job(work):
    # Arrange
    _block_store(work)
    # Act
    _submit(uuid.uuid4().hex)
    # Assert
    assert _job_count(work) == 0


def test_a_new_store_still_knows_the_key(work):
    # Arrange
    from scitex_audio._django._idempotency import LocalIdempotencyStore

    LocalIdempotencyStore().put(("local", "op", "k"), "digest", 202, {"job": 1})
    # Act
    found = LocalIdempotencyStore().get(("local", "op", "k"))
    # Assert
    assert found == ("digest", 202, {"job": 1})


def test_records_older_than_a_day_are_removed(work):
    # Arrange
    from scitex_audio._django._idempotency import LocalIdempotencyStore

    store = LocalIdempotencyStore()
    store.put("old", "digest", 202, None)
    record = next((work / STORE_DIR).glob("*.json"))
    day_ago = time.time() - 24 * 3600 - 1
    os.utime(record, (day_ago, day_ago))
    # Act
    store.put("new", "digest", 202, None)
    # Assert
    assert not record.exists()


def test_records_are_private_to_the_user(work):
    # Arrange
    from scitex_audio._django._idempotency import LocalIdempotencyStore

    # Act
    LocalIdempotencyStore().put("k", "digest", 202, None)
    # Assert
    record = next((work / STORE_DIR).glob("*.json"))
    assert record.stat().st_mode & 0o777 == 0o600


def test_records_stay_out_of_a_git_repository(work):
    # Arrange
    import subprocess

    from scitex_audio._django._idempotency import LocalIdempotencyStore

    subprocess.run(["git", "init", "-q", str(work)], check=True)
    LocalIdempotencyStore().put("k", "digest", 202, None)
    # Act
    listing = ["git", "-C", str(work), "status", "--porcelain", "-uall"]
    status = subprocess.run(listing, capture_output=True, text=True, check=True)
    # Assert
    assert "idempotency" not in status.stdout
