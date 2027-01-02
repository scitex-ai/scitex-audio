#!/usr/bin/env python3
"""
SciTeX CLI - Audio Commands (Text-to-Speech)

Thin orchestrator: defines the ``audio`` Click group and registers each
subcommand from the focused modules under ``_cli/_commands/``.
"""

import click

from scitex_audio import __version__

from ._commands import (
    register_backends,
    register_cut,
    register_diarize,
    register_env,
    register_gui,
    register_playback,
    register_speak,
    register_stt,
    register_system_deps,
    register_transcription,
)
from ._commands._narration import register as register_narration


@click.group(
    context_settings={"help_option_names": ["-h", "--help"]},
    invoke_without_command=True,
)
@click.version_option(
    __version__, "-V", "--version", message="scitex-audio %(version)s"
)
@click.option("--help-recursive", is_flag=True, help="Show help for all subcommands")
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Output as structured JSON (Result envelope).",
)
@click.pass_context
def audio(ctx, help_recursive, as_json):
    """
    Text-to-speech utilities

    \b
    Config is loaded with the SciTeX precedence chain:
      config.yaml -> $SCITEX_AUDIO_CONFIG -> ~/.scitex/audio/config.yaml -> defaults

    \b
    Backends (fallback order):
      elevenlabs - ElevenLabs (paid, high quality)
      luxtts     - LuxTTS (open-source, offline, voice-cloning)
      kokoro     - Kokoro (Japanese, offline, checks its readings; only by name)
      gtts       - Google TTS (free, needs internet)
      pyttsx3    - System TTS (offline, free)

    \b
    Examples:
      scitex-audio speak-text "Hello world"
      scitex-audio speak-text "Bonjour" --backend gtts --voice fr
      scitex-audio list-backends         # List available backends
      scitex-audio validate-backends     # Validate audio output (WSL)
    """
    if help_recursive:
        from . import print_help_recursive

        print_help_recursive(ctx, audio)
        ctx.exit(0)
    elif ctx.invoked_subcommand is None:
        if as_json:
            from . import group_to_json

            group_to_json(ctx, audio)
        else:
            click.echo(ctx.get_help())


def _deprecated_redirect(old: str, new: str):
    """Build a hidden Click command that exits 2 with a re-run hint."""

    @click.pass_context
    def _impl(ctx, **_):
        click.echo(
            f"error: `scitex-audio {old}` was renamed to `scitex-audio {new}`.\n"
            f"Re-run with: scitex-audio {new} <args>",
            err=True,
        )
        ctx.exit(2)

    return click.command(
        old,
        hidden=True,
        context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
    )(_impl)


audio.add_command(_deprecated_redirect("speak", "speak-text"))
audio.add_command(_deprecated_redirect("backends", "list-backends"))
audio.add_command(_deprecated_redirect("check", "validate-backends"))
audio.add_command(_deprecated_redirect("stop", "stop-playback"))
audio.add_command(_deprecated_redirect("transcribe", "transcribe-audio"))
audio.add_command(_deprecated_redirect("env-template", "show-env-template"))

# Register subcommands from focused modules.
register_speak(audio)
_, _validate_backends = register_backends(audio)
register_playback(audio)
register_stt(audio)
register_diarize(audio)
register_cut(audio)
register_narration(audio)
register_gui(audio)
register_transcription(audio)
register_env(audio)
_dev = register_system_deps(audio)

# Register MCP subgroup from separate module
from ._mcp_cli import mcp

audio.add_command(mcp)

# Shared scitex-dev primitives (scitex-dev is a core dependency).
from scitex_dev.cli import docs_click_group, skills_click_group
from scitex_dev.ecosystem import deprecated_alias

audio.add_command(docs_click_group(package="scitex-audio"))

# §13: self-maintenance `skills` lives under `dev`; the top-level spelling is
# a Phase W alias (warn once per shell, then forward) per 11_deprecation.md.
_dev_skills = skills_click_group(package="scitex-audio")
_dev.add_command(_dev_skills)
deprecated_alias(
    audio, "skills", target=_dev_skills, target_name="dev skills", remove_in="0.5.0"
)

# §1f: one checking verb ecosystem-wide (`validate`).
deprecated_alias(audio, "check-backends", target=_validate_backends, remove_in="0.5.0")

# §1a: install-shell-completion + print-shell-completion (canonical leaves).
# Vendored drop-in module (``._completion``): stdlib + click only, so shell
# completion keeps working whether or not scitex-dev is installed.
from ._completion import attach_shell_completion

attach_shell_completion(audio, prog_name="scitex-audio")


if __name__ == "__main__":
    audio()

# EOF
