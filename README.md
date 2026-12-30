<!-- ---
!-- Timestamp: 2026-12-17
!-- Author: ywatanabe
!-- File: /home/ywatanabe/proj/scitex-audio/README.md
!-- --- -->

# SciTeX Audio (<code>scitex-audio</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="80">
  </a>
</p>

<p align="center"><b>Local meeting transcription with speaker labels, plus text-to-speech with automatic backend fallback</b></p>

<p align="center">
  <a href="https://scitex-audio.readthedocs.io/">Full Documentation</a> · <code>uv pip install "scitex-audio[all]"</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-audio/"><img src="https://img.shields.io/pypi/v/scitex-audio?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-audio/"><img src="https://img.shields.io/pypi/pyversions/scitex-audio?label=python" alt="python"></a>
  <a href="https://scitex-audio.readthedocs.io/en/latest/"><img src="https://img.shields.io/readthedocs/scitex-audio?label=docs" alt="docs"></a>
  <a href="https://www.gnu.org/licenses/agpl-3.0"><img src="https://img.shields.io/badge/license-AGPL_v3-blue.svg" alt="License: AGPL v3"></a>
</p>
<p align="center">
  <a href="https://github.com/scitex-ai/scitex-audio/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-audio/ci.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://codecov.io/gh/scitex-ai/scitex-audio"><img src="https://img.shields.io/codecov/c/github/scitex-ai/scitex-audio/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **Meeting audio** has to go to a cloud service before anyone knows who said what, and Whisper can loop on long recordings | **`scitex-audio transcribe-audio`** -- faster-whisper or whisper.cpp plus sherpa-onnx speaker labels, all local; every transcript is checked for repetition loops |
| 2 | **TTS libraries** each have their own API, failure modes and voice formats | **`scitex_audio.speak(text)`** -- one call; falls back ElevenLabs → LuxTTS → gTTS → pyttsx3 when a backend fails or a key is missing |
| 3 | **Headless agents** cannot be heard: `print` gets lost in logs | **MCP tools** (`audio_speak`, `audio_submit_transcription`, …) -- agents speak and transcribe through the same server, with a relay for remote hosts |

## Quick Start

### Transcription: a recording → text with speakers

```bash
pip install "scitex-audio[stt,diarize,docx]"     # ffmpeg must also be on PATH

scitex-audio transcribe-audio meeting.mp3 -b faster-whisper --speakers 4 --out out/ --minutes md
```

Everything runs on your machine; no audio is uploaded. The first run downloads
the Whisper model (`large-v3-turbo` by default; `-m tiny` for a quick test) and
the speaker models (~45 MB). You get, in `out/` (mode 0600):

| File | Content |
|------|---------|
| `meeting.txt` | one line per segment: time, speaker, speaker confidence, text |
| `meeting.srt` | subtitles |
| `meeting.json` | segments, top-k speaker posteriors, quality report |
| `meeting.md` | minutes: duration, talk time per speaker, one paragraph per turn (`--minutes docx` gives Word) |

```text
[00:01:23] 人A(0.82): では、本日の議題から始めます。
[00:01:31] 人B(0.97): 先週の測定結果を共有します。
[00:01:40] 人A(0.55?): はい、お願いします。
```

`人A(0.82)` is the most likely speaker and its posterior; `?` marks a value
below 0.6. Use `--labels en` for `Speaker A`, `-l en` (or `-l auto`) for
non-Japanese audio. Exit code 3 means the repetition-loop guard fired.

### Naming the speakers

Speaker names are stored on a managed job, so submit the recording as one:

```bash
scitex-audio transcription submit meeting.mp3 --speakers 4 --title "Weekly meeting"
scitex-audio transcription list                          # job ids, newest first
scitex-audio transcription rename-speakers JOB 人A=渡辺 人B=新井
scitex-audio transcription export JOB --format docx -o minutes.docx
scitex-audio transcription show JOB --format txt         # [00:01:23] 渡辺(0.82): …
```

### Remove a passage from a recording

Preview a cut, then run the same command without `--dry-run` to create
`short.wav`. The example removes the passage from 1.5 to 2.5 seconds.

```bash
scitex-audio cut-audio recording.wav --remove 0:01.5-0:02.5 -o short.wav --dry-run
scitex-audio cut-audio recording.wav --remove 0:01.5-0:02.5 -o short.wav
```

