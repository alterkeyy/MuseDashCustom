import json
import zipfile

import numpy as np
import pytest

from examples.demo import synthesize
from musedashcustom.__main__ import main
from musedashcustom.album import Project, validate
from musedashcustom.audio import RATE, analyze, ffmpeg
from musedashcustom.chart import LEVELS, arrange, bms
from musedashcustom.steam import locations


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "中文 音频.wav"
    synthesize(path)
    return path


@pytest.fixture(scope="module")
def project(source, tmp_path_factory):
    return Project(source, tmp_path_factory.mktemp("chart"))


def test_clock(project):
    assert project.bpm == pytest.approx(120, abs=1)
    assert project.duration == pytest.approx(32, abs=0.05)
    assert (
        sum(
            min(abs(t - i * 0.5) for t, _, _ in project.events) < 0.035
            for i in range(1, 64)
        )
        >= 60
    )


def test_export(project, tmp_path):
    path = tmp_path / "例子.mdm"
    counts = project.export(path, title="测试\n#BPM 5", author="合成", offset=20)
    assert 0 < counts[1] <= counts[2] <= counts[3]
    with zipfile.ZipFile(path) as z:
        assert set(z.namelist()) == {
            "music.ogg",
            "demo.ogg",
            "info.json",
            "cover.png",
            "map1.bms",
            "map2.bms",
            "map3.bms",
        }
        assert json.loads(z.read("info.json"))["author"] == "合成"
        chart = z.read("map3.bms").decode().splitlines()
        assert "#BPM 5" not in chart
        assert "#00115:10" in chart
        for name in ("music", "demo"):
            raw = ffmpeg(
                "-i",
                project.folder / (name + ".ogg"),
                "-ac",
                1,
                "-ar",
                RATE,
                "-f",
                "f32le",
                "pipe:1",
            )
            assert len(raw) / 4 / RATE == pytest.approx(
                32 if name == "music" else 20, abs=0.05
            )
    with pytest.raises(FileExistsError):
        project.export(path)
    with pytest.raises(ValueError):
        project.export(path, overwrite=True, bpm=0)
    assert validate(path) == counts


def test_video_and_batch(source, tmp_path):
    movie = tmp_path / "clip.mkv"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=size=32x32:duration=6",
        "-i",
        source,
        "-t",
        6,
        "-c:v",
        "ffv1",
        "-c:a",
        "flac",
        movie,
    )
    dest = tmp_path / "albums"
    assert main(["batch", str(tmp_path), "-o", str(dest), "--difficulty", "2"]) == 0
    assert list(validate(dest / "clip.mdm")) == [2]
    assert main(["check", str(dest / "clip.mdm")]) == 0
    (tmp_path / "bad.mp3").write_bytes(b"bad")
    assert main(["batch", str(tmp_path), "-o", str(dest), "--force"]) == 1
    assert not (dest / "bad.mdm").exists()
    assert len(validate(dest / "clip.mdm")) == 3


def test_silence():
    with pytest.raises(ValueError):
        analyze(np.zeros(RATE * 5))


def test_timing():
    info = dict(name="x", author="a", scene="scene_01", bpm="120", difficulty1="3")
    chart = bms(info, [(0.5, 11, "01"), (2, 12, "04")], 1)
    assert "#00111:" + "00" * 48 + "01" in chart
    assert "#00212:04" in chart
    for notes in ([], [(0, 11, "01"), (0.001, 11, "01")], [(1998, 12, "01")]):
        with pytest.raises(ValueError):
            bms(info, notes, 1)


def test_special_and_corruption(project, tmp_path):
    notes = arrange([(i, 1, 11) for i in range(20)], 22, 3, special=True)
    assert sum(c == "0F" for _, _, c in notes) == 8
    assert any(c == "0H" for _, _, c in notes)
    path = tmp_path / "special.mdm"
    project.export(path, levels=[3], charts={3: notes})
    with pytest.raises(ValueError):
        project.export(path, levels=[3], charts={3: [(1, 11, "0F")]}, overwrite=True)
    assert validate(path)[3] == len(notes)


@pytest.mark.parametrize("level", LEVELS)
def test_spacing(project, level):
    notes = arrange(project.events, project.duration, level, 10)
    assert all(
        b[0] - a[0] >= LEVELS[level][2] - 0.00001 for a, b in zip(notes, notes[1:])
    )


def test_steam(tmp_path):
    lib = tmp_path / "Other Library"
    apps = lib / "steamapps"
    folder = apps / "common/Custom Name/Custom_Albums"
    folder.mkdir(parents=True)
    (apps / "appmanifest_774171.acf").write_text('"installdir" "Custom Name"')
    (tmp_path / "steamapps").mkdir()
    (tmp_path / "steamapps/libraryfolders.vdf").write_text(f'"path" "{lib.as_posix()}"')
    assert list(locations([tmp_path])) == [folder]


def test_tags_and_fat_fallback(source, tmp_path, monkeypatch):
    import shutil

    if not shutil.which("ffprobe"):
        pytest.skip("optional ffprobe missing")
    tagged = tmp_path / "sample.flac"
    ffmpeg(
        "-i", source, "-metadata", "title=夜行", "-metadata", "artist=Example", tagged
    )
    project = Project(tagged, tmp_path)
    assert (project.title, project.author) == ("夜行", "Example")

    def unsupported(*args):
        raise OSError("no hardlinks")

    monkeypatch.setattr("musedashcustom.album.os.link", unsupported)
    target = tmp_path / "fat.mdm"
    assert project.export(target) == validate(target)


def test_same_stem_batch(source, tmp_path):
    for ext in ("mp3", "ogg"):
        ffmpeg("-i", source, "-t", 8, tmp_path / ("mix." + ext))
    assert main(["batch", str(tmp_path), "--force"]) == 0
    for ext in ("mp3", "ogg"):
        assert len(validate(tmp_path / f"mix.{ext}.mdm")) == 3
