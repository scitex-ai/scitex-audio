#!/usr/bin/env python3
# Timestamp: 2026-10-06
"""Deterministic, key-safe, testable, artifact-verifiable TTS providers.

Private Beta video pipeline contract. No mocks: hand-rolled fakes expose
only the surface each engine touches; no test needs network or real keys.
Sentinel credential values assert nothing is printed or persisted.
"""

import json
import os

import pytest

from scitex_audio import _tts_artifacts as artifacts
from scitex_audio._engines._elevenlabs_engine import ElevenLabsTTS
from scitex_audio._engines._gtts_engine import GoogleTTS
from scitex_audio._engines._luxtts_engine import LuxTTS
from scitex_audio._engines._pyttsx3_engine import SystemTTS
from scitex_audio._tts import TTS

SENTINEL = "SENTINEL-CRED-9f8a7b6c5d4e"


@pytest.fixture
def env_save_restore():
    keys = ("ELEVENLABS_API_KEY", "SCITEX_AUDIO_ELEVENLABS_API_KEY")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# --------------------------------------------------------------------------- #
# Hand-rolled fakes                                                           #
# --------------------------------------------------------------------------- #
class _FakeTextToSpeech:
    def __init__(self, audio_chunks):
        self._audio_chunks = audio_chunks
        self.convert_calls = []

    def convert(self, **kwargs):
        self.convert_calls.append(kwargs)
        return list(self._audio_chunks)


class _FakeVoice:
    def __init__(self, name, voice_id, labels=None):
        self.name = name
        self.voice_id = voice_id
        self.labels = labels or {}


class _FakeVoicesEndpoint:
    def __init__(self, voices=None):
        self._voices = voices or []

    def get_all(self):
        class _Resp:
            pass

        resp = _Resp()
        resp.voices = self._voices
        return resp


class _FakeElevenLabsClient:
    def __init__(self, audio_chunks=(b"chunk1", b"chunk2"), voices=None):
        self.text_to_speech = _FakeTextToSpeech(audio_chunks)
        self.voices = _FakeVoicesEndpoint(voices=voices)


class _FakeGTTSInstance:
    def __init__(self, text, lang, slow):
        self.text = text
        self.lang = lang
        self.slow = slow

    def save(self, path):
        with open(path, "wb") as f:
            f.write(b"fake-mp3-bytes")

    def write_to_fp(self, buffer):
        buffer.write(b"fake-mp3-bytes")


class _FakeGTTSFactory:
    def __init__(self):
        self.calls = []

    def __call__(self, text, lang, slow):
        self.calls.append({"text": text, "lang": lang, "slow": slow})
        return _FakeGTTSInstance(text, lang, slow)


class _FakePyttsx3Voice:
    def __init__(self, name, vid):
        self.name = name
        self.id = vid


class _FakePyttsx3Engine:
    def __init__(self, voices):
        self._voices = voices
        self.saved = []

    def getProperty(self, name):
        assert name == "voices"
        return list(self._voices)

    def setProperty(self, name, value):
        pass

    def save_to_file(self, text, path):
        self.saved.append((text, path))
        with open(path, "wb") as f:
            f.write(b"fake-wav-bytes")

    def runAndWait(self):
        pass


# --------------------------------------------------------------------------- #
# Determinism                                                                 #
# --------------------------------------------------------------------------- #
class TestDeterminism:
    def test_fingerprint_stable_for_same_request(self):
        # Arrange
        tts = ElevenLabsTTS(api_key=SENTINEL, client=_FakeElevenLabsClient())
        # Act
        first = tts.fingerprint("Hello Private Beta")
        second = tts.fingerprint("Hello Private Beta")
        # Assert
        assert first == second
        assert len(first) == 64

    def test_fingerprint_changes_with_text(self):
        # Arrange
        tts = ElevenLabsTTS(api_key=SENTINEL, client=_FakeElevenLabsClient())
        # Act
        base = tts.fingerprint("Hello")
        other = tts.fingerprint("Hello!")
        # Assert
        assert base != other

    def test_fingerprint_changes_with_voice(self):
        # Arrange
        first = ElevenLabsTTS(voice="adam", client=_FakeElevenLabsClient())
        second = ElevenLabsTTS(voice="rachel", client=_FakeElevenLabsClient())
        # Act
        fp_first = first.fingerprint("same text")
        fp_second = second.fingerprint("same text")
        # Assert
        assert fp_first != fp_second

    def test_canonical_json_ignores_key_order(self):
        # Arrange
        desc_a = artifacts.describe_request(
            "elevenlabs", "hi", "vid", {"b": 2, "a": 1}
        )
        desc_b = artifacts.describe_request(
            "elevenlabs", "hi", "vid", {"a": 1, "b": 2}
        )
        # Act
        fp_a = artifacts.request_fingerprint(desc_a)
        fp_b = artifacts.request_fingerprint(desc_b)
        # Assert
        assert fp_a == fp_b

    def test_deterministic_filename_stable(self):
        # Arrange
        fp = "ab" * 32
        # Act
        first = artifacts.deterministic_filename("elevenlabs", fp, "mp3")
        second = artifacts.deterministic_filename("elevenlabs", fp, ".mp3")
        # Assert
        assert first == second == f"elevenlabs-{fp[:16]}.mp3"

    def test_each_provider_describe_is_pure_and_stable(self):
        # Arrange
        engines = [
            ElevenLabsTTS(voice="adam", client=_FakeElevenLabsClient()),
            GoogleTTS(lang="fr"),
            SystemTTS(rate=150, volume=1.0),
            LuxTTS(device="cpu"),
        ]
        # Act / Assert
        for engine in engines:
            first = engine.describe_request("pipeline line one")
            second = engine.describe_request("pipeline line one")
            assert first == second
            assert engine.fingerprint("pipeline line one") == engine.fingerprint(
                "pipeline line one"
            )
            assert not artifacts.contains_secret(first)

    def test_gtts_lang_resolution_matches_synthesis(self):
        # Arrange
        factory = _FakeGTTSFactory()
        tts = GoogleTTS(lang="en", gtts_factory=factory)
        tts.config["voice"] = "French"
        # Act
        described = tts.describe_request("bonjour")
        # Assert
        assert described["voice_id"] == "fr"
        assert described["params"]["lang"] == "fr"


