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
