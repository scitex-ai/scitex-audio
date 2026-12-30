---
description: |
  [TOPIC] Available Backends
  [DETAILS] All TTS backends with capabilities, install commands, and engine class details.
tags: [scitex-audio-available-backends]
---

# Available Backends

Fallback order (auto-selection): `elevenlabs` -> `luxtts` -> `gtts` -> `pyttsx3`

`kokoro` (Japanese) speaks only when it is asked for by name, and never falls back.

## Summary table

| Backend | Key | Quality | Offline | Speed range | Requires |
|---------|-----|---------|---------|-------------|---------|
| ElevenLabs | `elevenlabs` | Highest | No | 0.7–1.2x | API key + `pip install elevenlabs` |
| LuxTTS | `luxtts` | High | Yes | 2.0x default | `pip install git+https://github.com/ysharma3501/LuxTTS.git` |
| Google TTS | `gtts` | Medium | No | 1.5x default | `pip install gTTS` |
| System TTS | `pyttsx3` | Basic | Yes | rate in WPM | `pip install pyttsx3` + espeak-ng |
| Kokoro (Japanese) | `kokoro` | High | Yes | `pace` in morae a minute | `pip install 'scitex-audio[kokoro]'` + model folder |

## ElevenLabsTTS

```python
from scitex_audio import ElevenLabsTTS

tts = ElevenLabsTTS(
    api_key=None,           # reads SCITEX_AUDIO_ELEVENLABS_API_KEY or ELEVENLABS_API_KEY
    voice="adam",           # preset name or voice ID (default; free-tier premade)
    model_id="eleven_multilingual_v2",
    stability=0.5,
    similarity_boost=0.75,
    speed=1.0,              # clamped to 0.7–1.2 by API
)
tts.speak("Hello from ElevenLabs")
```

Free-tier premade voices: `adam` (default), `sarah`, `laura`, `charlie`, `george`, `callum`, `river`, `liam`, `alice`, `matilda`, `will`, `jessica`, `eric`, `bella`, `chris`, `brian`, `daniel`, `lily`, `roger`, `harry`. Paid library voices (require subscription): `rachel`, `antoni`, `domi`, `elli`, `josh`, `sam`

Environment variables:
- `SCITEX_AUDIO_ELEVENLABS_API_KEY` (preferred)
- `ELEVENLABS_API_KEY` (fallback)

Install: `pip install scitex-audio[elevenlabs]`

## LuxTTS

```python
from scitex_audio import LuxTTS

tts = LuxTTS(
    device=None,            # auto-detects: 'cuda', 'mps', or 'cpu'
    model_id="YatharthS/LuxTTS",
    reference_audio=None,   # path to reference .wav/.mp3 for voice cloning
    num_steps=4,
    speed=2.0,
    rms=0.01,
    t_shift=0.9,
    ref_duration=5.0,
)
tts.speak("Offline high-quality speech")
```

- Outputs 48kHz WAV
- Voice cloning: place reference audio in `~/.config/scitex/audio/reference/`
- Environment: `SCITEX_AUDIO_LUXTTS_REFERENCE` for reference audio path
- Environment: `SCITEX_AUDIO_LUXTTS_TRIM_START` to trim hallucinated preamble (seconds)

Install: `pip install scitex-audio[luxtts]`

## GoogleTTS

```python
from scitex_audio import GoogleTTS

tts = GoogleTTS(
    lang="en",              # language code (default: 'en')
    slow=False,
    speed=1.5,              # speed multiplier via pydub (requires ffmpeg)
)
tts.speak("Hello in English")
tts.speak("Bonjour", voice="fr")   # override language per call
```

Supported languages include: `en`, `es`, `fr`, `de`, `it`, `pt`, `ru`, `ja`, `ko`, `zh-CN`, `zh-TW`, `ar`, `hi`, `nl`, `pl`, `sv`, `tr`, `vi`

Install: `pip install scitex-audio[gtts]`

## SystemTTS (pyttsx3)

```python
from scitex_audio import SystemTTS

tts = SystemTTS(
    rate=150,               # words per minute
    volume=1.0,             # 0.0 to 1.0
    voice=None,             # voice name or ID
)
tts.speak("Offline system speech")
tts.speak_direct("Direct without file")  # faster, no temp file
```

Platform support:
- Linux: `espeak-ng` — `sudo apt install espeak-ng libespeak1`
- Windows: SAPI5 (built-in)
- macOS: NSSpeechSynthesizer (built-in)

Install: `pip install scitex-audio[pyttsx3]`

## KokoroTTS (Japanese, offline)

```python
from scitex_audio import KokoroTTS

tts = KokoroTTS(
    voice="jf_alpha:0.62+jf_tebukuro:0.38",   # one voice of the model, or a blend
    readings={"数": "カズ"},                    # readings in katakana
    pace=430,               # morae a minute to aim at (model speed 0.9 to 1.4); None: its own
    model_dir=None,         # reads SCITEX_AUDIO_KOKORO_MODEL_DIR
    num_threads=4,
)
tts.speak("数は 6 件です。")
```

- Environment: `SCITEX_AUDIO_KOKORO_MODEL_DIR`, a folder with `kokoro-v1.0.onnx` and
  `voices-v1.0.bin` from https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0.
  Nothing is downloaded; a missing file is an error.
- Raises `ReadingInDoubtError` before speaking and names each word, see
  [03_python-api](03_python-api.md). It speaks on this machine, not over the relay.
- `speed` and `rate` have no effect, use `pace`.

Install: `pip install 'scitex-audio[kokoro]'` (Python 3.12 and below, as `misaki`)

### Size and licences

Installing the extra fetches about 600 MB of packages, so it is in neither `all` nor `dev`.
The two model files are never downloaded: you put them into the folder yourself.

| Part | For | Size on disk | Licence |
|---|---|---|---|
| unidic-lite 1.0.8 | reading of the voice | 249 MB | MIT; its dictionary UniDic: GPL, LGPL or BSD, as you choose |
| sudachidict-core 20261015 | second dictionary of the check | 193 MB | Apache-2.0 |
| sudachipy 0.7.0 | its program | 5 MB | Apache-2.0 |
| pyopenjtalk-plus 0.4.1.post11 | first dictionary of the check | 139 MB | MIT; Open JTalk, HTS Engine, MeCab and the dictionary: BSD terms; a voice inside, not used here: CC BY 3.0 |
| misaki 0.9.4 | phonemes for the voice | 15 MB | Apache-2.0 |
| kokoro-v1.0.onnx | the model, not in the extra | 311 MB | Apache-2.0, as its page says |
| voices-v1.0.bin | the voices, not in the extra | 27 MB | Apache-2.0, as its page says |

### Credit to show

The maker of the voice names two recordings under CC BY among its training audio, and CC BY
asks for a credit. When you publish speech of this voice, show these lines with it, for
example at the end of a video or on its page. The program does not add them for you:

```text
Voice: synthesized with Kokoro-82M (Apache License 2.0).
Part of its training audio:
Koniwa "tnc" (Television Nishinippon Corporation, CC BY 3.0),
The SIWIS French Speech Synthesis Database (CC BY 4.0).
```

Links: [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M),
[Koniwa](https://github.com/koniwa/koniwa),
[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/),
[SIWIS](https://hdl.handle.net/10283/2353),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Installing all backends

```bash
pip install scitex-audio[all]          # without kokoro (about 600 MB)
# or selectively:
pip install scitex-audio[gtts,pyttsx3]
pip install scitex-audio[elevenlabs]
pip install scitex-audio[luxtts]
```
