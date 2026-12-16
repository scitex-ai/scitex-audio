"""Standalone launcher for the Audio App (``scitex-audio gui``).

This delegates to ``scitex_sdk.app.embed.run_standalone``, so the app runs
inside the SDK workspace shell, the same way it looks when mounted in the
Hub. The SDK is required: if it is missing the launcher exits with the
install command; it never falls back to a bare Django server.

Each folder under the working directory is a project. The Web API is served
at ``/api/v1/audio/`` for the local user, and the page at ``/``.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Optional

import click

#: Fixed GUI port of scitex-audio. 31293 is its relay; 3129X is full
#: (scitex-dev gui_registry), 31300 is live-paper and 31301 the SDK creator.
DEFAULT_PORT = 31302


def _require_sdk() -> Any:
    """Import django and the SDK launcher, or exit with the install hint."""
    try:
        import django
        from scitex_sdk.app import hosts_to_allow
        from scitex_sdk.app.embed import run_standalone
    except ImportError:
        click.echo(
            "The Audio App requires the [server] extra (scitex-sdk[gui], django). "
            "Install it with:\n  pip install 'scitex-audio[server]'",
            err=True,
        )
        sys.exit(1)
    return django, hosts_to_allow, run_standalone


def run(
    port: int = DEFAULT_PORT,
    host: str = "127.0.0.1",
    open_browser: bool = True,
    desktop: bool = False,
    hot_reload: bool = False,
    working_dir: Optional[str] = None,
) -> None:
    """Serve the Audio App on exactly ``port`` (no drift to a free port)."""
    django, hosts_to_allow, run_standalone = _require_sdk()
    if working_dir:
        os.environ["SCITEX_WORKING_DIR"] = os.path.abspath(working_dir)
    os.environ.setdefault("SCITEX_WORKING_DIR", os.getcwd())
    # Binding to an address is the statement that it should be reachable on
    # it: add it to ALLOWED_HOSTS, or Django answers 400 to every request.
    contributed = hosts_to_allow(host)
    if contributed:
        hosts = [h for h in os.environ.get("SCITEX_AUDIO_ALLOWED_HOSTS", "").split(",") if h]
        os.environ["SCITEX_AUDIO_ALLOWED_HOSTS"] = ",".join(
            hosts + [h for h in contributed if h not in hosts]
        )
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scitex_audio._django.settings")

    click.echo(f"SciTeX Audio: http://{host}:{port}  (projects: {os.environ['SCITEX_WORKING_DIR']})")
    click.echo("Press Ctrl+C to stop")
    django.setup()
    run_standalone(
        app_module="scitex_audio._django",
        port=port,
        host=host,
        open_browser=open_browser,
        hot_reload=hot_reload,
        desktop=desktop,
        working_dir=os.environ["SCITEX_WORKING_DIR"],
    )