# --------------------------------------------------------------------------- #
# Key safety: never print or persist credentials                              #
# --------------------------------------------------------------------------- #
class TestKeySafety:
    def test_elevenlabs_repr_hides_key_value(self):
        # Arrange
        tts = ElevenLabsTTS(api_key=SENTINEL, client=_FakeElevenLabsClient())
        # Act
        shown = repr(tts) + str(tts)
        # Assert
        assert SENTINEL not in shown
        assert artifacts.REDACTED in shown

    def test_elevenlabs_repr_when_unset_shows_none(self):
        # Arrange
        tts = ElevenLabsTTS(client=_FakeElevenLabsClient())
        # Act
        shown = repr(tts)
        # Assert
        assert "api_key=None" in shown

    def test_tts_facade_repr_hides_key_value(self):
        # Arrange
        tts = TTS(api_key=SENTINEL, client=_FakeElevenLabsClient())
        # Act
        shown = repr(tts)
        # Assert
        assert SENTINEL not in shown
        assert artifacts.REDACTED in shown

    def test_has_api_key_is_boolean_only(self):
        # Arrange
        with_key = ElevenLabsTTS(api_key=SENTINEL, client=_FakeElevenLabsClient())
        without_key = ElevenLabsTTS(client=_FakeElevenLabsClient())
        # Act / Assert
        assert with_key.has_api_key is True
        assert without_key.has_api_key is False

    def test_missing_key_error_hides_value(self, env_save_restore):
        # Arrange
        os.environ.pop("ELEVENLABS_API_KEY", None)
        os.environ.pop("SCITEX_AUDIO_ELEVENLABS_API_KEY", None)
        tts = ElevenLabsTTS()
        # Act
        with pytest.raises(ValueError) as excinfo:
            tts.require_api_key()
        # Assert
        assert SENTINEL not in str(excinfo.value)
        assert "SCITEX_AUDIO_ELEVENLABS_API_KEY" in str(excinfo.value)

    def test_real_path_without_key_fails_closed(self, env_save_restore, tmp_path):
        # Arrange
        os.environ.pop("ELEVENLABS_API_KEY", None)
        os.environ.pop("SCITEX_AUDIO_ELEVENLABS_API_KEY", None)
        tts = ElevenLabsTTS()  # no injected client -> real path
        # Act
        with pytest.raises(ValueError):
            tts.synthesize("hi", str(tmp_path / "out.mp3"))
        # Assert (no file, no key material anywhere)
        assert not (tmp_path / "out.mp3").exists()

    def test_describe_request_refuses_secret_params(self):
        # Arrange / Act
        with pytest.raises(ValueError):
            artifacts.describe_request(
                "elevenlabs", "hi", "vid", {"api_key": SENTINEL}
            )
        # Assert (implicit: raised before any persistence)

    def test_write_manifest_refuses_secrets(self, tmp_path):
        # Arrange
        bad = {"schema": artifacts.MANIFEST_SCHEMA, "api_key": SENTINEL}
        # Act
        with pytest.raises(ValueError):
            artifacts.write_manifest(bad, tmp_path / "bad.json")
        # Assert
        assert not (tmp_path / "bad.json").exists()

    def test_safe_config_strips_secret_keys(self):
        # Arrange
        tts = GoogleTTS()
        tts.config["api_key"] = SENTINEL
        # Act
        safe = tts._safe_config()
        # Assert
        assert SENTINEL not in json.dumps(safe)


