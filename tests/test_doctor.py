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
