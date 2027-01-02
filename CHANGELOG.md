# Changelog

All notable changes to `scitex-audio` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.17]

### Added

- Check Japanese and English narration against a script offline with
  `scitex-audio check-narration` or the Python API.
- Report recognized text, normalized pronunciations, similarity, and
  pronunciation differences for each sentence. Homophones and alternate
  spellings with the same pronunciation match.
- Skip blank pause rows, accept Japanese long-vowel marks in intended readings,
  and use `--strict` to require an exact pronunciation match.

## [0.4.16] - 2027-01-02

### Added

- Store approved recording excerpts and summaries in private text files by subject.

## [0.4.15] - 2027-01-02

### Added

- Export reviewed transcripts and timestamped minutes in TXT, Markdown, and Word.

### Fixed

- Refuse reviewed exports with missing, invalid, or unmatched corrections.
- Enable waveform seeking when the browser discovers the recording duration.

## [0.4.14] - 2027-01-02

### Added

- Provide reusable eligibility checks for recorder handover notices.

## [0.4.13] - 2027-01-02

### Added

- Provide reusable duration formatting for recorder intake notices.

## [0.4.12] - 2027-01-02

### Added

- Provide reusable eligibility and grouping for recorder intake notices.

## [0.4.11] - 2027-01-02

### Added

- Provide reusable scheduling for recorder notices held overnight.

## [0.4.10] - 2027-01-02

### Added

- Reusable recorder status decisions for device and intake probes, with explicit
  busy, idle, and unknown results.

## [0.4.9] - 2027-01-02

### Added

- Reuse USB recorder connection tracking to suppress duplicate notices after
  short reconnects.

## [0.4.8] - 2027-01-02

### Added

- Provide reusable recorder unplug checks and notification formatting.

### Fixed

- Show a waveform playback error if the audio source cannot be loaded.

## [0.4.7] - 2027-01-02

### Fixed

- Read whisper.cpp transcripts as UTF-8 on systems that use a different
  default encoding, and preserve error messages from whisper.cpp and FFmpeg.

## [0.4.6] - 2027-01-02

### Added

- Add `scitex_audio.recording_review` for applications that store their own
  recordings and transcripts. It provides local `waveform_peaks` and the
  `sentence_key`, `latest_corrections`, `save_correction`, and
  `CorrectionConflict` APIs shared with the recording screen.

## [0.4.5] - 2027-01-02

### Added

- Review recordings with a volume waveform and time-aligned speaker bands.
  Seek with the keyboard or pointer, and filter the waveform and transcript
  by speaker.
- Edit individual transcript segments while keeping the original text.
  Corrections record the editor and timestamp, and reject stale revisions.

### Fixed

- Relay examples use a documentation-only IP address.

## [0.4.4] - 2026-12-31

### Added

- `kokoro` backend: a Japanese voice that works offline (Kokoro v1.0 on onnxruntime). It speaks
  only when asked for by name (`speak(text, backend="kokoro")`, `speak-text -b kokoro`), never
  falls back to another voice, and refuses to speak while a reading is in doubt, naming the word.
  The model folder comes from `SCITEX_AUDIO_KOKORO_MODEL_DIR` and is never downloaded. Give
  readings with `readings={"数": "カズ"}` or `--reading 数=カズ`. Needs `scitex-audio[all]`
  (Python 3.12 and below, as `misaki`).
- `normalize_japanese(text, readings=None)` writes numbers with their counters as they are spoken
  (6 件 as ロッケン, 2 日分 as フツカブン, 3 分の 1 as サンブンノイチ), in digits or in kanji (三件, 十四人), and
  `check_japanese_readings(text, readings=None)` lists words whose reading is in doubt, by comparing
  the voice's reading with OpenJTalk and Sudachi.
- `cut_recording(...)` and `scitex-audio cut-audio` remove passages from a recording and join the rest
  into a new file. Cuts move outward to nearby silence when available and report boundaries where no
  silence was found. The source is read-only. Output transcripts use the new times and omit lines that
  touch a removed passage.
- `speak(..., round_trip=True)` and `scitex-audio speak-text --round-trip` transcribe the speech
  again on this machine and list where it sounds different from the text, so that wrongly read
  words are found. Off by default. `check_speech(audio, text)` does the same for a recording that
  exists already. Japanese is compared by its reading. New extra: `scitex-audio[round-trip]`.

