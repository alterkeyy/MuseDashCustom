import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

from musedashcustom import __version__
from musedashcustom.__main__ import main
from musedashcustom.demo import synthesize

ROOT = Path(__file__).resolve().parents[1]


def test_version_and_missing_site():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["project"]["version"] == __version__
    out = subprocess.check_output(
        [sys.executable, "-S", ROOT / "launch.py", "--version"]
    )
    assert __version__ in out.decode()


def test_non_utf8_redirected_console(tmp_path):
    source = tmp_path / "中文 空格.wav"
    synthesize(source)
    target = tmp_path / "输出"
    out = subprocess.check_output(
        [
            sys.executable,
            ROOT / "launch.py",
            "generate",
            source,
            "--dry-run",
            "--json",
            "-o",
            target,
        ],
        cwd=tmp_path,
        env=dict(os.environ, PYTHONIOENCODING="ascii"),
        timeout=30,
    )
    report = json.loads(out)
    assert report["ok"] and report["dry_run"] and not target.exists()
    assert report["target"].endswith("中文 空格.mdm")
    assert len(report["report"]) == 3


def test_batch_report_for_mixed_results(tmp_path, capsys):
    synthesize(tmp_path / "ok.wav")
    (tmp_path / "bad.m4a").write_bytes(b"bad")
    assert main(["batch", str(tmp_path), "--json"]) == 1
    results = list(map(json.loads, capsys.readouterr().out.splitlines()))
    assert len(results) == 2
    assert not results[0]["ok"] and "error" in results[0]
    assert results[1]["ok"] and len(results[1]["events"]) == 3
