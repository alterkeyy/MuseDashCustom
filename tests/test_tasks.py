import subprocess
import sys
import pytest
from musedashcustom.tasks import controlled, run_tool, Cancelled, checkpoint
from musedashcustom.audio import ffmpeg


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