The source stays intact. The command moves cut points to nearby silence when
available and writes the actual times to `short.wav.cuts.json`. Listen to any
cuts the report flags as having no silence. Use `--keep` to specify what to
retain, or `--transcript recording.srt` to write an adjusted subtitle file
alongside the new audio.

### Text-to-speech

```python
from scitex_audio import speak, available_backends

print(available_backends())                         # e.g. ['gtts', 'pyttsx3']
speak("Hello from SciTeX Audio!")                    # best available backend
speak("Bonjour", backend="gtts", voice="fr")
speak("Save this", output_path="output.mp3", play=False)
```

### Japanese, offline, with checked readings

```python
from scitex_audio import check_japanese_readings, check_speech, speak

text = "数を数えると、2 日分で 110 件です。"
check_japanese_readings(text)["doubts"]              # [] or the words to look at
speak(text, backend="kokoro", output_path="speech.wav", play=False)
check_speech("speech.wav", text)["differences"]      # needs scitex-audio[round-trip]
```

The `kokoro` voice needs `pip install "scitex-audio[all]"` (Python 3.12 and below) and a
folder with `kokoro-v1.0.onnx` and `voices-v1.0.bin`
([release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0)), named
in `SCITEX_AUDIO_KOKORO_MODEL_DIR`. Nothing is downloaded. While a reading is in doubt it
does not speak and names the word; settle it with `readings={"数": "カズ"}`.

Two checks are needed, because each misses what the other finds:

| Check | When | Finds | Misses |
|---|---|---|---|
| `check_japanese_readings(text)` | before speaking | a wrong reading that turns back into the same kanji: 数 (かず) said as すう | a word that is read right but sounds like another one |
| `check_speech(audio, text)` | after speaking | words that a listener takes for another word | 数 said as すう: it is transcribed as 数 again |

## Installation

```bash
uv pip install "scitex-audio[all]"
```

`[all]` takes about 8.2 GB on Linux, 4.5 GB of it GPU libraries of PyTorch. The small install is
`scitex-audio` alone (about 1.4 GB); add single extras as you need them.

Requires Python >= 3.10. `ffmpeg` must be on PATH for transcription.

<details>
<summary><b>Per-feature extras</b></summary>

<br>

```bash
pip install scitex-audio                    # core (pyttsx3/gTTS need their extras)
pip install "scitex-audio[stt]"             # faster-whisper transcription
pip install "scitex-audio[diarize]"         # sherpa-onnx speaker labels (CPU)
pip install "scitex-audio[docx]"            # Word minutes
pip install "scitex-audio[mcp]"             # MCP server (fastmcp)
pip install "scitex-audio[server]"          # Audio App + Web API (Django, scitex-sdk)
pip install "scitex-audio[gtts]"            # Google TTS
pip install "scitex-audio[pyttsx3]"         # System TTS (+ apt install espeak-ng)
pip install "scitex-audio[elevenlabs]"      # ElevenLabs
pip install "scitex-audio[luxtts]"          # LuxTTS (voice cloning, offline)
```

whisper.cpp (`-b whisper.cpp`, the default backend of `transcribe-audio`) is a
separate binary plus GGML model; see `scitex-audio dev skills get 01_installation`.

</details>

## Architecture

```mermaid
flowchart LR
    subgraph In[Interfaces]
        CLI[scitex-audio CLI]
        PY[Python API]
        MCP[MCP server]
        REST["Web API /api/v1/audio/"]
    end
    CLI & PY & MCP & REST --> Jobs[TranscriptionJobs<br/>queue, resume, names]
    Jobs --> STT[faster-whisper / whisper.cpp]
    STT --> Guard[loop guard]
    Guard --> Dia[sherpa-onnx speakers<br/>top-k posteriors]
    Dia --> Out[(txt / srt / json / md / docx)]
    CLI & PY & MCP --> Speak[speak]
    Speak --> Sel{backend}
    Sel --> TTS[ElevenLabs / LuxTTS / gTTS / pyttsx3 / Kokoro]
    TTS --> Relay[relay :31293] --> Spk[(speakers / .mp3)]
```

<p align="center"><sub><b>Figure 1.</b> Two pipelines behind one set of interfaces: transcription jobs (left to right, top) and text-to-speech with backend fallback and an optional relay to a machine with speakers (bottom).</sub></p>

