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
            (tmp_path / (name + ".ogg")).write_bytes(z.read(name + ".ogg"))
            raw = ffmpeg(
                "-i",
                tmp_path / (name + ".ogg"),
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

    monkeypatch.setattr("musedashcustom.outputs.os.link", unsupported)
    target = tmp_path / "fat.mdm"
    assert project.export(target) == validate(target)


def test_same_stem_batch(source, tmp_path):
    for ext in ("mp3", "ogg"):
        ffmpeg("-i", source, "-t", 8, tmp_path / ("mix." + ext))
    assert main(["batch", str(tmp_path), "--force"]) == 0
    for ext in ("mp3", "ogg"):
        assert len(validate(tmp_path / f"mix.{ext}.mdm")) == 3


def test_session_and_trim(project, tmp_path):
    from musedashcustom.session import Settings, save_session

    cfg = Settings(
        title="晨光",
        author="音轨",
        designer="Alice",
        romanized="Chenguang",
        keywords="a，b",
        levels=[1, 3],
        stars=[2, 5, 8],
        start=2,
        end=13,
        preview=2,
        length=4,
        gain=-3,
        fade=0.5,
        style="alternate",
    )
    charts = {
        i: arrange(project.events, project.duration, i, style=cfg.style) for i in LEVELS
    }
    charts[1].pop()
    saved = tmp_path / "copy.mdc"
    save_session(saved, project, cfg, charts)
    work = tmp_path / "new"
    work.mkdir()
    p = Project(saved, work)
    assert p.saved == charts and p.settings == cfg
    path = tmp_path / "out.mdm"
    assert list(p.export(path, charts=p.saved, settings=p.settings)) == [1, 3]
    with zipfile.ZipFile(path) as z:
        info = json.loads(z.read("info.json"))
        assert info["searchTags"] == ["a", "b"] and info["difficulty3"] == "8"
        chart = z.read("map3.bms").decode()
        assert "#LEVELDESIGN Alice" in chart
        timings = []
        for line in chart.splitlines():
            if line[1:4].isdigit() and line[4:6] in ("11", "12"):
                timings += [
                    (int(line[1:4]) - 1 + j / 192) * 2
                    for j in range(192)
                    if line[7 + 2 * j : 9 + 2 * j] != "00"
                ]
        assert sorted(timings) == pytest.approx(
            [t - 2 for t, _, _ in charts[3] if 2 <= t < 13], abs=0.006
        )
        for name, seconds in [("music.ogg", 11), ("demo.ogg", 4)]:
            file = tmp_path / name
            file.write_bytes(z.read(name))
            raw = ffmpeg("-i", file, "-ac", 1, "-ar", RATE, "-f", "f32le", "pipe:1")
            assert len(raw) / 4 / RATE == pytest.approx(seconds, abs=0.05)


def test_clip_holds():
    from musedashcustom.chart import clipped

    notes = [(1, 11, "0F"), (2, 11, "0F"), (3, 11, "01"), (4, 12, "0F"), (5, 12, "0F")]
    assert clipped(notes, 1.5, 4.5) == [(1.5, 11, "01")]
    assert clipped(notes, 1, 6) == [(t - 1, lane, c) for t, lane, c in notes]


def test_styles():
    events = [(i * 0.2, i + 1, 12) for i in range(50)]
    dense = arrange(events, 11, 2, density=175, style="alternate")
    assert len(dense) > len(arrange(events, 11, 2, density=50))
    assert all(n[1] == 12 - i % 2 for i, n in enumerate(dense))
    assert all(n[1] == 11 for n in arrange(events, 11, 2, style="mirror"))


def test_invalid_settings():
    from musedashcustom.session import Settings

    for kw in [
        dict(start=21),
        dict(fade=9),
        dict(levels=[]),
        dict(density=20),
        dict(bpm=float("nan")),
        dict(preview=15),
        dict(stars=(1, 2, 50)),
    ]:
        with pytest.raises(ValueError):
            Settings(**kw).check(12)


def test_tempo_segments():
    from musedashcustom.analysis import tempo_map

    events = [(i * 0.5, 1, 11) for i in range(16)] + [
        (8 + i * 0.4, 1, 12) for i in range(40)
    ]
    changes = tempo_map(events, 24, 120)
    assert changes == [(5, 150)]
    info = dict(name="x", author="A", scene="scene_01", bpm="120", difficulty1="4")
    text = bms(info, [(7.5, 11, "01"), (8.4, 12, "04"), (9.6, 11, "01")], 1, changes)
    assert "#00503:96" in text
    assert "#00512:" + "00" * 48 + "04" in text
    assert "#00611:01" in text


def test_stem_adapter(monkeypatch, project):
    from musedashcustom import analysis
    from types import SimpleNamespace
    import shutil

    monkeypatch.setattr(analysis.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="Demucs"):
        analysis.stem_events(project.folder, "drums", "cpu")
    monkeypatch.undo()
    original = shutil.which
    monkeypatch.setattr(
        analysis.shutil,
        "which",
        lambda name: "demucs" if name == "demucs" else original(name),
    )
    run = analysis.subprocess.run

    def fake(cmd, **kwargs):
        if cmd[0] != "demucs":
            return run(cmd, **kwargs)
        assert cmd[-3:-1] == ["--device", "cpu"]
        output = project.folder / cmd[cmd.index("--out") + 1] / "htdemucs" / "music"
        output.mkdir(parents=True)
        ffmpeg("-i", cmd[-1], output / "drums.wav")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(analysis.subprocess, "run", fake)
    bpm, events = analysis.stem_events(project.folder, "drums", "cpu")
    assert abs(bpm - 120) < 1 and len(events) > 50


def test_read_mdm(project, tmp_path):
    from musedashcustom.session import Settings

    path = tmp_path / "portable.mdm"
    cfg = Settings(levels=(2,), title="Night", bpm=100, variable=True)
    counts = project.export(path, settings=cfg)
    folder = tmp_path / "read"
    folder.mkdir()
    imported = Project(path, folder)
    assert imported.title == "Night" and imported.settings.levels == (2,)
    assert len(imported.saved[2]) == counts[2]
    assert [n[0] for n in imported.saved[2]] == pytest.approx(
        [n[0] for n in arrange(project.events, project.duration, 2, bpm=cfg.bpm)],
        abs=0.007,
    )
    assert (
        imported.export(
            tmp_path / "edit.mdm", settings=imported.settings, charts=imported.saved
        )
        == counts
    )


def test_full_playable_roundtrip(project, tmp_path):
    from musedashcustom.session import FEATURES, Settings, save_session
    from musedashcustom.gameplay import groups

    cfg = Settings(features=tuple(FEATURES), style="phrases", bpm=project.bpm)
    path = tmp_path / "mix.mdm"
    project.export(path, settings=cfg)
    parsed = {}
    validate(path, parsed=parsed)
    notes = parsed[3][0]
    assert {"0E", "0F", "0G", "0H"} <= {c for _, _, c in notes}
    assert any(
        any(obj[0][0] < t < obj[-1][0] and lane != obj[0][1] for t, lane, _ in notes)
        for obj in groups(notes)
        if obj[0][2] == "0F"
    )
    save_session(
        tmp_path / "save.mdc", project, cfg, {k: v[0] for k, v in parsed.items()}
    )
    folder = tmp_path / "reopen"
    folder.mkdir()
    p = Project(tmp_path / "save.mdc", folder)
    assert p.saved[3] == notes and p.settings.features == cfg.features


def test_cancel_before_publish_preserves_old_output(project, tmp_path):
    from musedashcustom.tasks import controlled, Cancelled

    output = tmp_path / "existing.mdm"
    output.write_bytes(b"existing")
    progress = []
    with (
        pytest.raises(Cancelled),
        controlled(lambda: "正在校验谱包…" in progress, progress.append),
    ):
        project.export(output, overwrite=True)
    assert output.read_bytes() == b"existing"
    assert list(tmp_path.iterdir()) == [output]


def test_draft_can_be_saved_before_export_ready(project, tmp_path, monkeypatch):
    from musedashcustom.session import Settings, save_session

    draft = Settings(start=23, end=12, levels=(), unapplied=True)
    charts = {1: [], 2: [], 3: []}
    file = tmp_path / "unfinished.mdc"
    save_session(file, project, draft, charts)
    p = Project(file, tmp_path)
    assert p.settings.unapplied and p.settings.start == 23 and not p.settings.levels
    monkeypatch.setattr(
        "musedashcustom.album.render_song",
        lambda *args: pytest.fail("audio ran before chart validation"),
    )
    with pytest.raises(ValueError, match="导出难度"):
        p.export(tmp_path / "bad.mdm", settings=p.settings, charts=p.saved)
    with pytest.raises(ValueError, match="简单"):
        p.export(tmp_path / "empty.mdm", charts=p.saved)
    assert not list(tmp_path.glob("*.mdm"))


def test_preflight_exact_body(project, tmp_path):
    from musedashcustom.session import Settings

    cfg = Settings(start=2.5, end=10, levels=(2,), style="phrases")
    info, texts, rows = project.prepare(cfg)
    path = tmp_path / "preflight.mdm"
    project.export(path, settings=cfg)
    assert "困难" in rows[0] and "范围外" in rows[0]
    with zipfile.ZipFile(path) as z:
        assert z.read("map2.bms").decode() == texts[2]
        assert json.loads(z.read("info.json")) == info


def test_manual_mode_for_steady_tones(tmp_path):
    path = tmp_path / "tone.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:duration=10", path)
    assert (
        main(
            ["generate", str(path), "--pulse", "2", "--bpm", "120", "--first", "0.375"]
        )
        == 0
    )
    parsed = {}
    validate(path.with_suffix(".mdm"), parsed=parsed)
    notes = parsed[3][0]
    assert [n[0] for n in notes[:4]] == pytest.approx(
        [0.375, 0.625, 0.875, 1.125], abs=0.001
    )
    with pytest.raises(SystemExit):
        main(["generate", str(path), "--pulse", "2"])
    with pytest.raises(SystemExit):
        main(["generate", str(path), "--pulse", "2", "--bpm", "130", "--variable"])


@pytest.mark.parametrize(
    "filter_name",
    ["pan=stereo|c0=c0|c1=-1*c0", "pan=stereo|c0=c0|c1=-0.99*c0", "volume=-65dB"],
)
def test_phase_or_quiet_mix_detected_without_rewriting_export(
    filter_name, source, tmp_path
):
    from musedashcustom.audio import _decode_pcm

    media = tmp_path / "quiet.wav"
    ffmpeg("-i", source, "-t", 10, "-af", filter_name, media)
    p = Project(media, tmp_path)
    assert p.bpm == pytest.approx(120, abs=1)
    assert p.wave.max() > 0.15
    assert len(p.events) >= 17
    raw = _decode_pcm(tmp_path / "music.ogg")
    assert np.max(np.abs(raw)) < 0.03
    out = tmp_path / "phase.mdm"
    p.export(out)
    with zipfile.ZipFile(out) as z:
        assert z.read("music.ogg") == (tmp_path / "music.ogg").read_bytes()


def test_true_silent_file_still_rejected(tmp_path):
    silent = tmp_path / "silence.wav"
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", 5, silent)
    with pytest.raises(ValueError, match="静音"):
        Project(silent, tmp_path)
