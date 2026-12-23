"""TranscriptionJobs: background run, on-disk status, path safety, file modes."""

import io
import stat
import time

import pytest
import soundfile as sf

from scitex_audio import TranscriptionJobs
from scitex_audio._transcription._jobs import JobNotFound
from scitex_audio._transcription._jobs_ops import ALIVE

from ._synthetic import RecordingWhisper, ToneEngine, make_audio

SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 14, 0)]
TEXTS = ["おはようございます", "本日の議題です", "了解しました"]


def _wav_bytes() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_audio(SCHEDULE), 16000, format="WAV")
    return buf.getvalue()


def _jobs(tmp_path, texts=TEXTS, **kw):
    return TranscriptionJobs(
        tmp_path / "jobs",
        transcribe_options={"model": RecordingWhisper(texts, step=4.0)},
        diarize_options={"engine": ToneEngine()},
        **kw,
    )


@pytest.fixture
def done(tmp_path):
    jobs = _jobs(tmp_path)
    job_id = jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="会議.wav", num_speakers=2)
    jobs.wait(job_id)
    yield jobs, job_id
    jobs.shutdown()


def test_job_finishes_with_full_progress(done):
    # Arrange
    jobs, job_id = done
    # Act
    st = jobs.status(job_id)
    # Assert
    assert (st["state"], st["progress"]) == ("done", 1.0)


def test_result_text_has_speaker_labels(done):
    # Arrange
    jobs, job_id = done
    # Act
    txt = jobs.result(job_id, "txt")
    # Assert
    assert "人A(" in txt


def test_status_reports_quality_and_speakers(done):
    # Arrange
    jobs, job_id = done
    # Act
    st = jobs.status(job_id)
    # Assert
    assert (st["quality"]["status"], st["speakers"]) == ("ok", ["人A", "人B"])


def test_every_job_file_is_private(done):
    # Arrange
    jobs, job_id = done
    # Act
    modes = {stat.S_IMODE(p.stat().st_mode) for p in (jobs.output_dir / job_id).iterdir()}
    # Assert
    assert modes == {0o600}


def test_upload_filename_never_becomes_a_path(done):
    # Arrange
    jobs, job_id = done
    # Act
    names = sorted(p.name for p in (jobs.output_dir / job_id).iterdir())
    # Assert
    assert names == ["input.wav", "raw.json", "status.json", "transcript.json",
                     "transcript.srt", "transcript.txt"]  # fmt: skip


def test_traversal_style_upload_name_keeps_files_in_job_dir(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    # Act
    job_id = jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="../../evil.sh")
    jobs.wait(job_id)
    # Assert
    assert [p.name for p in (tmp_path / "jobs").iterdir() if p.is_dir()] == [job_id]


def test_loop_marks_job_failed_but_keeps_output(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path, texts=["ご視聴ありがとうございました"] * 20)
    # Act
    st = jobs.wait(jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="a.wav"))
    # Assert
    assert (st["state"], st["quality"]["status"], "json" in st["formats"]) == (
        "failed", "loop", True,
    )  # fmt: skip


def test_server_path_is_refused_without_input_roots(tmp_path):
    # Arrange
    src = tmp_path / "a.wav"
    src.write_bytes(_wav_bytes())
    jobs = _jobs(tmp_path)
    # Act
    # Assert
    with pytest.raises(PermissionError):
        jobs.submit(path=src)


def test_server_path_inside_input_root_is_accepted(tmp_path):
    # Arrange
    (tmp_path / "in").mkdir()
    src = tmp_path / "in" / "a.wav"
    src.write_bytes(_wav_bytes())
    jobs = _jobs(tmp_path, input_roots=[tmp_path / "in"])
    # Act
    st = jobs.wait(jobs.submit(path=src))
    # Assert
    assert st["state"] == "done"


