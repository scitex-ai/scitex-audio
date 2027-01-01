#!/usr/bin/env python3
"""``transcription`` command group: managed jobs (submit, list, show, rename, export, resume).

The jobs are the same ones the local MCP server uses
(``$SCITEX_AUDIO_TRANSCRIPTION_DIR``). ``submit`` runs the job in the
foreground and shows progress. If it is interrupted (Ctrl-C, a lost SSH
session), ``transcription resume ID`` continues after the last decoded
segment.
"""

import json
import sys
import time
from pathlib import Path

import click


def _jobs():
    from scitex_audio._transcription._local import local_jobs

    return local_jobs()


def _fail(message: str, code: int = 1):
    click.secho(f"Error: {message}", fg="red", err=True)
    sys.exit(code)


def _follow(jobs, ids, quiet: bool) -> int:
    """Wait for ``ids``; print progress; return 0 if all done, 3 if any failed."""
    pending, code = list(ids), 0
    while pending:
        for job_id in list(pending):
            st = jobs.status(job_id)
            if st["state"] in ("queued", "running"):
                continue
            pending.remove(job_id)
            ok = st["state"] == "done"
            code = code or (0 if ok else 3)
            if not quiet:
                q = st.get("quality") or {}
                click.echo(f"{job_id}  {st['state']:<11} {st.get('source', '')}  "
                           f"quality={q.get('status', '-')} speakers={st.get('speakers') or '-'}"
                           + (f"  error={st['error']}" if st.get("error") else ""))  # fmt: skip
        if pending and not quiet:
            st = jobs.status(pending[0])
            click.echo(f"  {pending[0][:8]} {st.get('stage')} {st.get('progress', 0):.0%}", err=True)
        if pending:
            time.sleep(2)
    return code


