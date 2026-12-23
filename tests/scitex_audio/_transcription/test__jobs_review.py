"""Defects found by the review of 2026-12-23, each with the case that showed it."""

import io
import json
import os
import threading
import time

import pytest
import soundfile as sf

from scitex_audio import TranscriptionJobs
from scitex_audio._transcription import speaker_labels, transcribe_folder
from scitex_audio._transcription._audio import load_audio
from scitex_audio._transcription._jobs_ops import ALIVE, SILENT_SECONDS

from ._synthetic import RecordingWhisper, ToneEngine, make_audio

TEXTS = ["おはようございます", "本日の議題です", "了解しました"]


def _wav() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_audio([(0, 4, 0), (4, 6, None), (6, 10, 1)]), 16000, format="WAV")
    return buf.getvalue()


def _jobs(tmp_path, model=None, **kw):
    return TranscriptionJobs(
        tmp_path / "jobs",
        transcribe_options={"model": model or RecordingWhisper(TEXTS, step=4.0)},
        diarize_options={"engine": ToneEngine()},
        **kw,
    )


def _submit(jobs, **options):
    return jobs.submit(upload=io.BytesIO(_wav()), filename="m.wav", **options)


class HeldWhisper(RecordingWhisper):
    """Waits before it decodes, like a model on an hour of audio."""

    def __init__(self):
        super().__init__(TEXTS, step=4.0)
        self.begun, self.go_on = threading.Event(), threading.Event()

    def transcribe(self, samples, **kw):
        self.begun.set()
        self.go_on.wait(10)
        return super().transcribe(samples, **kw)


@pytest.fixture
def held(tmp_path):
    model = HeldWhisper()
    jobs = _jobs(tmp_path, model=model)
    job_id = _submit(jobs)
    model.begun.wait(10)
    yield jobs, job_id, model
    model.go_on.set()
    jobs.shutdown()


