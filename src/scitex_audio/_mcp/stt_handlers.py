#!/usr/bin/env python3
# Timestamp: "2026-03-26 (ywatanabe)"
# File: scitex-audio/src/scitex_audio/_mcp/stt_handlers.py

"""STT (Speech-to-Text) handlers for scitex.audio MCP server.

Provides audio_transcribe (whisper.cpp), audio_transcribe_and_diarize
(transcription + speaker identification), audio_diarize and audio_available_models.
"""

import json
from datetime import datetime
from typing import Optional

__all__ = [
    "register_stt_tools",
]


def register_stt_tools(mcp) -> None:
    """Register STT tools on the given FastMCP server instance.

    Args:
        mcp: FastMCP server instance.
    """

    @mcp.tool()
    def audio_compare_narration(
        text: str,
        heard: str,
        language: str,
        reading: Optional[str] = None,
        readings: Optional[dict[str, str]] = None,
    ) -> dict:
        """Compare intended and heard narration as Japanese or English readings."""
        from .. import compare_narration

        return compare_narration(
            text, heard, language=language, reading=reading, readings=readings
        )

    @mcp.tool()
    def audio_transcribe(
        audio_path: str,
        language: Optional[str] = "ja",
        model: str = "tiny",
        timeout: Optional[float] = None,
    ) -> str:
        """Transcribe any audio file to text locally using whisper.cpp — no cloud calls, no API keys. Converts any format (WAV / MP3 / OGG / M4A / FLAC / …) via ffmpeg, runs `whisper-cli` with the requested model (tiny / base / small / medium / large-v3-turbo), and returns the text. Drop-in replacement for `openai-whisper`, `faster-whisper`, OpenAI's cloud Whisper API, and `pydub` + external STT pipelines. Use whenever the user asks to "transcribe this audio", "speech to text", "convert this .wav / .mp3 to text", "whisper this recording", "dictate this file", or has voice notes that need text.

        Args:
            audio_path: Path to audio file (WAV, MP3, OGG, etc.)
            language: Language code (e.g., "ja", "en"). None for auto-detect.
            model: Whisper model name (tiny, base, small, medium, large-v3-turbo)
            timeout: whisper-cli limit in seconds (default
                SCITEX_AUDIO_STT_TIMEOUT or 120; 0 = no limit)

        Returns:
            JSON string with transcription result, including a `quality`
            report (segment count, unique ratio, chars/min, loop status).
        """
        try:
            from .._stt import transcribe

            result = transcribe(
                audio_path=audio_path,
                language=language,
                model=model,
                timeout=timeout,
            )
            result["timestamp"] = datetime.now().isoformat()
            return json.dumps(result, indent=2)

        except Exception as e:
            return json.dumps(
                {
                    "success": False,
                    "error": str(e),
                    "audio_path": audio_path,
                },
                indent=2,
            )

    @mcp.tool()
    def audio_transcribe_and_diarize(
        audio_path: str,
        num_speakers: Optional[int] = None,
        language: Optional[str] = None,
        backend: str = "faster-whisper",
        model: Optional[str] = None,
        labels: str = "ja",
        top_k: int = 3,
        low_confidence: float = 0.6,
        out_dir: Optional[str] = None,
        on_loop: str = "raise",
    ) -> str:
        """Transcribe a meeting or interview locally AND label who said each line (speaker diarization), with a top-k speaker posterior per segment and low-confidence flags. faster-whisper (large-v3-turbo, VAD, beam 5) or whisper.cpp for text; sherpa-onnx (pyannote segmentation-3.0 + ERes2Net) for speakers — CPU-capable, no Hugging Face token, no audio upload. Output lines look like `[00:01:23] 人A(0.82): ...`. Every transcript is checked for Whisper hallucination loops. Use when the user asks to "transcribe this meeting with speakers", "who said what", "diarize this recording", "minutes from this audio", or "label speakers 人A/人B".

        Args:
            audio_path: Audio file (any format ffmpeg reads).
            num_speakers: Known number of speakers (improves accuracy).
            language: Language code such as "ja"; None to auto-detect.
            backend: "faster-whisper" (needs [stt] extra) or "whisper.cpp".
            model: Model name (default large-v3-turbo / tiny for whisper.cpp).
            labels: "ja" (人A), "en" (Speaker A) or a "{letter}" format.
            top_k: Posterior entries per segment.
            low_confidence: Top-1 posterior below this is flagged.
            out_dir: If set, write <stem>.txt/.srt/.json (mode 0600) here.
            on_loop: "raise" (fail on a hallucination loop), "warn" or "ignore".

        Returns:
            JSON string: success, quality, diarization summary, written
            paths and the labelled segments.
        """
        try:
            from pathlib import Path

            from .._transcription import (
                TranscriptQualityError,
                save_transcript,
                transcribe_and_diarize,
            )

            topts = {"backend": backend, "on_loop": on_loop}
            topts["model"] = model or (
                "tiny" if backend == "whisper.cpp" else "large-v3-turbo"
            )
            try:
                tr = transcribe_and_diarize(
                    audio_path,
                    num_speakers=num_speakers,
                    language=language,
                    labels=labels,
                    top_k=top_k,
                    low_confidence=low_confidence,
                    transcribe_options=topts,
                )
                ok, error = True, None
            except TranscriptQualityError as e:
                tr, ok, error = e.transcript, False, str(e)
            written = (
                {
                    k: str(v)
                    for k, v in save_transcript(
                        tr, out_dir, stem=Path(audio_path).stem
                    ).items()
                }
                if out_dir
                else {}
            )
            payload = {"success": ok, "error": error, "written": written}
            payload.update(tr.to_dict())
            payload["timestamp"] = datetime.now().isoformat()
            return json.dumps(payload, ensure_ascii=False, indent=2)
        except Exception as e:
            return json.dumps(
                {"success": False, "error": str(e), "audio_path": audio_path},
                indent=2,
            )

    @mcp.tool()
    def audio_diarize(
        audio_path: str,
        num_speakers: Optional[int] = None,
        labels: str = "ja",
        top_k: int = 3,
        low_confidence: float = 0.6,
        min_speaker_seconds: Optional[float] = None,
    ) -> str:
        """Speaker diarization only — "who spoke when" — locally on CPU with sherpa-onnx (pyannote segmentation-3.0 + ERes2Net embeddings): no Hugging Face token, no audio upload, models fetched once. Returns speaker turns labelled 人A/人B/… (or Speaker A/B) with a top-k posterior and a low-confidence flag per turn, plus talk time per speaker. Use when the user asks "how many speakers", "who talks when", "split this recording by speaker", or needs speaker turns without text. For text + speakers use `audio_transcribe_and_diarize`.

        Args:
            audio_path: Audio file (any format ffmpeg reads).
            num_speakers: Known number of speakers (improves accuracy).
            labels: "ja" (人A), "en" (Speaker A) or a "{letter}" format.
            top_k: Posterior entries per turn.
            low_confidence: Top-1 posterior below this is flagged.
            min_speaker_seconds: Fold speakers with less talk time into the
                nearest one (default min(20 s, 5% of speech) when the count
                is unknown).

        Returns:
            JSON string: success, speakers, summary, turns, labels.
        """
        try:
            from .._transcription import diarize

            d = diarize(
                audio_path,
                num_speakers=num_speakers,
                top_k=top_k,
                labels=labels,
                low_confidence=low_confidence,
                min_speaker_seconds=min_speaker_seconds,
            )
            payload = {"success": True, **d.to_dict()}
            payload["timestamp"] = datetime.now().isoformat()
            return json.dumps(payload, ensure_ascii=False, indent=2)
        except Exception as e:
            return json.dumps(
                {"success": False, "error": str(e), "audio_path": audio_path},
                indent=2,
            )

    @mcp.tool()
    def audio_available_models() -> str:
        """List the whisper.cpp models available locally (tiny / base / small / medium / large-v3-turbo) and whether the `whisper-cli` binary was found on PATH. Use when the user asks "which whisper models do I have?", "is whisper installed?", "list STT models", or before calling `audio_transcribe` to pick an appropriate model size/speed trade-off.

        Returns:
            JSON string with available model names and whisper-cli status
        """
        try:
            from .._stt import available_models, find_whisper_cli

            cli = find_whisper_cli()
            models = available_models()

            return json.dumps(
                {
                    "success": True,
                    "whisper_cli": cli,
                    "whisper_cli_available": cli is not None,
                    "available_models": models,
                    "timestamp": datetime.now().isoformat(),
                },
                indent=2,
            )

        except Exception as e:
            return json.dumps({"success": False, "error": str(e)}, indent=2)


# EOF
