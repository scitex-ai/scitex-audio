---
description: |
  [TOPIC] Python API
  [DETAILS] Public callables — speak, generate_bytes, available_backends, get_tts, transcribe, check_wsl_audio, stop_speech.
tags: [scitex-audio-python-api]
---

# Python API

## Imports

```python
import scitex_audio
# or via umbrella:
import scitex.audio
```

## TTS (text-to-speech)

```python
from scitex_audio import speak, generate_bytes, available_backends, get_tts

speak("Hello world")                              # smart routing + fallback
speak("Hi", backend="gtts")                       # force a backend

mp3 = generate_bytes("Render to bytes")           # no playback
backends = available_backends()                   # ['gtts', 'pyttsx3', ...]
tts = get_tts("elevenlabs", voice="Rachel")       # explicit handle
```

## Round trip: did the voice say it right?

```python
r = speak("18 件を選びました。", voice="ja", round_trip=True)   # off by default
r["round_trip"]["differences"]     # places to listen to: expected / heard

check_speech("narration.wav", text)   # the same for a recording you have
```

Needs `pip install 'scitex-audio[round-trip]'`. Runs on this machine. A difference is a hint:
the recognizer mishears too, so listen before you change the text. No difference is no proof
either: 数 spoken as すう instead of かず is written 数 again.

## Japanese: is every word read right?

```python
from scitex_audio import normalize_japanese, check_japanese_readings, speak

normalize_japanese("2 日分のデータ 110 件")          # 'フツカブンのデータ ヒャクジュッケン'
r = check_japanese_readings("これは B 案です")        # ok, kana, doubts, unreadable
r["unreadable"]                                     # ['B']: the voice would leave it out
speak("これは B 案です", backend="kokoro", readings={"B": "ビー"})
```

`doubts` holds the words that OpenJTalk and Sudachi both read in another way than the voice:
`{"word", "voice", "dictionaries"}`. `speak(..., backend="kokoro")` raises `ReadingInDoubtError`
while there are any. Write readings in katakana. Numbers with a counter may be in digits or in
kanji (二日分, 三件); where the kanji can be another word (一行, 一人前, 三人組, 二三日) they are left
to the dictionaries.

No doubt is no proof: all three can be wrong in the same way. Known misses, give a reading:
辛い (カライ), 市場 (イチバ), 人気のない (ヒトケ), 生物 as food (ナマモノ), 表に出る (オモテ).

Two checks are needed, because each misses what the other finds:

| Check | When | Finds | Misses |
|---|---|---|---|
| `check_japanese_readings(text)` | before speaking | a wrong reading that turns back into the same kanji: 数 (かず) said as すう | a word that is read right but sounds like another one |
| `check_speech(audio, text)` | after speaking | words that a listener takes for another word | 数 said as すう: it is transcribed as 数 again |

## STT (speech-to-text, whisper.cpp)

```python
from scitex_audio import transcribe, available_models, find_whisper_cli

text = transcribe("recording.wav", model="base")
models = available_models()                       # installed whisper models
binary = find_whisper_cli()                       # locate whisper-cli binary
```

## Diagnostics & control

```python
from scitex_audio import (
    check_wsl_audio, check_local_audio_available, stop_speech,
)

check_wsl_audio()                                 # dict of routing diagnostics
check_local_audio_available()
stop_speech()                                     # interrupt current playback
```

## Queue + concurrency

`speak()` uses an internal sequential queue so concurrent agents don't
overlap. See [12_mcp-tools-for-ai-agents.md](12_mcp-tools-for-ai-agents.md)
for the equivalent MCP tools and queue inspection.

## Backends and routing

See [14_available-backends.md](14_available-backends.md) for backend details
and [15_smart-routing.md](15_smart-routing.md) for the WSL/relay model.
