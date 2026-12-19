import wave
from types import SimpleNamespace

import numpy as np
import pytest

from musedashcustom.album import Project
from musedashcustom.audio import ffmpeg, tags
from musedashcustom.guide import RATE, cues, export_guide, write_cues
from musedashcustom.session import Settings


def test_cue_pairs_and_duration():
    marks = sorted(
        cues(
            [
                (0, 11, "0F"),
                (0.5, 12, "04"),
                (1, 11, "0F"),
                (1.2, 11, "0E"),
                (1.2, 12, "0E"),
                (2, 12, "0G"),
                (2.5, 12, "0G"),
            ]
        )
    )
    assert marks[2] == (1.0, 11, "release")
    assert sum(code == "0E" for t, lane, code in marks) == 2
    assert sum(code == "0G" for t, lane, code in marks) == 5


def test_click_carry_crosses_one_second_block(tmp_path):
    path = tmp_path / "mix.wav"
    write_cues(path, [(0.999, 11, "01")], 2)
    with wave.open(str(path)) as src:
        assert src.getnframes() == 2 * RATE
        pcm = np.frombuffer(src.readframes(2 * RATE), dtype="<i2")
        assert np.max(np.abs(pcm[: RATE - 100])) == 0
        assert np.max(np.abs(pcm[RATE : RATE + 500])) > 1000


def test_guide_timing_stereo_and_protection(tmp_path):
    original = tmp_path / "music.ogg"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-t",
        6,
        "-c:a",
        "libvorbis",
        original,
    )
    project = SimpleNamespace(
        folder=tmp_path,
        duration=6,
        source=original,
        title="clip",
        author="Composer",
        grids={},
        events=[],
    )
    project.prepare = Project.prepare.__get__(project)
    project.grid = Project.grid.__get__(project)
    cfg = Settings(start=1, end=5, bpm=120, levels=())
    charts = {3: [(2.0, 11, "01"), (3, 12, "04")]}
    out = tmp_path / "guide.ogg"
    assert export_guide(project, out, cfg, charts, 3) == 2
    meta = tags(out)
    if meta:
        assert meta["tracks"][0]["channels"] == 2
        assert int(meta["tracks"][0]["rate"]) == 44100
    raw = ffmpeg("-i", out, "-ac", 1, "-ar", RATE, "-f", "f32le", "pipe:1")
    pcm = np.frombuffer(raw, dtype="<f4")
    assert len(pcm) / RATE == pytest.approx(4, abs=0.02)
    peaks = np.where(np.abs(pcm) > 0.05)[0]
    assert peaks[0] / RATE == pytest.approx(1, abs=0.006)
    assert peaks[-1] / RATE == pytest.approx(2, abs=0.04)
    with pytest.raises(FileExistsError):
        export_guide(project, out, cfg, charts, 3)
    with pytest.raises(ValueError):
        export_guide(project, original, cfg, charts, 3, overwrite=True)
