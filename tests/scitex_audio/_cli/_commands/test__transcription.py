"""``scitex-audio transcription`` and folder mode of ``transcribe-audio`` (real subprocesses).

The whisper.cpp backend runs a stand-in ``whisper-cli`` executable, so no
model is downloaded. Jobs go to a temporary ``SCITEX_AUDIO_TRANSCRIPTION_DIR``.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from scitex_audio import recording_review
from scitex_audio._transcription._jobs import TranscriptionJobs


@pytest.fixture
def env(tmp_path):
    cli = tmp_path / "whisper-cli"
    cli.write_text(f"#!{sys.executable}\n"
                   "print('[00:00:00.000 --> 00:00:01.000]  こんにちは')\n"
                   "print('[00:00:01.000 --> 00:00:02.000]  よろしくお願いします')\n")  # fmt: skip
    cli.chmod(0o700)
    model = tmp_path / "ggml-tiny.bin"
    model.write_bytes(b"")
    rec = tmp_path / "rec"
    rec.mkdir()
    for name in ("a.wav", "b.wav"):
        sf.write(rec / name, np.zeros(32000, dtype=np.float32), 16000)
    e = {**os.environ, "SCITEX_AUDIO_TRANSCRIPTION_DIR": str(tmp_path / "jobs"),
         "SCITEX_AUDIO_WHISPER_CLI": str(cli), "SCITEX_AUDIO_WHISPER_MODEL": str(model)}  # fmt: skip
    return e, rec, tmp_path


def _cli(env, *args):
    return subprocess.run([sys.executable, "-m", "scitex_audio", *args], env=env,
                          capture_output=True, text=True, timeout=120)  # fmt: skip


def _submit(e, path):
    out = _cli(e, "transcription", "submit", str(path), "-b", "whisper.cpp", "-m", "tiny",
               "--no-diarize", "--json")  # fmt: skip
    return out, json.loads(out.stdout)


def test_submit_waits_and_reports_done(env):
    # Arrange
    e, rec, _ = env
    # Act
    out, statuses = _submit(e, rec / "a.wav")
    # Assert
    assert (out.returncode, [s["state"] for s in statuses]) == (0, ["done"])


def test_submit_folder_queues_every_recording(env):
    # Arrange
    e, rec, _ = env
    # Act
    _out, statuses = _submit(e, rec)
    # Assert
    assert sorted(s["source"] for s in statuses) == ["a.wav", "b.wav"]


def test_list_shows_submitted_jobs(env):
    # Arrange
    e, rec, _ = env
    _submit(e, rec / "a.wav")
    # Act
    rows = json.loads(_cli(e, "transcription", "list", "--json").stdout)
    # Assert
    assert [r["source"] for r in rows] == ["a.wav"]


def test_show_prints_the_transcript(env):
    # Arrange
    e, rec, _ = env
    job = _submit(e, rec / "a.wav")[1][0]["id"]
    # Act
    out = _cli(e, "transcription", "show", job, "--format", "txt")
    # Assert
    assert out.stdout == "[00:00:00] こんにちは\n[00:00:01] よろしくお願いします\n"


def test_export_reports_moved_recording_without_creating_a_file(env):
    # Arrange
    versions = pytest.importorskip("scitex_sdk.file_versions")
    cli_env, rec, tmp = env
    job_id = _submit(cli_env, rec / "a.wav")[1][0]["id"]
    jobs = TranscriptionJobs(
        Path(cli_env["SCITEX_AUDIO_TRANSCRIPTION_DIR"]), input_roots=[rec]
    )
    source = jobs.source_path(job_id)
    segment = jobs.labelled_transcript(job_id).segments[0]
    sentence = recording_review.sentence_key(versions.file_version(source), 0, segment)
    recording_review.save_correction(
        jobs.output_dir / job_id,
        sentence,
        expected_revision=0,
        text="訂正",
        editor="test",
    )
    source.rename(tmp / "moved.wav")
    output = tmp / "minutes.docx"
    # Act
    result = _cli(
        cli_env, "transcription", "export", job_id, "-f", "docx", "-o", str(output)
    )
    # Assert
    assert (result.returncode, result.stdout, result.stderr.splitlines(), output.exists()) == (
        1, "", ["Error: Saved corrections cannot be checked because the recording is unavailable."], False
    )  # fmt: skip


def test_export_writes_private_markdown_minutes(env):
    # Arrange
    e, rec, tmp = env
    job = _submit(e, rec / "a.wav")[1][0]["id"]
    target = tmp / "minutes.md"
    # Act
    _cli(e, "transcription", "export", job, "-f", "md", "-o", str(target))
    # Assert
    assert (target.read_text().startswith("# a.wav"), oct(target.stat().st_mode & 0o777)) == (
        True, "0o600",
    )  # fmt: skip


def test_rename_speakers_needs_label_equals_name(env):
    # Arrange
    e, rec, _ = env
    job = _submit(e, rec / "a.wav")[1][0]["id"]
    # Act
    out = _cli(e, "transcription", "rename-speakers", job, "人A")
    # Assert
    assert out.returncode == 2


def test_resume_of_a_finished_job_fails(env):
    # Arrange
    e, rec, _ = env
    job = _submit(e, rec / "a.wav")[1][0]["id"]
    # Act
    out = _cli(e, "transcription", "resume", job)
    # Assert
    assert (out.returncode, "interrupted or failed" in out.stderr) == (1, True)


def test_delete_requires_yes(env):
    # Arrange
    e, rec, _ = env
    job = _submit(e, rec / "a.wav")[1][0]["id"]
    # Act
    out = _cli(e, "transcription", "delete", job)
    # Assert
    assert out.returncode == 2


def test_transcribe_audio_folder_mode_writes_outputs_and_minutes(env):
    # Arrange
    e, rec, tmp = env
    out_dir = tmp / "out"
    # Act
    out = _cli(e, "transcribe-audio", str(rec), "-o", str(out_dir), "--minutes", "md")
    # Assert
    assert (out.returncode, sorted(p.name for p in out_dir.iterdir())) == (0, [
        "a.json", "a.md", "a.srt", "a.txt", "b.json", "b.md", "b.srt", "b.txt",
    ])  # fmt: skip


def test_transcribe_audio_folder_needs_out(env):
    # Arrange
    e, rec, _ = env
    # Act
    out = _cli(e, "transcribe-audio", str(rec))
    # Assert
    assert out.returncode == 2
