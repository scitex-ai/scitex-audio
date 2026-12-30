#!/usr/bin/env python3
"""``cut-audio`` command for the scitex-audio CLI."""

import json
import math
import subprocess
import sys

import click


def _ranges(values):
    pairs = []
    for value in values:
        start, sep, end = value.partition("-")
        if not sep:
            raise click.UsageError(
                f"a passage is START-END, such as 1:30-2:00: {value!r}"
            )
        pairs.append((start, end))
    return pairs


def _require_finite(_context, _parameter, value):
    if not math.isfinite(value):
        raise click.BadParameter("must be a finite number.")
    return value


def register(group):
    @group.command("cut-audio")
    @click.argument("audio_path", type=click.Path(exists=True, dir_okay=False))
    @click.option(
        "--out",
        "-o",
        required=True,
        type=click.Path(dir_okay=False),
        help="The new file (.wav, .flac, ...).",
    )
    @click.option(
        "--remove", multiple=True, help="Passage to remove, START-END; repeat for more."
    )
    @click.option(
        "--keep", multiple=True, help="Passage to keep, START-END; repeat for more."
    )
    @click.option(
        "--transcript",
        "-t",
        "transcripts",
        multiple=True,
        type=click.Path(exists=True, dir_okay=False),
        help="Transcript (.txt, .srt, .json) to shift; repeat for more.",
    )
    @click.option(
        "--transcript-start",
        default=None,
        help="Time of day the recording began, for clock times.",
    )
    @click.option(
        "--silence-db",
        type=float,
        callback=_require_finite,
        default=-38.0,
        show_default=True,
        help="Silence is below this.",
    )
    @click.option(
        "--min-silence",
        type=click.FloatRange(min=0.01),
        callback=_require_finite,
        default=0.15,
        show_default=True,
        help="Seconds.",
    )
    @click.option(
        "--max-move",
        type=click.FloatRange(min=0.1),
        callback=_require_finite,
        default=10.0,
        show_default=True,
        help="How far outward a cut looks for silence, in seconds.",
    )
    @click.option("--dry-run", is_flag=True, help="Show the cuts; write nothing.")
    @click.option("--json", "as_json", is_flag=True, help="Print the report as JSON.")
    def cut_audio(audio_path, out, remove, keep, transcripts, transcript_start, silence_db, min_silence,
                  max_move, dry_run, as_json):  # fmt: skip
        """
        Remove passages from a recording and join the rest into a new file.

        A cut moves outward to nearby silence when available. The report flags
        cuts without silence for listening. The command reads the original and
        refuses to overwrite existing files.

        \b
        Examples:
          scitex-audio cut-audio talk.wav -o short.flac --remove 1:30-4:00 --remove 0:52:10-0:55:00
          scitex-audio cut-audio talk.mp3 -o part.wav --keep 0:00-30:00 -t talk.txt
        """
        from scitex_audio import cut_recording

        try:
            report = cut_recording(
                audio_path, out, remove=_ranges(remove), keep=_ranges(keep), transcripts=transcripts,
                transcript_start=transcript_start, silence_db=silence_db, min_silence=min_silence,
                max_move=max_move, dry_run=dry_run,
            )  # fmt: skip
        except (
            ValueError,
            OSError,
            RuntimeError,
            subprocess.CalledProcessError,
        ) as error:
            click.secho(f"Error: {error}", fg="red", err=True)
            sys.exit(1)
        if as_json:
            click.echo(json.dumps(report, ensure_ascii=False, indent=2))
            return
        click.echo(f"{'would remove' if dry_run else 'removed'} {len(report['removed'])} passages, "
                   f"{report['removed_total_s']} s; length {report['old_length_s']} s -> {report['new_length_s']} s")  # fmt: skip
        if report["cuts_without_silence"]:
            click.echo(
                f"{report['cuts_without_silence']} cuts found no silence: listen to them",
                err=True,
            )
