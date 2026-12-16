---
description: |
  [TOPIC] scitex-audio Web API and Audio App
  [DETAILS] Transcription jobs over HTTP through the SciTeX SDK — operations declared in scitex_audio._rest (scitex.apis entry point; REST under /api/v1/audio/ and hosted MCP), and the Audio App UI in scitex_audio._django (scitex.apps; upload, progress, txt/srt/json download). Project-scoped, background jobs, 202 + polling.
tags: [scitex-audio-http-api]
---

# Web API and Audio App

scitex-audio follows the SciTeX app pattern. A SciTeX host such as the Hub
serves two parts, and both use the same `TranscriptionJobs` and the same job
folder in the project:

| Part | Module | Entry point | Served at |
|---|---|---|---|
| Web API (also hosted MCP) | `scitex_audio._rest:PLUGIN` | `scitex.apis` → `audio` | `/api/v1/audio/…` |
| Audio App (UI) | `scitex_audio._django` (`AudioConfig`, `manifest.json`) | `scitex.apps` → `audio` | `/apps/audio/` |

Install with `pip install 'scitex-audio[server,stt,diarize]'`.

## Operations

| Method | Path | Operation | Answer |
|---|---|---|---|
| POST | `/api/v1/audio/transcriptions/submit` | `audio.transcriptions.submit` | **202** `{"job": {...}}` |
| GET | `/api/v1/audio/transcriptions/{transcription_id}` | `audio.transcriptions.get` | state, stage, progress 0..1, quality, speakers; with `format=txt\|srt\|json` also `result` |
| GET | `/api/v1/audio/transcriptions` | `audio.transcriptions.list` | paginated, newest first |
| DELETE | `/api/v1/audio/transcriptions/{transcription_id}` | `audio.transcriptions.delete` | 204 |

Every operation needs `project=owner/slug`. The `submit` parameters are:
- `audio`: a project-relative path, resolved through `ProjectAccess.path`, so it cannot point outside the project.
- `language`
- `backend`: `faster_whisper` or `whisper_cpp`
- `model`
- `num_speakers`
- `diarize`
- `top_k`
- `labels`
- `low_confidence`
- `on_loop`

Write calls need an `Idempotency-Key` header. The host handles auth and
scopes (`audio:transcriptions:read|write`); the package contains no auth
code.

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -d project=me/survey -d audio=rec/meeting.mp3 -d num_speakers=4 -d language=ja \
  https://scitex.ai/api/v1/audio/transcriptions/submit
curl -H "Authorization: Bearer $TOKEN" \
  "https://scitex.ai/api/v1/audio/transcriptions/<id>?project=me/survey&format=txt"
```

## Audio App

The page lets you upload a recording and set the language, speaker count,
label style and engine. It shows each job's state and progress, polling every
2 s, and links the txt/srt/json files when the job is done. Uploading needs
write access to the project and a CSRF token.

## Standalone (no Hub)

```bash
scitex-audio gui open --working-dir ~/meetings      # starts the server if needed, opens the browser
scitex-audio gui serve --port 31302 --working-dir ~/meetings   # foreground
scitex-audio gui status --json
scitex-audio gui stop -y
```

Every subfolder of the working directory is a project, so `~/meetings/seri/rec.mp3`
belongs to project `seri`. The same page is served at `/`, and the same
operations at `/api/v1/audio/`, for the local user.

- **Port:** fixed at 31302 and never moved to a free port. 31293 is the relay.
- **Bind address:** binds to 127.0.0.1. The server performs no authentication of its own.

## Jobs

- **Storage:** jobs are kept in `<project>/.scitex/audio/transcriptions/<id>/`: `status.json`, the uploaded input, and `transcript.{txt,srt,json}`. Every file has mode 0600. Job ids are validated, and upload filenames are never used as paths.
- **Queue:** one worker serves every project, so heavy jobs run one at a time.
- **Host defaults:** set them at startup, e.g. `scitex_audio._rest.configure_jobs({"device": "cuda"})`.
- **Without a host:** `scitex_audio.TranscriptionJobs(output_dir)` offers the same submit, status and result methods.
