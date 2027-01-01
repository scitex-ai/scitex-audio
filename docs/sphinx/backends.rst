Backends
========

SciTeX Audio supports four TTS backends with automatic fallback, and a Japanese one
(Kokoro) that speaks only when it is asked for by name. When no backend
is specified, the system tries each in order until one succeeds.

Size of an Install
------------------

.. list-table:: On disk, with everything it needs (Linux, Python 3.12)
   :header-rows: 1

   * - Install
     - Size
     - Note
   * - ``scitex-audio`` alone
     - 1.4 GB
     - the small install
   * - ``scitex-audio[all]``
     - 8.2 GB
     - 4.5 GB of it are GPU libraries of PyTorch

The sizes are sums over installed packages, measured in December 2026; other versions and
systems differ. Models are not included.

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

   pip install "scitex-audio[all]"
   # a folder with kokoro-v1.0.onnx and voices-v1.0.bin
   export SCITEX_AUDIO_KOKORO_MODEL_DIR=/path/to/kokoro

.. code-block:: python

   speak("これは B 案です。", backend="kokoro", readings={"B": "ビー"})

Two checks are needed. ``check_japanese_readings(text)`` finds a wrong reading that turns
back into the same kanji (数 said as すう). ``check_speech(audio, text)`` finds words that
sound like another word.

Use ``scitex_audio.kokoro_phonemes(text, readings=...)`` to inspect the raw
phoneme string for one utterance. It applies the same reading overrides as
Kokoro synthesis and needs the Japanese dictionaries only. The string is
returned before synthesis splits long text or validates the input against
the model.

Size and licences
~~~~~~~~~~~~~~~~~

The Japanese packages take about 600 MB. They come with ``all``, not with ``dev``.
The two model files are never downloaded: you put them into the folder yourself.

.. list-table:: On disk, as installed on Linux with Python 3.12
   :header-rows: 1

   * - Part
     - For
     - Size
     - Licence
   * - unidic-lite 1.0.8
     - reading of the voice
     - 249 MB
     - MIT; its dictionary UniDic: GPL, LGPL or BSD, as you choose
   * - sudachidict-core 20261015
     - second dictionary of the check
     - 193 MB
     - Apache-2.0
   * - sudachipy 0.7.0
     - its program
     - 5 MB
     - Apache-2.0
   * - pyopenjtalk-plus 0.4.1.post11
     - first dictionary of the check
     - 139 MB
     - MIT; Open JTalk, HTS Engine, MeCab and the dictionary: BSD terms; a voice inside, not used here: CC BY 3.0
   * - misaki 0.9.4
     - phonemes for the voice
     - 15 MB
     - Apache-2.0
   * - kokoro-v1.0.onnx
     - the model, not installed with it
     - 311 MB
     - Apache-2.0, as its page says
   * - voices-v1.0.bin
     - the voices, not installed with it
     - 27 MB
     - Apache-2.0, as its page says

Credit to show
~~~~~~~~~~~~~~

The maker of the voice names two recordings under CC BY among its training audio, and CC BY
asks for a credit. When you publish speech of this voice, show these lines with it, for
example at the end of a video or on its page. The program does not add them for you:

.. code-block:: text

   Voice: synthesized with Kokoro-82M (Apache License 2.0).
   Part of its training audio:
   Koniwa "tnc" (Television Nishinippon Corporation, CC BY 3.0),
   The SIWIS French Speech Synthesis Database (CC BY 4.0).

Links: `Kokoro-82M <https://huggingface.co/hexgrad/Kokoro-82M>`__,
`Koniwa <https://github.com/koniwa/koniwa>`__,
`CC BY 3.0 <https://creativecommons.org/licenses/by/3.0/>`__,
`SIWIS <https://hdl.handle.net/10283/2353>`__,
`CC BY 4.0 <https://creativecommons.org/licenses/by/4.0/>`__.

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