### Fixed

- **A known number of speakers no longer puts nearly everybody into one speaker.** In a
  long meeting of two people `--speakers 2` could give one of them only about 2 % of the speech. The voices are now counted freely and joined down to the known number, weighing talk
  time and difference. A speaker with less than 5 % of the speech is named under `issues`.

### Changed

- `skills` is scitex-dev's shared `skills_click_group`, now under
  `scitex-audio dev skills` (§13); the hand-rolled `_cli/_skills.py` is gone.
  Top-level `scitex-audio skills` forwards with a once-per-shell warning until
  v0.5.0. `install`/`export` use the ecosystem's default folder; the old `--no-link` / `--claude-symlink` options are gone.
- `check-backends` is renamed `validate-backends` (one checking verb
  ecosystem-wide); `check-backends` forwards with a warning until v0.5.0 and
  `check` redirects to the new name.
- README: a transcription quick start (install, one command, output files,
  speaker names), MCP connection and REST examples, Architecture as a mermaid
  figure, two-row badges with Read the Docs, and a SciTeX Ecosystem section.
- Tests: `tests/smoke/` (subprocess CLI happy paths, `smoke` marker) and
  `tests/e2e/` (real faster-whisper `tiny` transcription, `e2e` marker, runs
  only with `RUN_E2E=1`).
- `scitex-dev>=0.42` (was a duplicated, looser pin).
- The relay client and server now live in `scitex_audio._relay`
  (`_client.py`, `_server.py`); `mcp_server.run_relay_server` is still
  importable.

### Fixed

