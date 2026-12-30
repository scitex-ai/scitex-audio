Backends
========

SciTeX Audio supports four TTS backends with automatic fallback, and a Japanese one
(Kokoro) that speaks only when it is asked for by name. When no backend
is specified, the system tries each in order until one succeeds.

Fallback Order
--------------

1. **ElevenLabs** → 2. **LuxTTS** → 3. **Google TTS** → 4. **System TTS**

ElevenLabs
----------

High-quality commercial TTS with natural-sounding voices.

- **Quality:** Best
- **Cost:** Paid (API key required)
- **Internet:** Required
- **Default speed:** 1.2x

.. code-block:: python

   speak("Hello", backend="elevenlabs", speed=1.2)

.. code-block:: bash

   export SCITEX_AUDIO_ELEVENLABS_API_KEY="your-api-key"

LuxTTS
------

Open-source TTS with voice cloning support. Based on
`LuxTTS <https://github.com/ysharma3501/LuxTTS>`_ (Apache 2.0).

- **Quality:** High (48kHz output)
- **Cost:** Free
- **Internet:** First model download only
- **Default speed:** 2.0x
- **CPU performance:** ~1.27x realtime factor (near-realtime)

.. code-block:: python

   speak("Hello", backend="luxtts", speed=2.0)

   # Control CPU threads
   speak("Hello", backend="luxtts", num_threads=4)

Features:

- Voice cloning from reference audio samples
- Singleton model caching (7.5s init, then instant)
- Encoded prompt caching per reference audio
- Automatic device detection (CUDA/MPS/CPU)

Place reference audio files in ``~/.scitex/audio/reference/`` for voice cloning.
Without reference audio, a generic voice is used.

Google TTS (gTTS)
-----------------

Free cloud-based TTS via Google Translate's speech synthesis.

- **Quality:** Good
- **Cost:** Free
- **Internet:** Required
- **Default speed:** 1.5x

.. code-block:: python

   speak("Bonjour", backend="gtts", voice="fr", speed=1.5)

Supports many languages via the ``voice`` parameter (ISO language codes).

System TTS (pyttsx3)
--------------------

Offline TTS using the system's speech synthesis engine (espeak on Linux, SAPI5 on Windows).

- **Quality:** Basic
- **Cost:** Free
- **Internet:** Not required
- **Default speed:** 150 words per minute

.. code-block:: python

   speak("Hello", backend="pyttsx3", rate=200)

.. code-block:: bash

   # Linux: install espeak
   apt install espeak-ng

Kokoro (Japanese)
-----------------

Offline Japanese voice, `Kokoro <https://huggingface.co/hexgrad/Kokoro-82M>`_ v1.0
(Apache 2.0) on the CPU. It never falls back to another voice, and it refuses to speak
while the reading of a word is in doubt.

- **Quality:** High (24kHz output)
- **Cost:** Free
- **Internet:** Not required; the model is never downloaded
- **Python:** 3.12 and below

.. code-block:: bash

   pip install "scitex-audio[kokoro]"
   # a folder with kokoro-v1.0.onnx and voices-v1.0.bin
   export SCITEX_AUDIO_KOKORO_MODEL_DIR=/path/to/kokoro

.. code-block:: python

   speak("これは B 案です。", backend="kokoro", readings={"B": "ビー"})

Two checks are needed. ``check_japanese_readings(text)`` finds a wrong reading that turns
back into the same kanji (数 said as すう). ``check_speech(audio, text)`` finds words that
sound like another word.

Checking Available Backends
---------------------------

.. code-block:: python

   from scitex_audio import available_backends, FALLBACK_ORDER

   # List installed backends
   print(available_backends())  # ['gtts', 'pyttsx3']

   # See the fallback order
   print(FALLBACK_ORDER)  # ['elevenlabs', 'luxtts', 'gtts', 'pyttsx3']

.. code-block:: bash

   scitex-audio backends
