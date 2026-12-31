#!/usr/bin/env python3
# File: scitex-audio/src/scitex_audio/_relay/__init__.py

"""Remote audio relay: the HTTP client agents use and the server with speakers.

- :mod:`._client` -- :class:`RelayClient`, :func:`relay_speak`, ...
- :mod:`._server` -- :func:`run_relay_server` (``scitex-audio relay``)
"""

from ._client import (
    RelayClient,
    get_relay_client,
    is_relay_available,
    relay_speak,
    reset_relay_client,
)
from ._server import run_relay_server

__all__ = [
    "RelayClient",
    "get_relay_client",
    "reset_relay_client",
    "relay_speak",
    "is_relay_available",
    "run_relay_server",
]

# EOF
