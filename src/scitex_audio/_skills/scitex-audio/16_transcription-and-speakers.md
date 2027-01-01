---
description: |
  [TOPIC] Transcription and speaker identification
  [DETAILS] Local meeting transcription with faster-whisper or whisper.cpp, a hallucination-loop guard (segment count, unique ratio, chars/min), offline speaker diarization with sherpa-onnx (pyannote segmentation-3.0 + ERes2Net, no Hugging Face token), per-segment top-k speaker posteriors with low-confidence flags, and txt/srt/json writers.
tags: [scitex-audio-transcription-and-speakers]
---

# Transcription and speaker identification

Everything runs on the local machine. No audio is uploaded. Model weights
are downloaded once: Whisper from Hugging Face without a token, and the
diarization ONNX files (about 45 MB) from the sherpa-onnx GitHub releases.

## Install

```bash
pip install 'scitex-audio[stt]'       # faster-whisper (CUDA used when present)
pip install 'scitex-audio[diarize]'   # sherpa-onnx speaker identification (CPU)
# ffmpeg must be on PATH (audio is decoded by the ffmpeg binary, not PyAV)
```

## CLI

```bash
# Meeting with 4 known participants -> out/meeting.{txt,srt,json} (mode 0600)
scitex-audio transcribe-audio meeting.mp3 -b faster-whisper -l ja --speakers 4 --out out/

# Speaker count unknown, English labels
scitex-audio transcribe-audio talk.m4a -b faster-whisper -l auto --diarize --labels en

# Speakers only, or label an existing transcript JSON
scitex-audio diarize-audio meeting.mp3 --speakers 4
scitex-audio diarize-audio meeting.mp3 -s 4 -t out/meeting.json -o out/
```

`transcribe-audio` without `--speakers`, `--diarize` or `--out` keeps the
original whisper.cpp behaviour: it prints the text. Exit code **3** means
the transcript failed the loop guard; the files are still written with
`--out`. Pass `--on-loop warn` to accept the transcript anyway.

TXT output:

```
# 話者(p): top-1 speaker and its posterior; '?' = p < 0.6 (low confidence)
[00:00:00] 人A(0.98): おはようございます
[00:00:07] 人B(0.41?): 本日の議題です
```

## Python

```python
import scitex_audio as sa

tr = sa.transcribe_and_diarize("meeting.mp3", num_speakers=4, language="ja")
sa.save_transcript(tr, "out/", stem="meeting")       # txt / srt / json
tr.quality       # {"status": "ok", "n_segments": ..., "unique_ratio": ..., "chars_per_min": ...}
tr.segments[0]   # Segment(start, end, text, speaker="人A", posterior=[("人A", .98), ...])

# Step by step
tr = sa.transcribe_audio("meeting.mp3", language="ja")            # faster-whisper
d = sa.diarize("meeting.mp3", num_speakers=4, segments=tr.segments, top_k=3)
tr = sa.merge_diarization(tr, d)
print(sa.format_transcript(tr, "txt"))
```

## Decode defaults (faster-whisper)

These settings transcribed a 74-minute Japanese meeting in 120 s on a GTX
1070 (8 GB) without looping: `large-v3-turbo`, `compute_type="int8"`,
`beam_size=5`, `vad=True` (500 ms minimum silence),
`condition_on_previous_text=False`, temperature `(0, 0.2, 0.4)`,
`compression_ratio_threshold=2.2`, `no_speech_threshold=0.6`. Override them
with `decode_options={...}`.

## Loop guard

Whisper can fall into a repetition loop. On the same meeting, whisper.cpp
`small` with greedy decoding gave 165 identical lines out of 166. Each
transcript gets a `quality` report:

| key | meaning |
|-----|---------|
| `n_segments`, `n_unique`, `unique_ratio` | how many distinct texts |
| `max_repeat_run` | longest run of identical segments (texts of 3 characters or fewer, such as `はい`, are not counted) |
| `chars_per_min` | text density |
| `status` | `ok` / `warn` / `loop` / `empty` |

The defaults treat the transcript as a loop when `unique_ratio < 0.3` (with at least 10 segments) or when `max_repeat_run >= 8`.
`transcribe_audio(on_loop="raise")` (the default) raises
`TranscriptQualityError`, and the transcript is available as `.transcript`.
The whisper.cpp `transcribe()` result dict also has a `quality` key.

## Speaker identification

1. sherpa-onnx diarization produces hard speaker turns. Give `num_speakers`
   when it is known: it is the main way to improve accuracy. The voices are
   then joined down to that number, weighing talk time and difference.
   Limit: somebody who speaks for only about a minute or less in a long
   meeting may be put to another speaker. A speaker with less than 5 % of the
   speech is named under `issues` in the summary; listen to it.
2. Each speaker gets a centroid: the mean ERes2Net embedding of its turns,
   cut into windows of at most 10 s.
3. When the number of speakers is unknown, speakers with less than
   min(20 s, 5 % of all speech) of talk time are merged into the nearest
   centroid. Such short clusters are usually a real speaker split in two.
4. Each segment is embedded **only on its speech portion**, which is the
   part covered by diarization turns. A segment with a long silent lead-in
   gets its start time moved to where the speech begins.
5. The posterior is `softmax(cos / 0.1)`, and the top-k values are kept.
   It is a relative score, not a calibrated probability.
   `low_confidence` is set when the top-1 value is below 0.6.

Labels: `labels="ja"` gives 人A, 人B, …; `"en"` gives Speaker A, …; you can
also pass a `"{letter}"` / `"{index}"` format or a list of names.

Measured on the sherpa-onnx 4-speaker test clip (57 s, CPU): with
`num_speakers=4`, all 10 turns were labelled correctly (top-1 at least
0.99), diarization took 22 s, and peak memory was under 1 GB. On a
74-minute meeting, diarization took about 25 min on 7 busy cores.

## Environment

| Variable | Purpose |
|----------|---------|
| `SCITEX_AUDIO_STT_TIMEOUT` | whisper-cli time limit in seconds (default 120, `0` = none) |
| `SCITEX_AUDIO_TRANSCRIPTION_DIR` | default directory for standalone `TranscriptionJobs` (the Web API / app use `<project>/.scitex/audio/runtime/transcriptions/`) (default `~/.scitex/audio/runtime/transcriptions/`) |
| `SCITEX_AUDIO_DIARIZATION_MODEL_DIR` | where the diarization ONNX models are stored (default `~/.scitex/audio/runtime/models/diarization/`) |

For hosts without network access, copy the two model files into that
directory. `ensure_diarization_models(download=False)` gives the URLs.

## HTTP API

Audio App and `/api/v1/audio/` operations served by a SciTeX host. See [06_http-api](06_http-api.md).

## MCP

`audio_transcribe_and_diarize` (text plus speakers, optional `out_dir`) and
`audio_diarize` (speaker turns only).
