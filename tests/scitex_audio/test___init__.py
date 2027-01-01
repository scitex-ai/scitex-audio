#!/usr/bin/env python3
"""Tests for scitex_audio package-level public API.

Currently covers ``announce_context`` — the orientation helper that
both backs the ``audio_announce_context`` MCP tool and is a public
Python API. No mocks: ``branch_resolver`` and ``speak_fn`` are
injectable seams; tests pass small hand-rolled fakes.
"""

import scitex_audio


def test_announce_context_includes_branch_when_resolver_returns_one():
    # Arrange
    spoken = []
    # Act
    result = scitex_audio.announce_context(
        branch_resolver=lambda cwd: "develop",
        speak_fn=lambda text: spoken.append(text),
    )
    # Assert
    assert "on branch develop" in result["announced_text"]


def test_announce_context_omits_branch_when_resolver_returns_none():
    # Arrange
    fake_speak = lambda text: None
    # Act
    result = scitex_audio.announce_context(
        branch_resolver=lambda cwd: None, speak_fn=fake_speak
    )
    # Assert
    assert "branch" not in result["announced_text"]


def test_announce_context_speaks_when_speak_aloud_true():
    # Arrange
    spoken = []
    # Act
    scitex_audio.announce_context(
        branch_resolver=lambda cwd: None,
        speak_fn=lambda text: spoken.append(text),
        speak_aloud=True,
    )
    # Assert
    assert len(spoken) == 1


def test_announce_context_skips_speaking_when_speak_aloud_false():
    # Arrange
    spoken = []
    # Act
    result = scitex_audio.announce_context(
        branch_resolver=lambda cwd: None,
        speak_fn=lambda text: spoken.append(text),
        speak_aloud=False,
    )
    # Assert
    assert result["spoke"] is False


def test_announce_context_reports_directory_name_in_result():
    # Arrange
    import os

    expected = os.path.basename(os.getcwd())
    # Act
    result = scitex_audio.announce_context(
        branch_resolver=lambda cwd: None, speak_aloud=False
    )
    # Assert
    assert result["directory_name"] == expected


def _in_a_fresh_interpreter(code: str) -> str:
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    return done.stdout.strip() or done.stderr[-400:]


def test_importing_the_package_does_not_load_numpy():
    # Arrange
    code = "import sys, scitex_audio; print('numpy' in sys.modules)"
    # Act
    shown = _in_a_fresh_interpreter(code)
    # Assert
    assert shown == "False"


def test_every_public_name_is_there_when_asked_for():
    # Arrange
    code = "import scitex_audio as a; print([n for n in a.__all__ if getattr(a, n, None) is None])"
    # Act
    shown = _in_a_fresh_interpreter(code)
    # Assert
    assert shown == "[]"


def test_a_name_that_does_not_exist_is_refused_as_before():
    # Arrange
    code = "import scitex_audio as a; print(hasattr(a, 'no_such_name'))"
    # Act
    shown = _in_a_fresh_interpreter(code)
    # Assert
    assert shown == "False"

