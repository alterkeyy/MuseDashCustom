import subprocess
import sys

import pytest

from musedashcustom.audio import ffmpeg
from musedashcustom.tasks import Cancelled, checkpoint, controlled, run_tool


def test_task_scope_and_cancel(tmp_path):
    messages = []
    marker = tmp_path / "running"
    with pytest.raises(Cancelled), controlled(marker.exists, messages.append):
        checkpoint("starting")
        run_tool(
            [
                sys.executable,
                "-c",
                "import pathlib,sys,threading; pathlib.Path(sys.argv[1]).touch(); threading.Event().wait(30)",
                str(marker),
            ],
            timeout=5,
        )
    assert messages == ["starting"] and marker.exists()
    checkpoint("outside")
    assert len(messages) == 1


def test_stuck_task_timeout():
    with pytest.raises(subprocess.TimeoutExpired), controlled(lambda: False):
        run_tool(
            [sys.executable, "-c", "import threading; threading.Event().wait(30)"],
            timeout=0.1,
        )


def test_ffmpeg_timeout_message(monkeypatch):
    def fail(*args, **kw):
        raise subprocess.TimeoutExpired("ffmpeg", 1)

    monkeypatch.setattr("musedashcustom.audio.run_tool", fail)
    with pytest.raises(ValueError, match="超过 1 秒"):
        ffmpeg("-version", timeout=1)


@pytest.mark.parametrize("original", [None, "/opt/codec"])
def test_packaged_codec_uses_host_library_path(monkeypatch, original):
    import os

    from musedashcustom.tasks import system_environment

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/bundled-Qt")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    if original:
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", original)
    child = system_environment()
    assert child.get("LD_LIBRARY_PATH") == original
    assert os.environ["LD_LIBRARY_PATH"] == "/tmp/bundled-Qt"
    result = run_tool(
        [sys.executable, "-c", "import os;print(os.getenv('LD_LIBRARY_PATH'))"],
        stdout=subprocess.PIPE,
        timeout=10,
    )
    assert result.stdout.decode().strip() == str(original)