- The Web API of the standalone server (`scitex-audio gui serve`) accepts write calls such as
  `POST /api/v1/audio/transcriptions/submit`. They were refused with 503 `idempotency storage is
  not configured`. The same request sent twice, also at the same moment or after a restart of the
  server, starts one job and gets the first answer again. The answers are kept for a day in
  `<working dir>/.scitex/audio/runtime/idempotency/`; if that folder cannot be written, the
  answer says so and nothing is started. (#72)
- Running the tests no longer writes a `.pth` file into the site-packages of the
  environment. That file stayed there afterwards, and every start of Python printed
  an error where `coverage` was not installed. Child processes are now measured by
  coverage's own setting in `pyproject.toml`.

## [0.4.3] - 2026-12-24

### Fixed

- The package ships its list of command words (`_cli_audit_dict.yaml`). Without it the
  audit of a package that mounts these commands, such as `scitex`, fails on words that
  only this list explains.
- `scitex-audio mcp list-tools` names every tool of the server. It printed a list kept by
  hand that lacked all the tools for transcription jobs.
- `import scitex_audio` no longer loads numpy: the functions for transcription are loaded when
  one of them is first used. The import takes about a third of the time; every name stays.

## [0.4.2] - 2026-12-23

### Fixed

- **A local transcription sends no usage events.** `faster-whisper` and `sherpa-onnx` load
  `onnxruntime`, whose official Linux wheels report usage to Microsoft by default (no file
  contents, according to its Privacy.md). `ORT_DISABLE_TELEMETRY=1` is now set before either
  is loaded, unless the environment already says something else.

## [0.4.1] - 2026-12-23

The first published version with what stands under 0.4.0, which was tagged but never
published: the release ran the tests in a container without ffmpeg.

### Changed

- A release runs the same tests in the same environment as every pull request.

## [0.4.0] - 2026-12-23 [not published]

First release with local transcription: long recordings, speakers, background jobs.
Tried on a public press conference of 47 minutes. faster-whisper (the default) gave
a readable transcript. whisper.cpp with the base model reads the whole length but
invents sentences during long silence; such a job is marked as failed. Speaker
recognition is uncertain with many speakers; such lines carry a "?".

### Fixed (review of the transcription work before its first release)
- Jobs of a project are kept in `.scitex/audio/runtime/transcriptions`, which is
  never committed, and the folder ignores itself: a commit of the whole project
  no longer takes recordings and transcripts along.
- Only recordings are accepted as input, and ffmpeg no longer opens playlists,
  which could name a recording outside the project. The app serves a recording
  only as audio or video.
- Jobs have no 120 s limit, do not stay "running" when the disk is full or the
  container is replaced, and can be cancelled. Deleting an active job cancels it
  and removes the recording.
- A job says that it has ended only when nothing is left to do for it. A job that was
  resumed in that moment lost its sign of life and could later count as interrupted.
- Once a speech model is stored, no connection to the model host is made.
- `[音楽]` and other marks of silence no longer count towards a repetition loop.
  Text that whisper.cpp invents during silence still does: on a press conference
  with ten minutes of waiting it repeated one sentence 14 times, and the job is
  rightly marked as failed. The faster-whisper backend leaves silence out.
- `transcribe_folder`: an output folder with a dot in its name, two recordings
  with one stem, and failed files on a second run.
- A missing speaker package is said before the audio is decoded.
- A webhook is sent only over a connection to a public address, also when its
  name resolves differently after the check.
- `gui serve` and `gui open` say so when `--host` opens the app to the network: it has no login.

### Fixed
- The relay server answers `GET /list_backends`; it failed since the function was renamed.

### Added
- Transcription + speaker identification (`scitex_audio._transcription`):
  `transcribe_audio` (faster-whisper, default `large-v3-turbo` int8 with VAD,
  beam 5, `condition_on_previous_text=False`; or whisper.cpp), `diarize`
  (sherpa-onnx pyannote segmentation-3.0 + ERes2Net; optional known speaker
  count; per-segment top-k posteriors; low-confidence flag; labels
  人A/Speaker A/custom; small-speaker merge; speech-only embedding so silent
  lead-ins do not mislabel or mistime a segment), `merge_diarization`,
  `transcribe_and_diarize`, `format_transcript` / `save_transcript`
  (txt `[hh:mm:ss] 人A(0.82): …`, srt, json; files mode 0600).
- Hallucination-loop guard on every transcript: segment count, unique ratio,
  longest identical run, chars/min; `on_loop="raise"|"warn"|"ignore"`. The
  whisper.cpp `transcribe()` result now carries a `quality` report.
- CLI: `transcribe-audio --backend faster-whisper --speakers N --diarize
  --labels --top-k --out DIR --on-loop --timeout` (exit 3 on a loop);
  new `diarize-audio`.
- MCP: `audio_transcribe_and_diarize`, `audio_diarize`; `audio_transcribe`
  accepts `timeout`.
- Audio App and Web API, following the SciTeX SDK app pattern:
  - `scitex_audio._django` (`scitex.apps` → `audio`, `manifest.json`):
    upload a recording, live progress, txt/srt/json download.
  - `scitex_audio._rest:PLUGIN` (`scitex.apis` → `audio`): project-scoped
    `audio.transcriptions.submit` (202 + job), `get` (status, optionally
    the transcript), `list`, `delete`. Served as REST under
    `/api/v1/audio/` and as hosted MCP.
  - Both use `TranscriptionJobs`: a background worker, an on-disk
    `status.json`, and files with mode 0600 under
    `<project>/.scitex/audio/runtime/transcriptions/`.
- `scitex-audio gui serve|open|status|stop` runs the standalone Audio App through
  `scitex_sdk.app.embed.run_standalone`. It uses the fixed port 31302, and each
  subfolder of the working directory is a project. The same page is served at
  `/`, and `/api/v1/audio/` is served for the local user.
- Managed transcription jobs with the same operations in Python
  (`submit_transcription`, `get_transcription`, `list_transcriptions`,
  `rename_speakers`, `export_transcription`, `resume_transcription`,
  `delete_transcription`), the CLI (`scitex-audio transcription
  submit|list|show|rename-speakers|export|resume|delete`), MCP
  (`audio_*_transcription`, `audio_rename_speakers`, `audio_save_minutes`) and
  REST (`update` for speaker names, `export`, `resume`, and `import` for a
  folder).
  - **Folders:** `transcribe_folder` and `transcribe-audio DIR` skip finished files.
  - **Resume:** segments are checkpointed while a job decodes; a job whose process died becomes `interrupted` and can be resumed after its last saved segment.
  - **Speaker names:** names are saved with each job.
  - **Minutes:** Markdown or Word (`[docx]` extra).
  - **Notifications:** completion webhooks (public URLs only over REST; redirects are not followed) and a `notify=` callback.
- Audio App UI:
  - drag-and-drop upload of several files, live progress, and Resume for interrupted or failed jobs;
  - a transcript view with one colour per speaker (theme tokens), click-to-play timestamps (ranged audio streaming) and highlighting of the line being played;
  - inline speaker naming with suggestions;
  - a download menu for Word / Markdown minutes and txt / srt / json.
  It passes `scitex-sdk ui lint`.
- `progress=` callbacks on `transcribe_audio`, `diarize` and
  `transcribe_and_diarize`.
- Extras: `[stt]` (faster-whisper), `[diarize]` (sherpa-onnx), `[server]`
  (django, scitex-sdk[gui]).

### Changed
- whisper.cpp: the 120 s limit is configurable (`timeout=`,
  `SCITEX_AUDIO_STT_TIMEOUT`, `0` = none); the ffmpeg conversion follows it,
  resamples to 16 kHz mono, and a conversion timeout is reported instead of
  raised.

## [0.3.3] - 2026-12-09

### Changed

- Promote the published 0.3.2 source and the current documentation to the main branch.
- Retain the tested MCP v1 schema, declared runtime dependencies and shared SciTeX logging.
- Pin the main-branch CLA workflow and forward only its declared signature credential.

## [0.3.2] - 2026-12-03

0.3.1 was tagged but never reached PyPI. Its release run failed at checkout
(`no submodule mapping found in .gitmodules for path 'externals/LuxTTS'`) and
in the SIF jobs (`mkdir: cannot create directory '/data': Permission denied`).
0.3.2 ships the 0.3.1 changes listed below, plus these fixes.

### Fixed
- STT: report speech-to-text setup failures instead of hiding them (#52).
- STT: request native language detection when the language is `None` (#53).
- Repository: remove the orphan `externals/LuxTTS` gitlink, which had no
  `.gitmodules` entry. The luxtts backend installs LuxTTS with pip (#55).
- Release CI: test, build and publish run through the shared
  `scitex-ai/.github` sif-exec action. Job scratch goes under `RUNNER_TEMP`, and
  the CI SIF is pinned by path and SHA256 (#56).

## [0.3.1] - 2026-10-08

Vendored shell completion as drop-in module (contract v1, PR #50):
stdlib+click only, in-process script generation, atomic+idempotent
drop-in write, never touches rc files. Pin `mcp>=1.0,<2`
(`_mcp/tool_schemas.py` builds the v1 `inputSchema` field; mcp 2.x
renamed the schema surface). Clear pre-existing PS-233/PS-220/PS-140
audit errors.

## [0.3.0]

### Added

- **system-deps**: declare scitex-audio's OS-level apt dependencies
  (`ffmpeg`, `portaudio19-dev`) via the `scitex_dev.system_deps`
  entry-point so `scitex-dev ecosystem system-deps` federates them at
  container-build time instead of hardcoding the apt list. Adds the
  `scitex-audio dev system-deps list|install` verb-group (install is
  BUILD-time/root; dry-run by default).

## [0.2.13]

### Fixed

- **mcp**: align MCP tools 1:1 with public Python API (audit §6
  parity). Adds missing tool wrappers and removes orphaned ones so
  `scitex-dev ecosystem audit-mcp-tools scitex-audio` is clean.
- **relay**: correct `RelayClient.is_available()` reachability check —
  it no longer reports available against an unresponsive endpoint.
- **state-dir**: write ephemeral artifacts under
  `<scitex-dir>/audio/runtime/` carve-out so they are excluded from
  the user-data state directory.

### Changed

- **tests**: complete de-mock pass across handlers / tts / cli /
  engines / lock / relay; drives `scitex-dev ecosystem audit-all
  scitex-audio` PA-306 + PA-307 violations to 0. Production now
  exposes injectable seams (`engine=` on `SystemTTS`, `runner=` on
  `_play_audio`, `lock_file=` on `acquire_audio_lock`) so tests run
  against real collaborators without `unittest.mock`.
- **cli**: split oversized `_cli/_main.py` into per-command modules
  under `_cli/_commands/` (later consolidated back); tests rewritten
  to exercise the command surface directly.
- **ci(docs)**: make the `_sphinx_html` commit-back step non-fatal
  so a sphinx-out hiccup never blocks a release.
- **ci(codecov)**: disable PR comments to stop email noise.

## [0.2.10]

- Initial CHANGELOG entry — see git log for prior history.
