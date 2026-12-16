---
description: |
  [TOPIC] scitex-audio HTTP API
  [DETAILS] FastAPI endpoints for background transcription + speaker-identification jobs — POST /transcriptions (upload or allow-listed server path) returns 202 + job id; poll GET /transcriptions/{id} for state/stage/progress; GET .../result?format=txt|srt|json; DELETE; mount via create_transcription_router behind the host's auth.
tags: [scitex-audio-http-api]
---

# HTTP API — background transcription jobs

`pip install 'scitex-audio[web]'`. Each endpoint calls one
`TranscriptionJobs` method, so long recordings never block a request:

```bash
uvicorn --factory scitex_audio.web:create_web_app --host 127.0.0.1 --port 8090
curl -F file=@meeting.mp3 -F language=ja -F num_speakers=4 localhost:8090/transcriptions
#  -> 202 {"id": "<job>", "state": "queued", "links": {...}}
curl localhost:8090/transcriptions/<job>            # state, stage, progress 0..1, quality
curl "localhost:8090/transcriptions/<job>/result?format=txt"   # or srt / json
curl -X DELETE localhost:8090/transcriptions/<job>
```

The form fields for `POST /transcriptions` are `file` (an upload) **or**
`path` (a file on the server). `path` is accepted only inside
`TranscriptionJobs(input_roots=...)`, and no input roots are set by default.
The other fields are `language`, `backend`, `model`, `num_speakers`,
`diarize`, `top_k`, `labels`, `low_confidence` and `on_loop`.

Job files are stored under `$SCITEX_AUDIO_TRANSCRIPTION_DIR`, which defaults
to `~/.scitex/audio/runtime/transcriptions/<job>/`. Each file has mode 0600.
Job ids are validated, and an uploaded file's name is never used as a path.
By default one job runs at a time; later jobs wait in a queue.

There is no authentication code in the package. To use it inside another
app, mount `create_transcription_router(jobs, prefix=..., dependencies=[...])`
behind that app's authentication. To run it on its own, bind it to
127.0.0.1 or put it behind an authenticating reverse proxy.

Python equivalent:

```python
jobs = sa.TranscriptionJobs(transcribe_options={"device": "cuda"})
job = jobs.submit(upload=open("m.mp3", "rb"), filename="m.mp3", num_speakers=4, language="ja")
jobs.status(job)["progress"]; jobs.result(job, "txt")
```

| Method | Path | Delegates to |
|---|---|---|
| POST | `/transcriptions` | `TranscriptionJobs.submit` |
| GET | `/transcriptions` | `TranscriptionJobs.list_jobs` |
| GET | `/transcriptions/{id}` | `TranscriptionJobs.status` |
| GET | `/transcriptions/{id}/result?format=` | `TranscriptionJobs.result` |
| DELETE | `/transcriptions/{id}` | `TranscriptionJobs.delete` |
| GET | `/health` | liveness |

Errors use the ecosystem envelope: `{error, code, detail, remediation, timestamp}`.
The status codes are 400 (bad input), 403 (`path-not-allowed`),
404 (`job-not-found`), 409 (`job-not-finished` / `job-active`) and
422 (validation).
