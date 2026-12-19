import json
import wave
from pathlib import Path
import pytest
import numpy as np
from musedashcustom.__main__ import main
from musedashcustom.demo import synthesize
from musedashcustom.imports import seconds, excerpt
from musedashcustom.inspection import inspect_album


def test_parse_media_time():
    assert seconds("0:08.125") == 8.125
    assert seconds("01:12:03.45") == 4323.45
    assert excerpt("00:07", "20:00") == (7, 1200)
    for invalid in ["-1", "inf", "nan", "1::2", "12:60", "24:00:60", ""]:
        with pytest.raises(ValueError):
            seconds(invalid)
    for length in ("00:02", "20:01"):
        with pytest.raises(ValueError):
            excerpt("1:00", length)


def test_clip_from_long_recording_without_analyzing_silent_intro(tmp_path, capsys):
    source = tmp_path / "long.wav"
    tone = tmp_path / "tone.wav"
    synthesize(tone)
    with wave.open(str(tone), "rb") as src, wave.open(str(source), "wb") as dst:
        # A low-rate fixture keeps the twenty-minute boundary test under 16 MiB.
        dst.setparams((1, 2, 6300, 0, "NONE", ""))
        silent = bytes(6300 * 2)
        for _ in range(1205):
            dst.writeframesraw(silent)
        dst.writeframesraw(
            np.frombuffer(src.readframes(src.getnframes()), dtype="<i2")[::7].tobytes()
        )
    assert (
        main(["generate", str(source), "--extract", "20:05", "0:10.25", "--json"]) == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["source_window"] == [1205.0, 10.25]
    info = inspect_album(Path(report["target"]), True)
    assert info["duration_seconds"] == pytest.approx(10.25, abs=0.02)
    assert info["bpm"] == pytest.approx(120, abs=1)


def test_clip_can_be_trimmed_again_after_import(tmp_path, capsys):
    audio = tmp_path / "song.wav"
    synthesize(audio)
    assert (
        main(
            [
                "generate",
                str(audio),
                "--extract",
                "12",
                "10",
                "--start",
                "1",
                "--end",
                "9",
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["seconds"] == pytest.approx(10, abs=0.02)
    assert inspect_album(Path(report["target"]), True)[
        "duration_seconds"
    ] == pytest.approx(8, abs=0.02)
    with pytest.raises(SystemExit):
        main(["generate", report["target"], "--extract", "1", "2:00"])
