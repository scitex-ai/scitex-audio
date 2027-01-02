"""Compare a finished recording to the intended narration."""

import json
from pathlib import Path
from subprocess import SubprocessError

import click


def register(group):
    @group.command("check-narration")
    @click.argument(
        "manifest", type=click.Path(exists=True, dir_okay=False, path_type=Path)
    )
    @click.option(
        "--model",
        required=True,
        type=click.Path(exists=True, file_okay=False, path_type=Path),
    )
    @click.option("--language", type=click.Choice(("ja", "en")))
    @click.option(
        "--min-similarity",
        type=click.FloatRange(0, 1),
        default=1.0,
        show_default=True,
        help="Lowest passing score per sentence.",
    )
    @click.option(
        "--strict",
        is_flag=True,
        help="Require an exact reading match, regardless of the score threshold.",
    )
    @click.pass_context
    def check(ctx, manifest, model, language, min_similarity, strict):
        """Print one JSON result per sentence using a local Whisper model.

        MANIFEST is a JSON object with language ("ja" or "en") and a sentences
        list. Each sentence has text, an optional reading, and an audio path.
        For a shared recording, set top-level audio and give each sentence
        start and end in seconds for each spoken sentence. Blank text with no
        intended reading marks a pause. Paths are relative to MANIFEST.

        Give Japanese readings in kana and English readings in phonetic
        spellings such as "red" for the past tense of "read". Japanese needs
        a local Open JTalk dictionary. The model is loaded from disk.
        Exit 1 means a sentence failed the comparison. Exit 2 means the check
        could not run. The report includes differences above the threshold.

        \b
        Example:
          $ scitex-audio check-narration narration.json --model ./whisper-tiny --strict
        """
        from scitex_audio import check_narration

        try:
            document = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(document, dict) or not isinstance(
                document.get("sentences"), list
            ):
                raise ValueError("Supply an object with a sentences list")
            audio = document.get("audio")
            if audio is not None:
                audio = manifest.parent / audio
            sentences = document["sentences"]
            for sentence in sentences:
                if not isinstance(sentence, dict):
                    raise ValueError("Each sentence must be an object")
                if sentence.get("audio") is not None:
                    sentence["audio"] = manifest.parent / sentence["audio"]
            failed = False
            for result in check_narration(
                sentences,
                model=model,
                audio=audio,
                language=language or document.get("language", "ja"),
                readings=document.get("readings"),
            ):
                matches = (
                    result["ok"] if strict else result["similarity"] >= min_similarity
                )
                passed = bool(result["heard_reading"]) and matches
                click.echo(json.dumps({**result, "passed": passed}, ensure_ascii=False))
                failed |= not passed
        except (
            ImportError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
            SubprocessError,
        ) as exc:
            click.echo(f"Narration check failed: {exc}", err=True)
            ctx.exit(2)
        ctx.exit(int(failed))
