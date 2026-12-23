"""Job operations: speaker names, minutes, resume after interruption, folders, notify."""

import io
import json
import os

import pytest
import soundfile as sf

from scitex_audio import TranscriptionJobs
from scitex_audio._transcription._jobs_ops import read_partial

from ._synthetic import RecordingWhisper, ToneEngine, make_audio

SCHEDULE = [(0, 4, 0), (4, 6, None), (6, 10, 1), (10, 14, 0)]
TEXTS = ["おはようございます", "本日の議題です", "了解しました"]


def _wav() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_audio(SCHEDULE), 16000, format="WAV")
    return buf.getvalue()


def _jobs(tmp_path, model=None, **kw):
    return TranscriptionJobs(
        tmp_path / "jobs",
        transcribe_options={"model": model or RecordingWhisper(TEXTS, step=4.0)},
        diarize_options={"engine": ToneEngine()},
        **kw,
    )


@pytest.fixture
def done(tmp_path):
    jobs = _jobs(tmp_path)
    job_id = jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav", num_speakers=2,
                         title="定例会議")  # fmt: skip
    jobs.wait(job_id)
    yield jobs, job_id
    jobs.shutdown()


def test_rename_rewrites_the_txt_transcript(done):
    # Arrange
    jobs, job_id = done
    # Act
    jobs.rename_speakers(job_id, {"人A": "渡辺"})
    # Assert
    assert "渡辺(" in jobs.result(job_id, "txt")


def test_rename_is_persisted_and_merged(done):
    # Arrange
    jobs, job_id = done
    jobs.rename_speakers(job_id, {"人A": "渡辺"})
    # Act
    jobs.rename_speakers(job_id, {"人B": "新井"})
    # Assert
    assert jobs.speaker_names(job_id) == {"人A": "渡辺", "人B": "新井"}


def test_empty_name_removes_a_mapping(done):
    # Arrange
    jobs, job_id = done
    jobs.rename_speakers(job_id, {"人A": "渡辺"})
    # Act
    names = jobs.rename_speakers(job_id, {"人A": ""})
    # Assert
    assert names == {}


def test_unknown_label_is_rejected(done):
    # Arrange
    jobs, job_id = done
    # Act
    # Assert
    with pytest.raises(ValueError, match="unknown speaker"):
        jobs.rename_speakers(job_id, {"人Z": "誰か"})


def test_known_names_are_collected_across_jobs(done):
    # Arrange
    jobs, job_id = done
    jobs.rename_speakers(job_id, {"人A": "渡辺", "人B": "新井"})
    # Act
    names = jobs.known_speaker_names()
    # Assert
    assert names == ["新井", "渡辺"]


def test_minutes_use_names_and_title(done):
    # Arrange
    jobs, job_id = done
    jobs.rename_speakers(job_id, {"人A": "渡辺"})
    # Act
    md = jobs.minutes(job_id, "md").decode("utf-8")
    # Assert
    assert (md.startswith("# 定例会議"), "渡辺" in md) == (True, True)


def test_dead_owner_job_becomes_interrupted(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    job_id = jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav")
    jobs.wait(job_id)
    jobs._update(jobs.output_dir / job_id, state="running", owner=f"{os.uname().nodename}:999999")
    jobs.shutdown()
    # Act
    reopened = _jobs(tmp_path)
    # Assert
    assert reopened.status(job_id)["state"] == "interrupted"


def test_resume_continues_after_the_checkpoint(tmp_path):
    # Arrange: an interrupted job with two decoded segments checkpointed
    jobs = _jobs(tmp_path)
    job_id = jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav")
    jobs.wait(job_id)
    job_dir = jobs.output_dir / job_id
    (job_dir / "partial.jsonl").write_text(
        json.dumps({"start": 0.0, "end": 4.0, "text": "前半その1"}, ensure_ascii=False) + "\n"
        + json.dumps({"start": 4.0, "end": 8.0, "text": "前半その2"}, ensure_ascii=False) + "\n"
    )  # fmt: skip
    jobs._update(job_dir, state="interrupted")
    model = RecordingWhisper(["後半"], step=4.0)
    resumed = _jobs(tmp_path, model=model)
    # Act
    resumed.resume(job_id)
    resumed.wait(job_id)
    texts = [s.text for s in resumed.transcript(job_id).segments]
    # Assert
    assert (texts, model.calls[0]["n_samples"]) == (["前半その1", "前半その2", "後半"], 6 * 16000)


def test_resume_refuses_a_finished_job(done):
    # Arrange
    jobs, job_id = done
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="interrupted or failed"):
        jobs.resume(job_id)


def test_checkpoint_file_is_removed_after_success(done):
    # Arrange
    jobs, job_id = done
    # Act
    leftover = (jobs.output_dir / job_id / "partial.jsonl").exists()
    # Assert
    assert leftover is False


def test_read_partial_drops_a_torn_last_line(tmp_path):
    # Arrange
    p = tmp_path / "partial.jsonl"
    p.write_text('{"start": 0, "end": 1, "text": "a"}\n{"start": 1, "en')
    # Act
    segs = read_partial(p)
    # Assert
    assert [s.text for s in segs] == ["a"]


def test_submit_folder_queues_each_audio_file(tmp_path):
    # Arrange
    rec = tmp_path / "rec"
    rec.mkdir()
    for name in ("b.wav", "a.wav", "notes.txt"):
        (rec / name).write_bytes(_wav() if name.endswith(".wav") else b"x")
    jobs = _jobs(tmp_path, input_roots=[tmp_path])
    # Act
    ids = jobs.submit_folder(rec)
    sources = [jobs.wait(i)["source"] for i in ids]
    # Assert
    assert sources == ["a.wav", "b.wav"]


def test_submit_folder_outside_roots_is_refused(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path, input_roots=[tmp_path / "allowed"])
    # Act
    # Assert
    with pytest.raises(PermissionError):
        jobs.submit_folder(tmp_path)


def test_notify_receives_the_final_status(tmp_path):
    # Arrange
    seen = []
    jobs = _jobs(tmp_path, notify=seen.append)
    # Act
    job_id = jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav")
    st = jobs.wait(job_id)
    # Assert
    assert ([s["id"] for s in seen], st["notifications"]) == ([job_id], {"notify": "ok"})


def test_private_webhook_is_refused_at_submit(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    # Act
    # Assert
    with pytest.raises(ValueError, match="non-public"):
        jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav", webhook="http://127.0.0.1/x")


def test_source_path_returns_the_uploaded_copy(done):
    # Arrange
    jobs, job_id = done
    # Act
    src = jobs.source_path(job_id)
    # Assert
    assert src.name == "input.wav"