# --------------------------------------------------------------------------- #
# Artifact verifiability                                                      #
# --------------------------------------------------------------------------- #
class TestArtifactRoundTrip:
    def test_elevenlabs_manifest_round_trip(self, tmp_path):
        # Arrange
        fake = _FakeElevenLabsClient(audio_chunks=[b"audio", b"data"])
        tts = ElevenLabsTTS(api_key=SENTINEL, client=fake)
        audio = tmp_path / "line.mp3"
        # Act
        result = tts.synthesize_with_manifest("Hello Private Beta", str(audio))
        manifest = json.loads(result["manifest_path"].read_text())
        verdict = artifacts.verify_artifact(
            result["audio_path"], result["manifest_path"]
        )
        # Assert
        assert audio.read_bytes() == b"audiodata"
        assert verdict["ok"] is True
        assert verdict["errors"] == []
        assert manifest["fingerprint"] == result["fingerprint"]
        assert manifest["fingerprint"] == tts.fingerprint("Hello Private Beta")
        assert SENTINEL not in result["manifest_path"].read_text()
        assert manifest["output"]["sha256"] == result["sha256"]

    def test_verify_detects_tampered_audio(self, tmp_path):
        # Arrange
        fake = _FakeElevenLabsClient(audio_chunks=[b"audio"])
        tts = ElevenLabsTTS(api_key=SENTINEL, client=fake)
        audio = tmp_path / "line.mp3"
        result = tts.synthesize_with_manifest("Hello", str(audio))
        # Act
        audio.write_bytes(b"tampered-bytes")
        verdict = artifacts.verify_artifact(
            result["audio_path"], result["manifest_path"]
        )
        # Assert
        assert verdict["ok"] is False
        assert any("sha256" in err for err in verdict["errors"])

    def test_gtts_manifest_round_trip(self, tmp_path):
        # Arrange (speed=1.0 takes the direct-save path: no ffmpeg needed)
        tts = GoogleTTS(lang="en", speed=1.0, gtts_factory=_FakeGTTSFactory())
        audio = tmp_path / "line.mp3"
        # Act
        result = tts.synthesize_with_manifest("Hello pipeline", str(audio))
        verdict = artifacts.verify_artifact(
            result["audio_path"], result["manifest_path"]
        )
        # Assert
        assert verdict["ok"] is True
        assert result["manifest_path"].exists()

    def test_pyttsx3_manifest_round_trip(self, tmp_path):
        # Arrange
        voices = [_FakePyttsx3Voice("Zoe", "zoe-id"), _FakePyttsx3Voice("Amy", "amy-id")]
        tts = SystemTTS(engine=_FakePyttsx3Engine(voices))
        audio = tmp_path / "line.wav"
        # Act
        result = tts.synthesize_with_manifest("Hello offline", str(audio))
        verdict = artifacts.verify_artifact(
            result["audio_path"], result["manifest_path"]
        )
        # Assert
        assert verdict["ok"] is True

    def test_tts_facade_manifest_round_trip(self, tmp_path):
        # Arrange
        tts = TTS(api_key=SENTINEL, client=_FakeElevenLabsClient([b"bytes"]))
        audio = tmp_path / "facade.mp3"
        # Act
        result = tts.synthesize_with_manifest("Facade line", str(audio))
        verdict = artifacts.verify_artifact(
            result["audio_path"], result["manifest_path"]
        )
        # Assert
        assert verdict["ok"] is True
        assert SENTINEL not in result["manifest_path"].read_text()

    def test_manifest_has_no_source_text(self, tmp_path):
        # Arrange
        fake = _FakeElevenLabsClient(audio_chunks=[b"x"])
        tts = ElevenLabsTTS(api_key=SENTINEL, client=fake)
        audio = tmp_path / "line.mp3"
        # Act
        result = tts.synthesize_with_manifest("secret script words", str(audio))
        raw = result["manifest_path"].read_text()
        # Assert
        assert "secret script words" not in raw
        assert artifacts.sha256_text("secret script words") in raw


# --------------------------------------------------------------------------- #
# Deterministic voice listings                                                #
# --------------------------------------------------------------------------- #
class TestDeterministicVoices:
    def test_elevenlabs_custom_voices_sorted(self):
        # Arrange
        voices = [
            _FakeVoice("Zulu", "z-id"),
            _FakeVoice("Alpha", "a-id"),
            _FakeVoice("Alpha", "a2-id"),
        ]
        tts = ElevenLabsTTS(
            api_key=SENTINEL, client=_FakeElevenLabsClient(voices=voices)
        )
        # Act
        custom = [v for v in tts.get_voices() if v.get("type") == "custom"]
        # Assert
        assert [(v["name"], v["id"]) for v in custom] == [
            ("Alpha", "a-id"),
            ("Alpha", "a2-id"),
            ("Zulu", "z-id"),
        ]

    def test_system_voices_sorted(self):
        # Arrange
        voices = [_FakePyttsx3Voice("Zoe", "z"), _FakePyttsx3Voice("Amy", "a")]
        tts = SystemTTS(engine=_FakePyttsx3Engine(voices))
        # Act
        listed = tts.get_voices()
        # Assert
        assert [v["name"] for v in listed] == ["Amy", "Zoe"]


# EOF
