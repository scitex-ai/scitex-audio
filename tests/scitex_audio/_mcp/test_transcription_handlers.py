"""MCP transcription-job tools, registered on a minimal tool registry.

The registry only collects the decorated functions, the way FastMCP does.
The tools then run against a real job manager that uses the whisper.cpp
backend with a stand-in ``whisper-cli`` executable, so no model is needed.
"""

import json
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest
import soundfile as sf

ENV = ("SCITEX_AUDIO_TRANSCRIPTION_DIR", "SCITEX_AUDIO_WHISPER_CLI", "SCITEX_AUDIO_WHISPER_MODEL")


class _Registry:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def deco(fn):
            self.tools[fn.__name__] = fn
            return fn

        return deco


def test_registers_the_job_tools():
    # Arrange
    from scitex_audio._mcp.transcription_handlers import register_transcription_tools

    reg = _Registry()
    # Act
    register_transcription_tools(reg)
    # Assert
    assert set(reg.tools) == {
        "audio_submit_transcription", "audio_get_transcription", "audio_list_transcriptions",
        "audio_rename_speakers", "audio_save_minutes", "audio_export_transcription",
        "audio_resume_transcription", "audio_delete_transcription",
    }  # fmt: skip


_SCRIPT = textwrap.dedent(
    """
    import json, sys
    from scitex_audio._mcp.transcription_handlers import register_transcription_tools

    class R:
        tools = {}
        def tool(self):
            def d(fn):
                R.tools[fn.__name__] = fn
                return fn
            return d

    register_transcription_tools(R())
    t = R.tools
    sub = json.loads(t["audio_submit_transcription"](sys.argv[1], backend="whisper.cpp",
                                                     model="tiny", diarize=False))
    job = sub["jobs"][0]["id"]
    from scitex_audio._transcription._local import local_jobs
    local_jobs().wait(job, timeout=60)
    got = json.loads(t["audio_get_transcription"](job, format="md"))
    exp = json.loads(t["audio_export_transcription"](job, format="txt"))
    lst = json.loads(t["audio_list_transcriptions"]())
    res = json.loads(t["audio_resume_transcription"](job))
    print(json.dumps({"state": got["job"]["state"], "md": got["job"]["result"][:2],
                      "txt": exp["content"], "n": len(lst["jobs"]), "resume": res["success"]}))
    """
)


@pytest.fixture
def env(tmp_path):
    cli = tmp_path / "whisper-cli"
    cli.write_text(f"#!{sys.executable}\nprint('[00:00:00.000 --> 00:00:01.000]  こんにちは')\n")
    cli.chmod(0o700)
    model = tmp_path / "ggml-tiny.bin"
    model.write_bytes(b"")
    wav = tmp_path / "clip.wav"
    sf.write(wav, np.zeros(16000, dtype=np.float32), 16000)
    e = {**os.environ, "SCITEX_AUDIO_TRANSCRIPTION_DIR": str(tmp_path / "jobs"),
         "SCITEX_AUDIO_WHISPER_CLI": str(cli), "SCITEX_AUDIO_WHISPER_MODEL": str(model)}  # fmt: skip
    return e, wav


def test_submit_get_export_list_round_trip(env):
    # Arrange
    e, wav = env
    # Act
    out = subprocess.run([sys.executable, "-c", _SCRIPT, str(wav)], env=e,
                         capture_output=True, text=True, timeout=120)  # fmt: skip
    result = json.loads(out.stdout.strip().splitlines()[-1])
    # Assert
    assert result == {"state": "done", "md": "# ", "txt": "[00:00:00] こんにちは\n", "n": 1,
                      "resume": False}  # fmt: skip
