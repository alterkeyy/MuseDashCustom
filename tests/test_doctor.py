import json
import subprocess
import sys
from pathlib import Path

from musedashcustom import doctor
from musedashcustom.__main__ import main


def test_missing_modules_work_without_site_packages():
    result = subprocess.run(
        [sys.executable, "-S", "launch.py", "doctor", "--json"],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )
    doc = json.loads(result.stdout)
    assert result.returncode == 1 and not doc["ok"]
    assert any(row["name"] == "NumPy" and not row["ok"] for row in doc["checks"])


def test_local_doctor_does_not_emit_private_paths(capsys):
    assert main(["doctor", "--json"]) == 0
    text = capsys.readouterr().out
    assert str(Path.home()) not in text
    assert json.loads(text)["ok"]


def test_no_converter_message(monkeypatch):
    monkeypatch.setattr(doctor, "executable", lambda name: None)
    assert not doctor.vorbis_status()[0]


def test_timeout_in_probe(monkeypatch):
    def timeout(*a, **kw):
        raise subprocess.TimeoutExpired("qt", 0.1)

    monkeypatch.setattr(doctor, "run_tool", timeout)
    ok, msg = doctor.audio_status()
    assert not ok and "超时" in msg


def test_old_pillow_detected_without_using_network(monkeypatch):
    import PIL

    monkeypatch.setattr(PIL, "__version__", "12.3.0")
    report = doctor.inspect_environment()
    pillow = next(r for r in report["checks"] if r["name"] == "Pillow")
    assert not report["ok"] and not pillow["ok"] and "13.0.0" in pillow["detail"]
    assert not doctor.version_result("13.0.0rc1", (13, 0, 0))[0]
    assert doctor.version_result("13.0.1+local", (13, 0, 0))[0]


def test_linux_headless_reports_next_step(monkeypatch):
    import pytest

    monkeypatch.setattr(sys, "platform", "linux")
    for key in (
        "QT_QPA_PLATFORM",
        "DISPLAY",
        "XDG_RUNTIME_DIR",
        "WAYLAND_DISPLAY",
        "WAYLAND_SOCKET",
    ):
        monkeypatch.delenv(key, raising=False)
    assert "generate" in doctor.display_issue()
    with pytest.raises(SystemExit) as error:
        main(["gui"])
    assert error.value.code == 2
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    assert doctor.display_issue() is None
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")
    assert doctor.display_issue()
    monkeypatch.setenv("DISPLAY", ":88")
    assert doctor.display_issue() is None


def test_offscreen_never_reported_as_real_desktop(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    assert doctor.display_issue() is None
    assert not doctor.display_status()[0]
    command, env = doctor._probe_command("audio")
    assert command and env["QT_QPA_PLATFORM"] == "offscreen"