def test_server_path_escaping_the_root_is_refused(tmp_path):
    # Arrange
    (tmp_path / "in").mkdir()
    outside = tmp_path / "secret.wav"
    outside.write_bytes(_wav_bytes())
    jobs = _jobs(tmp_path, input_roots=[tmp_path / "in"])
    # Act
    # Assert
    with pytest.raises(PermissionError):
        jobs.submit(path=tmp_path / "in" / ".." / "secret.wav")


def test_oversized_upload_is_rejected_and_cleaned(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path, max_upload_bytes=10)
    # Act
    try:
        jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="a.wav")
        rejected = False
    except ValueError:
        rejected = True
    # Assert
    assert (rejected, [p for p in (tmp_path / "jobs").iterdir() if p.is_dir()]) == (True, [])


def test_unknown_option_is_rejected(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    # Act
    # Assert
    with pytest.raises(ValueError):
        jobs.submit(upload=io.BytesIO(b"x"), filename="a.wav", shell="rm -rf /")


@pytest.mark.parametrize("job_id", ["../etc", "0" * 31, "Z" * 32])
def test_malformed_job_ids_are_not_found(tmp_path, job_id):
    # Arrange
    jobs = _jobs(tmp_path)
    # Act
    # Assert
    with pytest.raises(JobNotFound):
        jobs.status(job_id)


def test_result_format_is_validated(done):
    # Arrange
    jobs, job_id = done
    # Act
    # Assert
    with pytest.raises(ValueError):
        jobs.result(job_id, "../status")


def test_delete_removes_the_job(done):
    # Arrange
    jobs, job_id = done
    # Act
    jobs.delete(job_id)
    # Assert
    assert jobs.list_jobs() == []


def test_list_jobs_returns_statuses(done):
    # Arrange
    jobs, job_id = done
    # Act
    ids = [s["id"] for s in jobs.list_jobs()]
    # Assert
    assert ids == [job_id]


def test_transcript_round_trips_from_job(done):
    # Arrange
    jobs, job_id = done
    # Act
    tr = jobs.transcript(job_id)
    # Assert
    assert [s.speaker for s in tr.segments][:2] == ["人A", "人B"]


class _Watched(TranscriptionJobs):
    """Notes with every state it writes whether the job's sign of life is there; may resume at once."""

    resume_at_once = False

    def _update(self, job_dir, **fields):
        status = super()._update(job_dir, **fields)
        if "state" in fields:
            self.seen = [*getattr(self, "seen", []), (fields["state"], (job_dir / ALIVE).exists())]
        if fields.get("state") == "failed" and self.resume_at_once:
            self.resume_at_once = False
            self.resume(job_dir.name)
        return status


def _watched(tmp_path, texts):
    return _Watched(
        tmp_path / "jobs",
        transcribe_options={"model": RecordingWhisper(texts, step=4.0)},
        diarize_options={"engine": ToneEngine()},
    )


@pytest.mark.parametrize(
    "texts, state", [(TEXTS, "done"), (["ご視聴ありがとうございました"] * 20, "failed")]
)
def test_a_job_says_it_has_ended_only_when_nothing_is_left_to_do(tmp_path, texts, state):
    # Arrange
    jobs = _watched(tmp_path, texts)
    # Act
    jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="a.wav")
    jobs.shutdown()  # waits for the run, so that all it wrote has been noted
    # Assert
    assert jobs.seen[-1] == (state, False)


def test_a_job_resumed_at_once_keeps_its_sign_of_life(tmp_path):
    # Arrange
    jobs = _watched(tmp_path, ["ご視聴ありがとうございました"] * 20)
    jobs.resume_at_once = True
    # Act
    jobs.seen = []
    jobs.submit(upload=io.BytesIO(_wav_bytes()), filename="a.wav")
    end = time.time() + 30
    while [state for state, _ in jobs.seen].count("failed") < 2 and time.time() < end:
        time.sleep(0.02)
    jobs.shutdown()
    # Assert
    assert [alive for state, alive in jobs.seen if state == "running"] == [True, True]

