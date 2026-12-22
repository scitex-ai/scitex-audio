#!/usr/bin/env python3
"""``gui`` command group: the standalone Audio App (serve / open / status / stop).

This follows the canonical ``gui`` group (general skill, CLI §12) and the
scitex-stats launcher. The server lifecycle comes from
``scitex_sdk.app.embed``:

- ``serve_gui`` runs the server in the foreground and records a state file.
- ``gui_status`` and ``gui_stop`` read that state file.
- ``open`` starts a detached ``gui serve`` if none is running.

The base CLI registers this group without the [server] extra; each verb
fails with the install hint only when it actually needs the SDK.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import click

from ..._django._server import DEFAULT_PORT

DEFAULT_HOST = "127.0.0.1"
PACKAGE = "scitex-audio"


def _embed():
    """``scitex_sdk.app.embed``, or exit with the install hint."""
    try:
        import scitex_sdk.app.embed as embed
    except ImportError:
        click.secho(
            "The Audio App needs the [server] extra. Install it with:\n"
            "  pip install 'scitex-audio[server]'",
            fg="red",
            err=True,
        )
        sys.exit(1)
    return embed


def _state_path():
    return _embed()._gr.state_path(PACKAGE)


def _log_path():
    return _state_path().with_name("gui.log")


def _warn_if_open(host: str) -> None:
    """The standalone app has no login: whoever reaches it reads the recordings."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        click.secho(
            f"WARNING: --host {host} opens the Audio App to other computers, and it has no login. "
            "Everyone who reaches it can read and delete the recordings and transcripts.",
            fg="yellow", err=True)  # fmt: skip


def _run_server(port: int, host: str, hot_reload: bool, desktop: bool, working_dir) -> None:
    from ..._django._server import run

    run(port=port, host=host, open_browser=False, desktop=desktop,
        hot_reload=hot_reload, working_dir=working_dir)  # fmt: skip


def _console_script() -> str:
    import shutil

    return shutil.which("scitex-audio") or os.path.join(
        os.path.dirname(sys.executable), "scitex-audio"
    )


def register(group):
    @group.group("gui")
    def gui() -> None:
        """
        The Audio App: transcribe recordings with speaker labels in a browser.

        Every folder under the working directory is a project. Recordings
        are processed on this machine. Requires: pip install 'scitex-audio[server]'

        \b
        Examples:
          scitex-audio gui open
          scitex-audio gui serve --port 31302 --working-dir ~/meetings
          scitex-audio gui status --json
          scitex-audio gui stop -y
        """

    @gui.command("serve")
    @click.option("--port", default=DEFAULT_PORT, show_default=True, type=int)
    @click.option("--host", default=DEFAULT_HOST, show_default=True)
    @click.option("--working-dir", type=click.Path(file_okay=False, exists=True), default=None,
                  help="Folder whose subfolders are the projects (default: cwd).")
    @click.option("--force", is_flag=True,
                  help="Stop a previous instance of ours, then serve here.")
    @click.option("--hot-reload", is_flag=True)
    @click.option("--desktop", is_flag=True, help="Native desktop window (pywebview).")
    def gui_serve(port, host, working_dir, force, hot_reload, desktop):  # fmt: skip
        """
        Run the Audio App server in the foreground (Ctrl-C to stop).

        \b
        Example:
          scitex-audio gui serve --port 31302
        """
        from functools import partial

        _warn_if_open(host)
        code = _embed().serve_gui(
            package=PACKAGE,
            project_dir=working_dir or os.getcwd(),
            port=port,
            host=host,
            force=force,
            run_server=partial(_run_server, port=port, host=host, hot_reload=hot_reload,
                               desktop=desktop, working_dir=working_dir),  # fmt: skip
            state_path=_state_path(),
        )
        sys.exit(code)

    @gui.command("open")
    @click.option("--port", default=DEFAULT_PORT, show_default=True, type=int)
    @click.option("--host", default=DEFAULT_HOST, show_default=True)
    @click.option("--working-dir", type=click.Path(file_okay=False, exists=True), default=None,
                  help="Folder whose subfolders are the projects (default: cwd).")
    @click.option("--no-browser", is_flag=True, help="Do not open a browser.")
    def gui_open(port, host, working_dir, no_browser):
        """
        Open the Audio App in a browser, starting the server if needed.

        \b
        Example:
          scitex-audio gui open
        """
        import webbrowser

        embed = _embed()
        _warn_if_open(host)
        current = embed.gui_status(PACKAGE, state_path=_state_path())
        if not current.get("running"):
            holder = embed.gui_port_holder(port, PACKAGE)
            if holder.in_use and not holder.ours:
                click.secho(f"Refusing to start: {host}:{port} is held by pid {holder.pid} "
                            f"({holder.name}). Free it, or pass --port.", fg="red", err=True)  # fmt: skip
                sys.exit(1)
            log_path = _log_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [_console_script(), "gui", "serve", "--port", str(port), "--host", host]
            if working_dir:
                cmd += ["--working-dir", working_dir]
            with open(log_path, "ab") as log:
                subprocess.Popen(cmd, stdout=log, stderr=log, start_new_session=True)
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                current = embed.gui_status(PACKAGE, state_path=_state_path())
                if current.get("running"):
                    break
                time.sleep(0.3)
            else:
                click.secho(f"Error: server did not start within 30 s; see {log_path}",
                            fg="red", err=True)  # fmt: skip
                sys.exit(1)
        if not no_browser:
            webbrowser.open(current["url"])
        click.echo(f"Audio App running at {current['url']}")

    @gui.command("status")
    @click.option("--json", "as_json", is_flag=True, help="Machine-readable JSON.")
    def gui_status(as_json):
        """
        Report whether the Audio App server is running.

        \b
        Example:
          scitex-audio gui status --json
        """
        import json as _json

        state = _embed().gui_status(PACKAGE, state_path=_state_path())
        if as_json:
            click.echo(_json.dumps(state, indent=2))
        elif state.get("running"):
            click.echo(f"running at {state['url']} (pid {state.get('pid')})")
        else:
            click.echo(f"not running (default {DEFAULT_HOST}:{DEFAULT_PORT})")

    @gui.command("stop")
    @click.option("--dry-run", is_flag=True, help="Show what would be stopped.")
    @click.option("--yes", "-y", is_flag=True, help="Confirm stopping the server.")
    def gui_stop(dry_run, yes):
        """
        Stop the running Audio App server.

        \b
        Example:
          scitex-audio gui stop -y
        """
        embed = _embed()
        state_path = _state_path()
        current = embed.gui_status(PACKAGE, state_path=state_path)
        if not current.get("running"):
            click.echo("Not running.")
            return
        if dry_run:
            click.echo(f"DRY RUN -- would stop pid {current.get('pid')} ({current.get('url')})")
            return
        if not yes:
            click.secho("Refusing to stop without --yes/-y (or use --dry-run).",
                        fg="yellow", err=True)  # fmt: skip
            sys.exit(1)
        result = embed.gui_stop(PACKAGE, state_path=state_path)
        if result.get("stopped"):
            click.echo(f"Stopped (pid {result.get('pid')}).")
        else:
            click.secho(f"Failed to stop: {result.get('error')}", fg="red", err=True)
            sys.exit(1)

    return gui


# EOF
