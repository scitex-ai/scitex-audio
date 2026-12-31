"""MCP handlers for listing speech backends and their voices."""

import asyncio


async def list_backends_handler(available_fn=None, fallback_order=None) -> dict:
    """List available TTS backends.

    Args:
        available_fn: Injectable available-backends function (testing).
            Defaults to ``scitex_audio.available_backends``.
        fallback_order: Injectable fallback order (testing). Defaults to
            ``scitex_audio.FALLBACK_ORDER``.
    """
    try:
        if available_fn is None or fallback_order is None:
            from .. import FALLBACK_ORDER, available_backends

            if available_fn is None:
                available_fn = available_backends
            if fallback_order is None:
                fallback_order = FALLBACK_ORDER

        backends = available_fn()

        info = []
        for b in fallback_order:
            available = b in backends
            desc = {
                "elevenlabs": "ElevenLabs - Paid, high quality",
                "gtts": "Google TTS - Free, requires internet",
                "pyttsx3": "System TTS - Offline, uses espeak/SAPI5",
            }
            info.append(
                {
                    "name": b,
                    "available": available,
                    "description": desc.get(b, ""),
                }
            )

        # Determine actual default based on fallback order
        default = None
        for b in fallback_order:
            if b in backends:
                default = b
                break

        return {
            "success": True,
            "backends": info,
            "available": backends,
            "default": default,
        }

    except Exception as e:
        return {"success": False, "error": str(e)}


async def list_voices_handler(backend: str = "gtts", get_tts_fn=None) -> dict:
    """List available voices for a backend.

    Args:
        get_tts_fn: Injectable engine factory (testing). Defaults to
            ``scitex_audio.get_tts``.
    """
    try:
        if get_tts_fn is not None:
            get_tts = get_tts_fn
        else:
            from .. import get_tts

        loop = asyncio.get_event_loop()

        def do_list():
            tts = get_tts(backend)
            return tts.get_voices()

        voices = await loop.run_in_executor(None, do_list)

        return {
            "success": True,
            "backend": backend,
            "voices": voices,
            "count": len(voices),
        }

    except Exception as e:
        return {"success": False, "error": str(e)}
