---
description: |
  [TOPIC] Transcription jobs: batch, resume, speaker names, minutes, webhooks
  [DETAILS] Managed transcription jobs with the same operations in Python, CLI (`scitex-audio transcription …`), MCP (`audio_*_transcription`) and REST (`/api/v1/audio/transcriptions`): submit a file or folder, poll progress, resume after an interruption, name speakers after listening (persisted with the job), export Markdown/Word minutes, completion webhooks.
tags: [scitex-audio-transcription-jobs]
---

# Transcription jobs

Long recordings run as jobs. Each job has its own folder containing:

- `status.json`: state, stage, progress, quality and speakers;
- the transcript;
- `speaker_names.json`;
- `partial.jsonl`, a checkpoint while the job runs.

Every file is mode 0600. The four interfaces expose the same operations:

| Operation | Python (`scitex_audio.`) | CLI (`scitex-audio transcription …`) | MCP tool | REST (`/api/v1/audio/`) |
|---|---|---|---|---|
| submit file / folder | `submit_transcription(path, wait=…)` | `submit PATH` | `audio_submit_transcription` | `POST transcriptions/submit`, `POST transcriptions/import` (folder) |
| status (+ transcript) | `get_transcription(id, format=)` | `show ID [-f txt\|srt\|json\|md]` | `audio_get_transcription` | `GET transcriptions/{id}?format=` |
| list | `list_transcriptions()` | `list` | `audio_list_transcriptions` | `GET transcriptions` |
| name speakers | `rename_speakers(id, {"人A": "渡辺"})` | `rename-speakers ID 人A=渡辺` | `audio_rename_speakers` | `PATCH transcriptions/{id}` `speaker_names` |
| minutes / export | `export_transcription(id, "docx", path=)` | `export ID -f md\|docx\|txt\|srt\|json -o FILE` | `audio_export_transcription`, `audio_save_minutes` | `POST transcriptions/{id}/export` |
| resume | `resume_transcription(id)` | `resume ID` | `audio_resume_transcription` | `POST transcriptions/{id}/resume` |
| delete | `delete_transcription(id)` | `delete ID -y` | `audio_delete_transcription` | `DELETE transcriptions/{id}` |

The Python, CLI and MCP operations use the local job folder,
`$SCITEX_AUDIO_TRANSCRIPTION_DIR` (default
`~/.scitex/audio/runtime/transcriptions`). REST and the Audio App use the
project's `.scitex/audio/runtime/transcriptions/` folder.

## Language

Omit `language` (or pass `-l auto`) to let Whisper detect it. The detected
language is recorded in the status (`language`) and in
`meta.language_detected`.

## Resume

While a job decodes, each segment is appended to `partial.jsonl`.

1. **Interrupted:** if the process stops (Ctrl-C, a lost SSH session, a server restart), the next job manager marks the job `interrupted`.
2. **Resume:** `resume` keeps the saved segments, restarts decoding right after the last one, and then labels the speakers of the whole recording. This works with the faster-whisper backend only.

For a folder batch run synchronously, run the same command again.
`transcribe-audio DIR -o OUT` skips every file whose `OUT/<stem>.json`
already exists.

## Speaker names

After listening, map labels to names:

```bash
scitex-audio transcription rename-speakers JOB 人A=渡辺 人B=新井
```

The names are saved in the job folder (and so in the project). From then
on, every transcript and minutes file uses them. An empty name removes a
mapping. `TranscriptionJobs.known_speaker_names()` lists the names already
used in this job folder, which the app offers as suggestions.

## Minutes

`export -f md|docx` writes minutes in this layout:

- a header with the title, duration, language, per-speaker minutes and transcript quality;
- one paragraph per speaker turn, written as `**[00:12:03] 渡辺:** …`;
- `?` after a name marks a low-confidence label.

Word output needs `pip install 'scitex-audio[docx]'`.

## Notifications

- **`webhook=`:** an http(s) URL given at submit time receives
  `{"event": "transcription.finished", "job": status}` as a POST when the job
  finishes. Redirects are not followed. Over REST, the URL must resolve to a
  public address; the local CLI and MCP allow local URLs too.
- **`notify=`:** a Python host can pass a callable to
  `TranscriptionJobs(notify=...)`.

The outcome of each notification is recorded in the status under
`notifications`.
