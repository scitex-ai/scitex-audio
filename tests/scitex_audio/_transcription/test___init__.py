"""transcribe_folder (batch, skip-existing, minutes) and transcribe_audio resume hooks."""

import numpy as np
import soundfile as sf

from scitex_audio import Segment, transcribe_audio, transcribe_folder

from ._synthetic import RecordingWhisper, ToneEngine, make_audio

SILENCE = np.zeros(16000 * 10, dtype=np.float32)


def _folder(tmp_path, names=("a.wav", "b.wav")):
    rec = tmp_path / "rec"
    rec.mkdir()
    for n in names:
        sf.write(rec / n, make_audio([(0, 4, 0), (4, 8, 1)]), 16000)
    (rec / "readme.txt").write_text("not audio")
    return rec


def _kwargs(texts=("一つ目", "二つ目")):
    return {"transcribe_options": {"model": RecordingWhisper(list(texts), step=4.0)},
            "diarize_options": {"engine": ToneEngine()}, "num_speakers": 2}  # fmt: skip


def test_on_segment_sees_every_decoded_segment():
    # Arrange
    seen = []
    # Act
    transcribe_audio(SILENCE, model=RecordingWhisper(["一", "二", "三"]), on_segment=seen.append)
    # Assert
    assert [s.text for s in seen] == ["一", "二", "三"]


def test_resume_segments_are_kept_and_decoding_restarts_after_them():
    # Arrange
    model = RecordingWhisper(["後半"])
    done = [Segment(0.0, 6.0, "前半")]
    # Act
    tr = transcribe_audio(SILENCE, model=model, resume_segments=done)
    # Assert
    assert ([(s.start, s.text) for s in tr.segments], model.calls[0]["n_samples"]) == (
        [(0.0, "前半"), (6.0, "後半")], 4 * 16000,
    )  # fmt: skip


def test_detected_language_is_recorded():
    # Arrange
    model = RecordingWhisper(["hello"], language="en")
    # Act
    tr = transcribe_audio(SILENCE, model=model)
    # Assert
    assert (tr.language, tr.meta["language_detected"]) == ("en", "en")


def test_folder_writes_outputs_per_recording(tmp_path):
    # Arrange
    rec = _folder(tmp_path)
    out = tmp_path / "out"
    # Act
    report = transcribe_folder(rec, out, minutes=("md",), **_kwargs())
    # Assert
    assert (report["done"], sorted(p.name for p in out.iterdir())) == (
        ["a.wav", "b.wav"],
        ["a.json", "a.md", "a.srt", "a.txt", "b.json", "b.md", "b.srt", "b.txt"],
    )  # fmt: skip


def test_folder_rerun_skips_finished_recordings(tmp_path):
    # Arrange
    rec = _folder(tmp_path)
    out = tmp_path / "out"
    transcribe_folder(rec, out, **_kwargs())
    # Act
    report = transcribe_folder(rec, out, **_kwargs())
    # Assert
    assert (report["done"], report["skipped"]) == ([], ["a.wav", "b.wav"])


def test_folder_records_a_looping_file_and_continues(tmp_path):
    # Arrange
    rec = _folder(tmp_path, names=("a.wav",))
    out = tmp_path / "out"
    # Act
    report = transcribe_folder(rec, out, **_kwargs(texts=["ご視聴ありがとうございました"] * 20))
    # Assert
    assert (list(report["failed"]), (out / "a.json").exists()) == (["a.wav"], True)
