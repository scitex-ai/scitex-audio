#!/usr/bin/env python3
"""``transcribe-audio`` command for the scitex-audio CLI."""

import sys

import click


def _note(as_json: bool, message: str, **style) -> None:
    """Human-facing stderr line; silent under --json (stdout stays pure JSON)."""
    if not as_json:
        click.secho(message, err=True, **style)

EXIT_LOOP = 3  # transcript failed the hallucination-loop guard

_BACKENDS = ("whisper.cpp", "faster-whisper")


def _speaker_options(f):
    opts = [
        click.option("--speakers", "-s", "num_speakers", type=click.IntRange(min=1),
                     default=None, help="Known number of speakers; enables speaker labels."),
        click.option("--diarize", is_flag=True,
                     help="Label speakers with an estimated speaker count."),
        click.option("--labels", default="ja", show_default=True,
                     help="Speaker labels: ja (人A), en (Speaker A) or a '{letter}' format."),
        click.option("--top-k", type=click.IntRange(min=1), default=3, show_default=True,
                     help="Speaker posterior entries kept per segment."),
        click.option("--low-confidence", type=float, default=0.6, show_default=True,
                     help="Top-1 posterior below this is flagged with '?'."),
    ]  # fmt: skip
    for opt in reversed(opts):
        f = opt(f)
    return f