## Five Interfaces

<details>
<summary><strong>Python API ⭐⭐⭐</strong></summary>

<br>

```python
import scitex_audio as sa

tr = sa.transcribe_and_diarize("meeting.mp3", num_speakers=4, language="ja")
sa.save_transcript(tr, "out/")       # txt / srt / json
tr.quality                           # segments, unique ratio, chars/min, loop status

sa.speak("Hello!")                   # auto backend
sa.available_backends()              # list TTS backends
sa.check_wsl_audio()                 # WSL audio status
sa.stop_speech()                     # kill playback
```

> **[Full API reference](https://scitex-audio.readthedocs.io/en/latest/api/scitex_audio.html)**

</details>

<details>
<summary><strong>CLI Commands ⭐⭐⭐</strong></summary>

<br>

```bash
scitex-audio --help-recursive                 # every command
scitex-audio transcribe-audio meeting.mp3 -b faster-whisper -s 4 -o out/
scitex-audio transcribe-audio recordings/ -b faster-whisper -s 4 -o out/ --minutes md
scitex-audio diarize-audio meeting.mp3 --speakers 4
scitex-audio transcription submit meeting.mp3 --speakers 4
scitex-audio speak-text "Hello world"
scitex-audio speak-text "Bonjour" -b gtts -v fr
scitex-audio speak-text "これは B 案です。" -b kokoro --reading B=ビー
scitex-audio list-backends                    # TTS backends
scitex-audio validate-backends                # audio output status (WSL)
scitex-audio stop-playback
scitex-audio relay --port 31293               # relay server
scitex-audio gui open --working-dir ~/meetings
scitex-audio mcp list-tools
```

`check-backends` and the top-level `skills` group still work as deprecated
aliases of `validate-backends` and `dev skills` until v0.5.0.

> **[Full CLI reference](https://scitex-audio.readthedocs.io/en/latest/quickstart.html)** · run `scitex-audio --help-recursive` for the live tree.

</details>

<details>
<summary><strong>MCP Server ⭐⭐</strong></summary>

<br>

Install the server extra, then register the stdio server.

```bash
pip install "scitex-audio[mcp,stt,diarize]"
claude mcp add scitex-audio -- scitex-audio mcp start     # Claude Code
```

For Claude Desktop (`claude_desktop_config.json`) or a project `.mcp.json`:

```json
{
  "mcpServers": {
    "scitex-audio": {
      "command": "scitex-audio",
      "args": ["mcp", "start"]
    }
  }
}
```

Example calls an agent makes:

```text
audio_submit_transcription(path="/data/meeting.mp3", num_speakers=4, language="ja")
→ {"success": true, "jobs": [{"id": "3f2a…", "state": "queued", "progress": 0.0, …}]}

audio_get_transcription(job_id="3f2a…", format="txt")
→ {"success": true, "job": {"state": "done", "progress": 1.0, "speakers": […],
   "result": "[00:01:23] 人A(0.82): では、本日の議題から始めます。\n…"}}

audio_rename_speakers(job_id="3f2a…", names={"人A": "渡辺", "人B": "新井"})
```

| Tool | Description |
|------|-------------|
| `audio_submit_transcription` / `audio_get_transcription` | Background transcription job; poll until `done` |
| `audio_list_transcriptions` / `audio_resume_transcription` / `audio_delete_transcription` | Manage jobs |
| `audio_rename_speakers` / `audio_save_minutes` / `audio_export_transcription` | Speaker names, minutes, exports |
| `audio_transcribe_and_diarize` / `audio_diarize` / `audio_transcribe` | One-shot transcription / speaker turns |
| `audio_speak` / `audio_generate_bytes` / `audio_stop_speech` | Text-to-speech |
| `audio_available_backends` / `audio_available_models` | What is installed |
| `audio_check_local_audio_available` / `audio_check_wsl_audio` | Local audio sink state |
| `audio_announce_context` | Speak the current directory and git branch |
| `audio_skills_list` / `audio_skills_get` | Bundled skill pages |

<sub><b>Table 1.</b> MCP tools (`scitex-audio mcp list-tools` prints the live registry). All tools take JSON parameters and return JSON.</sub>

For speech on a remote host, set `SCITEX_AUDIO_ENV_SRC` in the server's `env`
to a `.src` file (template: `scitex-audio show-env-template -o ~/.scitex/audio/local.src`)
and see [Remote Audio Relay](#remote-audio-relay).

> **[Full MCP specification](https://scitex-audio.readthedocs.io/en/latest/api/scitex_audio._mcp.html)** · run `scitex-audio mcp list-tools` for the live registry.

</details>

<details>
<summary><strong>Skills ⭐</strong></summary>

<br>

Workflow-oriented guides that AI agents query to discover capabilities.

```bash
scitex-audio dev skills list                                  # skill pages
scitex-audio dev skills get 16_transcription-and-speakers     # one page
scitex-audio dev skills install                               # export to ~/.claude/skills/scitex/
```

> **[Full skills directory](https://github.com/scitex-ai/scitex-audio/tree/develop/src/scitex_audio/_skills/scitex-audio)**

</details>

<details>
<summary><strong>HTTP (Web API and Audio App) ⭐</strong></summary>

<br>

With `pip install "scitex-audio[server,stt,diarize]"`, a SciTeX host such as
the Hub serves the **Audio App** at `/apps/audio/` and the **Web API** at
`/api/v1/audio/transcriptions/…`. Every call is project-scoped
(`project=owner/slug`; `audio` is a path inside the project). `submit`
answers 202 with a job; poll `get`.

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -d project=me/survey -d audio=rec/meeting.mp3 -d num_speakers=4 -d language=ja \
  https://scitex.ai/api/v1/audio/transcriptions/submit
curl -H "Authorization: Bearer $TOKEN" \
  "https://scitex.ai/api/v1/audio/transcriptions/<id>?project=me/survey&format=txt"
```

Without a host, `scitex-audio gui open --working-dir ~/meetings` (or
`gui serve` in the foreground) runs the Audio App on `127.0.0.1:31302`; each
subfolder of the working directory is a project (`~/meetings/weekly/rec.mp3` →
project `weekly`). Upload from the page, or submit with the CLI, MCP or the local
`/api/v1/audio/`, which serves the same operations, e.g.
`curl "http://127.0.0.1:31302/api/v1/audio/transcriptions?project=weekly"`.
It needs no bearer token, but `submit` and other write calls need the CSRF cookie
of the page: `scitex-audio dev skills get 06_http-api` shows the call.

</details>

<details>
<summary><strong>Remote Audio Relay</strong></summary>

<br>

When agents run on remote servers (NAS, cloud, HPC), they have no speakers. The **relay server** solves this: the local machine (with speakers) runs a lightweight HTTP server, and the remote agent sends speech requests over an SSH tunnel.

```mermaid
flowchart LR
    subgraph Remote[Remote server]
        Agent["AI agent: speak('Hello')"]
    end
    subgraph Local[Local machine with speakers]
        Relay[scitex-audio relay :31293] --> Engine[TTS engine] --> Spk[(speakers)]
    end
    Agent -->|POST /speak over SSH RemoteForward 31293| Relay
```

<p align="center"><sub><b>Figure 2.</b> Speech from a remote agent reaches local speakers through the relay and an SSH tunnel.</sub></p>

**Step 1: Start the relay on the local machine (has speakers)**

```bash
scitex-audio relay --port 31293
```

**Step 2: SSH tunnel from local to remote** — add to `~/.ssh/config`:

```ssh-config
Host my-server
  HostName 192.168.0.69
  User myuser
  RemoteForward 31293 127.0.0.1:31293   # Audio relay
```

**Step 3: Configure the remote environment**

```bash
export SCITEX_AUDIO_MODE=remote
export SCITEX_AUDIO_RELAY_PORT=31293
# URL is auto-detected from the tunnel (localhost:31293)
```

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/speak` | POST | Play TTS (`{"text": "...", "backend": "gtts"}`) |
| `/health` | GET | Health check (returns `{"status": "ok"}`) |
| `/list_backends` | GET | List available backends |

<sub><b>Table 2.</b> Relay endpoints.</sub>

To start the relay with every local shell, add to `~/.bashrc` on the machine with speakers:

```bash
export SCITEX_AUDIO_RELAY_PORT=31293
export SCITEX_AUDIO_MODE=local
curl -sf --connect-timeout 2 "http://localhost:$SCITEX_AUDIO_RELAY_PORT/health" >/dev/null 2>&1 \
  || { scitex-audio relay --port "$SCITEX_AUDIO_RELAY_PORT" --force &>/dev/null & disown; }
```

</details>

<details>
<summary><strong>Environment Variables</strong></summary>

<br>

| Variable | Default | Description |
|----------|---------|-------------|
| `SCITEX_AUDIO_MODE` | `auto` | Audio mode: `local`, `remote`, or `auto` |
| `SCITEX_AUDIO_RELAY_URL` | *(auto)* | Full relay URL (e.g., `http://localhost:31293`) |
| `SCITEX_AUDIO_RELAY_HOST` | *(none)* | Relay host (combined with port to build URL) |
| `SCITEX_AUDIO_RELAY_PORT` | `31293` | Relay server port |
| `SCITEX_AUDIO_HOST` | `0.0.0.0` | Relay/MCP server bind host |
| `SCITEX_AUDIO_PORT` | `31293` | Relay/MCP server port |
| `SCITEX_AUDIO_ENV_SRC` | *(none)* | Path to `.src` file or directory for env loading |
| `SCITEX_AUDIO_ELEVENLABS_API_KEY` | *(none)* | ElevenLabs API key |
| `SCITEX_AUDIO_TRANSCRIPTION_DIR` | `~/.scitex/audio/runtime/transcriptions/` | Job folder for `transcription …` and MCP jobs |
| `SCITEX_AUDIO_STT_TIMEOUT` | `120` | whisper.cpp time limit in seconds (`0` = none) |
| `SCITEX_DIR` | `~/.scitex` | Base SciTeX data directory |
| `SCITEX_CLOUD` | *(none)* | Set to `true` for browser relay mode (OSC escape) |

<p align="center"><sub><b>Table 3.</b> Environment variables. Port 31293 encodes "sa-i-te-ku-su" (サイテクス) in Japanese phone keypad mapping.</sub></p>

- **`auto`** (default): checks local audio availability; if suspended/unavailable and a relay URL is detected, routes to the relay, otherwise plays locally.
- **`local`**: always use the local TTS engine and speakers.
- **`remote`**: always send speech to the relay; fails if the relay is unreachable.

</details>

## SciTeX Ecosystem

```mermaid
flowchart LR
    dev["scitex-dev"] -->|skills / docs CLI primitives,<br/>deprecation helper, audits| audio["<b>scitex-audio</b>"]
    sdk["scitex-sdk"] -->|app + Web API contract<br/>scitex.apps / scitex.apis| audio
    audio -->|Audio App, /api/v1/audio/,<br/>hosted MCP| hub["SciTeX Hub"]
    audio -->|speak backend| notif["scitex-notification"]
    audio -->|scitex.audio| umbrella["scitex (umbrella)"]
```

<p align="center"><sub><b>Figure 3.</b> scitex-audio and the packages it is most often used with.</sub></p>

- **scitex-dev** provides the shared `dev skills` / `docs` CLI groups, the deprecation helper, and the audits this repository runs in CI.
- **scitex-sdk** defines the app and Web API contract; scitex-audio declares its Audio App (`scitex.apps`) and operations (`scitex.apis`) through it.
- **SciTeX Hub** hosts the Audio App and `/api/v1/audio/` per project, with auth and scopes handled by the host.
- **scitex-notification** uses `scitex_audio.speak` as its audio notification backend.
- **scitex** exposes this package as `scitex.audio` and `scitex audio …`.

## Part of SciTeX

`scitex-audio` is part of [**SciTeX**](https://scitex.ai). Install via
the umbrella with `pip install scitex[audio]` to use as
`scitex.audio` (Python) or `scitex audio ...` (CLI).

The SciTeX system follows the Four Freedoms for Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.

## Acknowledgements

- [LuxTTS](https://github.com/ysharma3501/LuxTTS) — open-source, offline TTS engine with voice cloning support
- [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) and [misaki](https://github.com/hexgrad/misaki) — Japanese voice and its phonemes (Apache-2.0); [credit to show](https://scitex-audio.readthedocs.io/en/latest/backends.html#credit-to-show) when you publish its speech
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) — local speech recognition and speaker diarization

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>

<!-- EOF -->
