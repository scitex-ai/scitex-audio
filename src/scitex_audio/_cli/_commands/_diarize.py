#!/usr/bin/env python3
"""``diarize-audio`` command for the scitex-audio CLI."""

import json
import os
import sys
from pathlib import Path

import click


def _note(as_json: bool, message: str, **style) -> None:
    """Human-facing stderr line; silent under --json (stdout stays pure JSON)."""
    if not as_json:
        click.secho(message, err=True, **style)


def register(group):
    @group.command("diarize-audio")
    @click.argument("audio_path", type=click.Path(exists=True, dir_okay=False))
    @click.option("--speakers", "-s", "num_speakers", type=click.IntRange(min=1), default=None,
                  help="Known number of speakers (recommended).")
    @click.option("--transcript", "-t", "transcript_json",
                  type=click.Path(exists=True, dir_okay=False), default=None,
                  help="Transcript JSON from `transcribe-audio --out`; its segments get labelled.")
    @click.option("--labels", default="ja", show_default=True,
                  help="Speaker labels: ja (人A), en (Speaker A) or a '{letter}' format.")
    @click.option("--top-k", type=click.IntRange(min=1), default=3, show_default=True,
                  help="Posterior entries kept per segment.")
    @click.option("--low-confidence", type=float, default=0.6, show_default=True,
                  help="Top-1 posterior below this is flagged.")
    @click.option("--min-speaker-seconds", type=float, default=None,
                  help="Fold speakers with less talk time into the nearest one "
                  "(default min(20 s, 5% of speech) without --speakers; off with it).")
    @click.option("--out", "-o", "out_dir", type=click.Path(file_okay=False), default=None,
                  help="Write <stem>.txt/.srt/.json (with --transcript) or <stem>.diarization.json.")
    @click.option("--json", "as_json", is_flag=True, help="Output as structured JSON.")
    def diarize_audio(audio_path, num_speakers, transcript_json, labels, top_k,
                      low_confidence, min_speaker_seconds, out_dir, as_json):  # fmt: skip
        """
        Identify who speaks when, locally on CPU.

        Uses sherpa-onnx (pyannote segmentation-3.0 + ERes2Net embeddings);
        no Hugging Face token, no audio upload. Models (~45 MB) are fetched
        once into ~/.scitex/audio/runtime/models/diarization/ or
        $SCITEX_AUDIO_DIARIZATION_MODEL_DIR.
        Requires: pip install 'scitex-audio[diarize]'

        \b
        Examples:
          scitex-audio diarize-audio meeting.mp3 --speakers 4
          scitex-audio diarize-audio meeting.mp3 -s 4 -t out/meeting.json -o out/
          scitex-audio diarize-audio talk.wav --labels en --json
        """
        from scitex_audio import (
            Transcript,
            diarize,
            format_transcript,
            merge_diarization,
            save_transcript,
        )

        try:
            tr = None
            if transcript_json:
                tr = Transcript.from_dict(
                    json.loads(Path(transcript_json).read_text(encoding="utf-8"))
                )
            d = diarize(
                audio_path, num_speakers=num_speakers,
                segments=tr.segments if tr else None, top_k=top_k, labels=labels,
                low_confidence=low_confidence, min_speaker_seconds=min_speaker_seconds,
            )  # fmt: skip
        except Exception as e:
            if as_json:
                click.echo(json.dumps({"success": False, "error": str(e)}, indent=2))
            _note(as_json, f"Error: {e}", fg="red")
            sys.exit(1)

        s = d.summary
        _note(
            as_json,
            f"speakers={s.get('num_speakers_found')} turns={s.get('n_turns')} "
            f"low_confidence={s.get('n_low_confidence')}/{s.get('n_units')} "
            f"talk={s.get('speaker_talk_seconds')} wall={s.get('wall_seconds')}s",
        )
        stem = Path(audio_path).stem
        merged = merge_diarization(tr, d) if tr else None
        if out_dir:
            if merged:
                for p in save_transcript(merged, out_dir, stem=stem).values():
                    _note(as_json, f"wrote {p}")
            else:
                out = Path(out_dir)
                out.mkdir(parents=True, exist_ok=True)
                p = out / f"{stem}.diarization.json"
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(d.to_dict(), f, ensure_ascii=False, indent=1)
                _note(as_json, f"wrote {p}")
        if as_json:
            payload = merged.to_dict() if merged else d.to_dict()
            click.echo(json.dumps({"success": True, **payload}, ensure_ascii=False, indent=2))
        elif not out_dir:
            if merged:
                click.echo(format_transcript(merged, "txt"), nl=False)
            else:
                for t in d.labels:
                    top = " ".join(f"{k}={p:.2f}" for k, p in t.posterior)
                    flag = " ?" if t.low_confidence else ""
                    click.echo(f"{t.start:9.2f} {t.end:9.2f} {t.speaker}  [{top}]{flag}")

    return diarize_audio


# EOF