def _run_legacy(audio_path, language, model, timeout, as_json, on_loop):
    from scitex_audio import transcribe as stt_transcribe

    result = stt_transcribe(
        audio_path=audio_path, language=language, model=model, timeout=timeout
    )
    if as_json:
        import json as json_mod

        click.echo(json_mod.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("success"):
            sys.exit(1)
    elif result.get("success"):
        click.echo(result["text"])
    else:
        click.secho(f"Error: {result.get('error', 'Unknown error')}", fg="red", err=True)
        sys.exit(1)
    q = result.get("quality") or {}
    if q.get("status") not in (None, "ok") and on_loop != "ignore":
        _note(
            as_json,
            f"quality={q['status']} segments={q['n_segments']} "
            f"unique_ratio={q['unique_ratio']}: {'; '.join(q['issues'])}",
            fg="yellow",
        )
        if q["status"] == "loop" and on_loop == "fail":
            sys.exit(EXIT_LOOP)


def _quality_line(tr) -> str:
    q = tr.quality
    line = (
        f"quality={q['status']} segments={q['n_segments']} "
        f"unique_ratio={q['unique_ratio']} chars/min={q['chars_per_min']} "
        f"audio={tr.duration:.0f}s wall={tr.meta.get('wall_seconds')}s"
    )
    d = tr.meta.get("diarization")
    if d:
        line += (
            f" speakers={d.get('num_speakers_found')} "
            f"low_confidence={d.get('n_low_confidence')}"
        )
    if q.get("issues"):
        line += " issues: " + "; ".join(q["issues"])
    return line


def _run_folder(folder, out_dir, language, backend, model, device, num_speakers, diarize,
                labels, top_k, low_confidence, minute_fmts, on_loop, timeout, as_json):  # fmt: skip
    """Batch mode of transcribe-audio; returns the exit code."""
    import json as json_mod

    from scitex_audio import transcribe_folder

    if not out_dir:
        click.secho("Error: a folder needs --out", fg="red", err=True)
        return 2
    topts = {"backend": backend, "on_loop": {"fail": "raise"}.get(on_loop, on_loop),
             "model": model or ("tiny" if backend == "whisper.cpp" else "large-v3-turbo")}
    if backend == "faster-whisper":
        topts["device"] = device
    else:
        topts["timeout"] = timeout
    lang = None if language in ("auto", "") else language

    def on_file(path, result):
        ok = not isinstance(result, Exception)
        _note(as_json, f"{'done' if ok else 'FAILED'}  {path.name}")

    report = transcribe_folder(
        folder, out_dir, minutes=minute_fmts, on_file=on_file, num_speakers=num_speakers,
        language=lang, speakers=bool(num_speakers or diarize), labels=labels, top_k=top_k,
        low_confidence=low_confidence, transcribe_options=topts,
    )  # fmt: skip
    if as_json:
        click.echo(json_mod.dumps(report, ensure_ascii=False, indent=2))
    else:
        _note(as_json, f"done={len(report['done'])} skipped={len(report['skipped'])} "
                       f"failed={len(report['failed'])}")  # fmt: skip
    return EXIT_LOOP if report["failed"] else 0


def register(group):
    @group.command("transcribe-audio")
    @click.argument("audio_path", type=click.Path(exists=True))
    @click.option("--language", "-l", default="ja", show_default=True,
                  help="Language code; 'auto' to detect.")
    @click.option("--backend", "-b", type=click.Choice(_BACKENDS), default="whisper.cpp",
                  show_default=True, help="whisper.cpp (whisper-cli) or faster-whisper ([stt] extra).")
    @click.option("--model", "-m", default=None,
                  help="Model (default: tiny for whisper.cpp, large-v3-turbo for faster-whisper).")
    @click.option("--device", default="auto", show_default=True,
                  help="faster-whisper device: auto, cuda or cpu.")
    @_speaker_options
    @click.option("--out", "-o", "out_dir", type=click.Path(file_okay=False), default=None,
                  help="Write <stem>.txt/.srt/.json (mode 0600) into this directory.")
    @click.option("--minutes", "minutes", default="",
                  help="Also write minutes with --out: md, docx or md,docx.")
    @click.option("--on-loop", type=click.Choice(["fail", "warn", "ignore"]), default="fail",
                  show_default=True, help="Hallucination-loop guard: exit 3, warn, or ignore.")
    @click.option("--timeout", type=float, default=None,
                  help="whisper.cpp limit in seconds (default $SCITEX_AUDIO_STT_TIMEOUT or 120; 0 = none).")
    @click.option("--json", "as_json", is_flag=True,
                  help="Output as structured JSON (Result envelope).")
    def transcribe(audio_path, language, backend, model, device, num_speakers, diarize,
                   labels, top_k, low_confidence, out_dir, minutes, on_loop, timeout,
                   as_json):  # fmt: skip
        """
        Transcribe a local file; optionally label speakers.

        Everything runs locally; no audio is uploaded.

        \b
        whisper.cpp needs whisper-cli and a GGML model; non-WAV conversion
        needs ffmpeg. SCITEX_AUDIO_WHISPER_CLI and SCITEX_AUDIO_WHISPER_MODEL
        are file paths. faster-whisper needs: pip install 'scitex-audio[stt]'.
        Speaker labels (--speakers/--diarize) need: pip install 'scitex-audio[diarize]'.
        Setup: scitex-audio dev skills get 01_installation

        \b
        Every transcript is scored (segments, unique ratio, chars/min); a
        repetition loop exits with code 3 unless --on-loop warn|ignore.

        \b
        Examples:
          scitex-audio transcribe-audio recording.wav
          scitex-audio transcribe-audio recording.wav -l en -m base --json
          scitex-audio transcribe-audio meeting.mp3 -b faster-whisper --speakers 4 --out out/
          scitex-audio transcribe-audio talk.m4a -b faster-whisper -l auto --diarize --labels en
          scitex-audio transcribe-audio recordings/ -b faster-whisper -s 4 -o out/ --minutes md

        \b
        A folder transcribes every recording in it into --out; files whose
        <stem>.json already exists are skipped, so re-running continues a batch.
        """
        from pathlib import Path as _Path

        minute_fmts = [m for m in minutes.split(",") if m]
        bad = set(minute_fmts) - {"md", "docx"}
        if bad or (minute_fmts and not out_dir):
            click.secho("Error: --minutes takes md and/or docx and needs --out", fg="red", err=True)
            sys.exit(2)
        if _Path(audio_path).is_dir():
            sys.exit(_run_folder(audio_path, out_dir, language, backend, model, device,
                                 num_speakers, diarize, labels, top_k, low_confidence,
                                 minute_fmts, on_loop, timeout, as_json))  # fmt: skip
        lang = None if language in ("auto", "") else language
        speakers = bool(num_speakers or diarize)
        if backend == "whisper.cpp" and not (speakers or out_dir):
            try:
                _run_legacy(audio_path, language, model or "tiny", timeout, as_json, on_loop)
            except SystemExit:
                raise
            except Exception as e:
                _note(as_json, f"Error: {e}", fg="red")
                sys.exit(1)
            return

        from scitex_audio import (
            TranscriptQualityError,
            save_transcript,
            transcribe_and_diarize,
        )

        topts = {
            "backend": backend,
            "on_loop": {"fail": "raise"}.get(on_loop, on_loop),
            "model": model or ("tiny" if backend == "whisper.cpp" else "large-v3-turbo"),
        }
        if backend == "faster-whisper":
            topts["device"] = device
        else:
            topts["timeout"] = timeout
        exit_code = 0
        try:
            tr = transcribe_and_diarize(
                audio_path, num_speakers=num_speakers, language=lang, speakers=speakers,
                labels=labels, top_k=top_k, low_confidence=low_confidence,
                transcribe_options=topts,
            )  # fmt: skip
        except TranscriptQualityError as e:
            tr, exit_code = e.transcript, EXIT_LOOP
            _note(as_json, f"Error: {e}", fg="red")
        except Exception as e:
            if as_json:
                import json as json_mod

                click.echo(json_mod.dumps({"success": False, "error": str(e)}, indent=2))
            _note(as_json, f"Error: {e}", fg="red")
            sys.exit(1)

        if out_dir:
            from pathlib import Path

            from scitex_audio import save_minutes

            written = save_transcript(tr, out_dir, stem=Path(audio_path).stem)
            for fmt in minute_fmts:
                written[fmt] = save_minutes(tr, Path(out_dir) / f"{Path(audio_path).stem}.{fmt}",
                                            title=Path(audio_path).stem)  # fmt: skip
            for p in written.values():
                _note(as_json, f"wrote {p}")
        _note(as_json, _quality_line(tr))
        if as_json:
            import json as json_mod

            click.echo(json_mod.dumps(
                {"success": exit_code == 0, **tr.to_dict()}, ensure_ascii=False, indent=2
            ))  # fmt: skip
        elif not out_dir:
            from scitex_audio import format_transcript

            click.echo(format_transcript(tr, "txt"), nl=False)
        if exit_code:
            sys.exit(exit_code)

    return transcribe


# EOF
