"""Tests for the cut-audio command."""

import wave

import click
import pytest
from click.testing import CliRunner

from scitex_audio._cli._commands._cut import register


@pytest.mark.parametrize("option", ["--max-move", "--min-silence", "--silence-db"])
@pytest.mark.parametrize("value", ["nan", "inf"])
def test_nonfinite_cut_option_names_the_invalid_option(tmp_path, option, value):
    # Arrange
    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(2 * 16000 * 4))
    output = tmp_path / "output.wav"
    group = click.Group()
    register(group)

    # Act
    result = CliRunner().invoke(
        group,
        [
            "cut-audio",
            str(source),
            "--keep",
            "0-1",
            "-o",
            str(output),
            f"{option}={value}",
        ],
    )

    # Assert
    assert (result.exit_code, result.output.splitlines()[-1]) == (
        2,
        f"Error: Invalid value for '{option}': must be a finite number.",
    )


@pytest.mark.parametrize(
    ("interval", "message"),
    [
        (
            "4-6",
            "boundary movement would remove the entire recording; reduce --max-move",
        ),
        ("0-10", "nothing would be left of the recording"),
    ],
)
def test_empty_cut_explains_when_boundary_movement_is_the_cause(
    tmp_path, interval, message
):
    # Arrange
    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x10\x00\xf0" * 40000)
    output = tmp_path / "output.wav"
    group = click.Group()
    register(group)

    # Act
    result = CliRunner().invoke(
        group, ["cut-audio", str(source), "--remove", interval, "-o", str(output)]
    )

    # Assert
    assert (result.exit_code, result.output.strip(), list(tmp_path.iterdir())) == (
        1,
        f"Error: {message}",
        [source],
    )