def register(group):
    @group.group("transcription")
    def transcription():
        """
        Managed transcription jobs: submit, list, show, rename-speakers, export, resume, delete.

        \b
        Examples:
          scitex-audio transcription submit meeting.mp3 --speakers 4
          scitex-audio transcription submit recordings/ -l ja        # every file in a folder
          scitex-audio transcription list
          scitex-audio transcription rename-speakers JOB 人A=渡辺 人B=新井
          scitex-audio transcription export JOB --format docx -o minutes.docx
          scitex-audio transcription resume JOB
        """

    @transcription.command("submit")
    @click.argument("path", type=click.Path(exists=True))
    @click.option("--speakers", "-s", "num_speakers", type=click.IntRange(min=1), default=None,
                  help="Known number of speakers.")
    @click.option("--language", "-l", default=None, help="Language code; omit to detect.")
    @click.option("--no-diarize", is_flag=True, help="Transcribe without speaker labels.")
    @click.option("--backend", "-b", type=click.Choice(["faster-whisper", "whisper.cpp"]),
                  default=None)
    @click.option("--model", "-m", default=None)
    @click.option("--labels", default=None, help="ja (人A), en (Speaker A) or a '{letter}' format.")
    @click.option("--title", default=None, help="Title used for the minutes.")
    @click.option("--webhook", default=None, help="URL that receives the final status (POST JSON).")
    @click.option("--recursive", "-r", is_flag=True, help="Include subfolders (folder input).")
    @click.option("--json", "as_json", is_flag=True, help="Print the final statuses as JSON.")
    def submit(path, num_speakers, language, no_diarize, backend, model, labels, title,
               webhook, recursive, as_json):  # fmt: skip
        """
        Transcribe a recording, or every recording in a folder, as managed jobs.

        Waits and shows progress; exit code 3 if any job failed.

        \b
        Examples:
          scitex-audio transcription submit meeting.mp3 --speakers 4 --title "定例会議"
          scitex-audio transcription submit recordings/ -r
        """
        jobs = _jobs()
        opts = {k: v for k, v in dict(num_speakers=num_speakers, language=language,
                                      backend=backend, model=model, labels=labels,
                                      title=title, webhook=webhook).items() if v}  # fmt: skip
        opts["speakers"] = not no_diarize
        p = Path(path)
        try:
            ids = (jobs.submit_folder(p, recursive=recursive, **opts) if p.is_dir()
                   else [jobs.submit(path=p, **opts)])  # fmt: skip
        except (ValueError, OSError) as e:
            _fail(str(e))
        if not as_json:
            click.echo(f"queued {len(ids)} job(s): {' '.join(i[:8] for i in ids)}", err=True)
        code = _follow(jobs, ids, quiet=as_json)
        if as_json:
            click.echo(json.dumps([jobs.status(i) for i in ids], ensure_ascii=False, indent=2))
        sys.exit(code)

    @transcription.command("list")
    @click.option("--json", "as_json", is_flag=True)
    def list_(as_json):
        """
        List transcription jobs, newest first.

        \b
        Example:
          scitex-audio transcription list
        """
        rows = _jobs().list_jobs()
        if as_json:
            click.echo(json.dumps(rows, ensure_ascii=False, indent=2))
            return
        for r in rows:
            click.echo(f"{r['id']}  {r.get('state', ''):<11} {r.get('progress', 0):>4.0%}  "
                       f"{r.get('source', '')}")  # fmt: skip

    @transcription.command("show")
    @click.argument("job_id")
    @click.option("--format", "-f", "fmt", type=click.Choice(["txt", "srt", "json", "md"]),
                  default=None, help="Print the transcript (or md minutes) instead of the status.")
    @click.option("--json", "as_json", is_flag=True, help="Status as JSON (the default output).")
    def show(job_id, fmt, as_json):
        """
        Show a job's status, or its transcript with --format.

        \b
        Example:
          scitex-audio transcription show JOB --format txt
        """
        jobs = _jobs()
        try:
            if fmt == "md":
                click.echo(jobs.minutes(job_id, "md").decode("utf-8"), nl=False)
            elif fmt:
                click.echo(jobs.result(job_id, fmt), nl=False)
            else:
                click.echo(json.dumps(jobs.status(job_id), ensure_ascii=False, indent=2))
        except (KeyError, OSError, ValueError) as e:
            _fail(str(e))

    @transcription.command("rename-speakers")
    @click.argument("job_id")
    @click.argument("mapping", nargs=-1, required=True)
    @click.option("--dry-run", is_flag=True, help="Show the mapping without saving it.")
    @click.option("--yes", "-y", is_flag=True, help="Accepted for scripts; there is no prompt.")
    def rename_speakers(job_id, mapping, dry_run, yes):
        """
        Name speakers after listening: LABEL=NAME pairs (empty NAME removes).

        \b
        Example:
          scitex-audio transcription rename-speakers JOB 人A=渡辺 人B=新井
        """
        names = {}
        for item in mapping:
            if "=" not in item:
                _fail(f"expected LABEL=NAME, got {item!r}", 2)
            k, v = item.split("=", 1)
            names[k] = v
        if dry_run:
            click.echo(f"DRY RUN -- would set {json.dumps(names, ensure_ascii=False)} on {job_id}")
            return
        try:
            merged = _jobs().rename_speakers(job_id, names)
        except (KeyError, OSError, ValueError) as e:
            _fail(str(e))
        click.echo(json.dumps(merged, ensure_ascii=False))

    @transcription.command("export")
    @click.argument("job_id")
    @click.option(
        "--format",
        "-f",
        "fmt",
        type=click.Choice(["md", "docx", "txt", "srt", "json"]),
        default="md",
        show_default=True,
    )
    @click.option(
        "--output",
        "-o",
        type=click.Path(dir_okay=False),
        default=None,
        help="Output file (default: stdout for text formats).",
    )
    @click.option("--title", default=None, help="Minutes title (md/docx).")
    @click.option("--dry-run", is_flag=True, help="Show what would be written.")
    @click.option(
        "--yes", "-y", is_flag=True, help="Overwrite --output without asking."
    )
    def export(job_id, fmt, output, title, dry_run, yes):
        """
        Export a finished job as minutes (md/docx) or a transcript (txt/srt/json).

        \b
        Example:
          scitex-audio transcription export JOB -f docx -o minutes.docx
        """
        import os

        if output and Path(output).exists() and not yes:
            _fail(f"{output} exists; pass --yes to overwrite", 2)
        if dry_run:
            click.echo(
                f"DRY RUN -- would export {job_id} as {fmt} to {output or 'stdout'}"
            )
            return
        jobs = _jobs()
        try:
            data = jobs.export(job_id, fmt, title=title)
        except (KeyError, OSError, ValueError, ImportError) as e:
            _fail(str(e))
        if output is None:
            if fmt == "docx":
                _fail("docx needs --output", 2)
            click.echo(data.decode("utf-8"), nl=False)
            return
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        click.echo(f"wrote {output}", err=True)

    @transcription.command("resume")
    @click.argument("job_id")
    @click.option("--dry-run", is_flag=True, help="Show what would be resumed.")
    @click.option("--yes", "-y", is_flag=True, help="Accepted for scripts; there is no prompt.")
    def resume(job_id, dry_run, yes):
        """
        Resume an interrupted or failed job after its last decoded segment.

        \b
        Example:
          scitex-audio transcription resume JOB
        """
        jobs = _jobs()
        if dry_run:
            st = jobs.status(job_id)
            click.echo(f"DRY RUN -- would resume {job_id} (state={st.get('state')})")
            return
        try:
            jobs.resume(job_id)
        except (KeyError, OSError, RuntimeError) as e:
            _fail(str(e))
        sys.exit(_follow(jobs, [job_id], quiet=False))

    @transcription.command("delete")
    @click.argument("job_id")
    @click.option("--yes", "-y", is_flag=True, help="Confirm deletion.")
    @click.option("--dry-run", is_flag=True, help="Show what would be deleted.")
    def delete(job_id, yes, dry_run):
        """
        Delete a finished job and its files.

        \b
        Example:
          scitex-audio transcription delete JOB -y
        """
        if dry_run:
            click.echo(f"DRY RUN -- would delete job {job_id}")
            return
        if not yes:
            _fail("refusing to delete without --yes", 2)
        try:
            _jobs().delete(job_id)
        except (KeyError, OSError, RuntimeError) as e:
            _fail(str(e))
        click.echo(f"deleted {job_id}")

    return transcription


# EOF
