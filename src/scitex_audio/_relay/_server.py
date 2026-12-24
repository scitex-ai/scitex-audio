#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_relay/_server.py

"""HTTP relay server (``scitex-audio relay``) for remote audio playback.

A machine with speakers runs this; remote agents reach it over an SSH
``RemoteForward`` and POST text to ``/speak``. Plain HTTP (stdlib
``http.server``), unlike the MCP server.

Endpoints:
    POST /speak          - speak text (``{"text": ..., "backend": ...}``)
    GET  /health         - health check
    GET  /list_backends  - available TTS backends and fallback order
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

import scitex_logging as slogging

log = slogging.getLogger(__name__)

__all__ = ["run_relay_server"]


def _backends_payload() -> dict:
    """Same JSON as the ``audio_available_backends`` MCP tool."""
    from .._mcp import server_tools as _st

    return json.loads(_st.available_backends_tool())


def run_relay_server(
    host: Optional[str] = None, port: Optional[int] = None, force: bool = False
) -> None:
    """Run HTTP relay server for remote audio playback.

    This exposes simple REST endpoints that remote agents can connect to.
    Unlike the MCP server, this uses standard HTTP POST/GET.

    Args:
        host: Host to bind to (default: 0.0.0.0)
        port: Port to listen on (default: 31293)
        force: If True, kill any existing process using the port

    Endpoints:
        POST /speak - Speak text
        GET /health - Health check
        GET /list_backends - List available backends
    """
    from .._branding import BRAND_NAME, DEFAULT_HOST, DEFAULT_PORT

    host = host or DEFAULT_HOST
    port = port or DEFAULT_PORT

    if force:
        from .._utils import kill_process_on_port

        kill_process_on_port(port)

    try:
        from http.server import BaseHTTPRequestHandler, HTTPServer
    except ImportError as e:
        raise RuntimeError(f"HTTP server not available: {e}") from e

    class RelayHandler(BaseHTTPRequestHandler):
        """HTTP handler for audio relay requests."""

        def _send_json(self, data: dict, status: int = 200) -> None:
            """Send JSON response."""
            body = json.dumps(data, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            """Handle CORS preflight."""
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            """Handle GET requests."""
            if self.path == "/health":
                self._send_json({"status": "healthy", "server": BRAND_NAME})
            elif self.path == "/list_backends":
                self._send_json(_backends_payload())
            else:
                self._send_json({"error": "Not found"}, 404)

        def do_POST(self) -> None:
            """Handle POST requests."""
            if self.path == "/speak":
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                try:
                    data = json.loads(body.decode("utf-8"))
                    # Import speak directly from audio module (not MCP tool)
                    from .. import speak as tts_speak
                    from .._cross_process_lock import AudioPlaybackLock

                    # Acquire lock for FIFO
                    lock = AudioPlaybackLock()
                    lock.acquire(timeout=120.0)
                    try:
                        tts_speak(
                            text=data.get("text", ""),
                            backend=data.get("backend"),
                            voice=data.get("voice"),
                            rate=data.get("rate", 150),
                            speed=data.get("speed", 1.5),
                            play=data.get("play", True),
                            fallback=data.get("fallback", True),
                            mode="local",
                        )
                    finally:
                        lock.release()

                    self._send_json(
                        {
                            "success": True,
                            "text": data.get("text", ""),
                            "played": True,
                            "timestamp": datetime.now().isoformat(),
                        }
                    )
                except Exception as e:
                    self._send_json({"success": False, "error": str(e)}, 500)
            else:
                self._send_json({"error": "Not found"}, 404)

        def log_message(self, format: str, *args) -> None:
            """Suppress default logging."""
            pass

    log.info(f"Starting {BRAND_NAME} relay server on {host}:{port}")
    log.info("Endpoints: POST /speak, GET /health, GET /list_backends")
    server = HTTPServer((host, port), RelayHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down relay server")
        server.shutdown()


# EOF