# ------------------------------------------------------- 1. never committed
def test_the_job_folder_keeps_itself_out_of_git(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    # Act
    rule = (jobs.output_dir / ".gitignore").read_text()
    # Assert
    assert rule == "*\n"


# --------------------------------------------------- 2. recordings and only them
@pytest.mark.parametrize("name", ["page.html", "list.m3u8", "notes.txt", "noext"])
def test_a_file_that_is_no_recording_is_refused(tmp_path, name):
    # Arrange
    (tmp_path / name).write_text("<script>alert(1)</script>")
    jobs = _jobs(tmp_path, input_roots=[tmp_path])
    # Act
    # Assert
    with pytest.raises(ValueError, match="not a recording"):
        jobs.submit(path=tmp_path / name)


@pytest.mark.parametrize(
    "playlist",
    [
        "#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\n{secret}\n#EXT-X-ENDLIST\n",
        "ffconcat version 1.0\nfile '{secret}'\n",
    ],
    ids=["hls", "concat"],
)
def test_a_playlist_named_mp3_does_not_open_another_recording(tmp_path, playlist):
    # Arrange
    secret = tmp_path / "secret.wav"
    secret.write_bytes(_wav())
    disguised = tmp_path / "talk.mp3"
    disguised.write_text(playlist.format(secret=secret))
    # Act
    # Assert
    with pytest.raises(RuntimeError, match="ffmpeg"):
        load_audio(disguised)


def test_a_host_can_refuse_models_from_paths_and_repositories(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path, named_models_only=True)
    # Act
    # Assert
    with pytest.raises(ValueError, match="name the model"):
        _submit(jobs, model="someone/some-model")


# ------------------------------------------------------------ 3. long recordings
@pytest.fixture
def whisper_cli(tmp_path):
    """A small program in the place of whisper-cli, called as the real one is."""
    program = tmp_path / "whisper-cli"
    program.write_text("#!/bin/sh\necho '[00:00:00.000 --> 00:00:01.000]  hello'\n")
    program.chmod(0o755)
    model = tmp_path / "ggml-small.bin"
    model.write_bytes(b"model")
    given = {"SCITEX_AUDIO_WHISPER_CLI": str(program), "SCITEX_AUDIO_WHISPER_MODEL": str(model)}
    before = {name: os.environ.get(name) for name in given}
    os.environ.update(given)
    yield program
    for name, value in before.items():
        if value is None:
            os.environ.pop(name)
        else:
            os.environ[name] = value


def test_a_whisper_cpp_job_has_no_time_limit(tmp_path, whisper_cli):
    # Arrange
    jobs = TranscriptionJobs(tmp_path / "jobs")
    job_id = _submit(jobs, backend="whisper.cpp", model="small")
    # Act
    jobs.wait(job_id)
    # Assert
    assert jobs.transcript(job_id).meta["timeout"] == 0


# --------------------------------------------------------- 4. no job runs for ever
def test_a_result_that_cannot_be_written_fails_the_job(held):
    # Arrange: something is in the way of the transcript, as a full disk would be
    jobs, job_id, model = held
    (jobs.output_dir / job_id / "transcript.txt").mkdir()
    # Act
    model.go_on.set()
    status = jobs.wait(job_id)
    # Assert
    assert (status["state"], "IsADirectoryError" in status["error"]) == ("failed", True)


def test_a_job_of_a_container_that_is_gone_is_interrupted(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    job_id = _submit(jobs)
    jobs.wait(job_id)
    folder = jobs.output_dir / job_id
    jobs._update(folder, state="running", owner="an-older-container:7")
    (folder / ALIVE).touch()
    past = time.time() - SILENT_SECONDS - 5
    os.utime(folder / ALIVE, (past, past))
    # Act
    state = jobs.status(job_id)["state"]
    # Assert
    assert state == "interrupted"


def test_a_job_of_another_machine_that_shows_life_is_left_alone(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path)
    job_id = _submit(jobs)
    jobs.wait(job_id)
    folder = jobs.output_dir / job_id
    jobs._update(folder, state="running", owner="another-machine:7")
    (folder / ALIVE).touch()
    # Act
    state = jobs.status(job_id)["state"]
    # Assert
    assert state == "running"


def test_a_running_job_can_be_cancelled(held):
    # Arrange
    jobs, job_id, _ = held
    # Act
    jobs.cancel(job_id)
    # Assert
    assert jobs.status(job_id)["state"] == "cancelled"


def test_a_cancelled_job_leaves_no_transcript(held):
    # Arrange
    jobs, job_id, model = held
    jobs.cancel(job_id)
    # Act
    model.go_on.set()
    jobs.shutdown(wait=True)
    # Assert
    left = {p.name for p in (jobs.output_dir / job_id).iterdir()}
    assert left == {"cancel", "input.wav", "partial.jsonl", "status.json"} or left == {
        "cancel",
        "input.wav",
        "status.json",
    }


def test_deleting_a_running_job_removes_the_recording_for_good(held):
    # Arrange
    jobs, job_id, model = held
    # Act
    jobs.delete(job_id)
    model.go_on.set()
    jobs.shutdown(wait=True)
    # Assert
    assert not (jobs.output_dir / job_id).exists()


# -------------------------------------------------------------- 5. whole folders
@pytest.fixture
def recordings(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    return folder


def _folder(recordings, out, texts=TEXTS):
    options = {"model": RecordingWhisper(texts, step=4.0)}
    return transcribe_folder(recordings, out, speakers=False, transcribe_options=options)


def test_a_new_output_folder_may_have_a_dot_in_its_name(tmp_path, recordings):
    # Arrange
    for name in ("a.wav", "b.wav"):
        (recordings / name).write_bytes(_wav())
    # Act
    _folder(recordings, tmp_path / "out.v1")
    # Assert
    assert {p.name for p in (tmp_path / "out.v1").glob("*.json")} == {"a.json", "b.json"}


def test_two_recordings_with_one_stem_give_two_transcripts(tmp_path, recordings):
    # Arrange
    (recordings / "a.wav").write_bytes(_wav())
    (recordings / "a.flac").write_bytes(_wav())
    # Act
    report = _folder(recordings, tmp_path / "out")
    # Assert
    assert (sorted(report["done"]), report["skipped"]) == (["a.flac", "a.wav"], [])


def test_a_transcript_that_failed_is_tried_again(tmp_path, recordings):
    # Arrange
    (recordings / "a.wav").write_bytes(_wav())
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.json").write_text(json.dumps({"quality": {"status": "loop"}}))
    # Act
    report = _folder(recordings, out)
    # Assert
    assert report["done"] == ["a.wav"]


# ---------------------------------------------------------------------- the rest
def test_a_label_style_cannot_ask_for_a_giant_label():
    # Arrange
    style = "{letter}{letter:>30000000}"
    # Act
    (label,) = speaker_labels(1, style)
    # Assert
    assert len(label) < 100


def test_importing_the_project_does_not_queue_earlier_uploads(tmp_path):
    # Arrange
    jobs = _jobs(tmp_path, input_roots=[tmp_path])
    jobs.wait(_submit(jobs))
    (tmp_path / "talk.wav").write_bytes(_wav())
    # Act
    queued = jobs.submit_folder(tmp_path, recursive=True)
    # Assert
    assert len(queued) == 1
