from pathlib import Path
from musedashcustom.outputs import plan


def test_nested_stem_collision_and_cross_platform_names():
    sources = [
        "mix.mp3",
        "mix.ogg",
        "mix.mp3.wav",
        "a/song.mp3",
        "b/SONG.mp3",
        "歌.mdm",
        "歌-edit.flac",
    ]
    jobs = plan(sources, "out")
    assert [dst.name for _, dst in jobs] == [
        "mix.mp3.mdm",
        "mix.ogg.mdm",
        "mix.mp3-2.mdm",
        "song.mp3.mdm",
        "SONG.mp3-2.mdm",
        "歌-edit.mdm",
        "歌-edit-2.mdm",
    ]
    assert all(dst.parent == Path("out") for _, dst in jobs)


def test_input_cannot_be_another_jobs_target():
    paths = ["track.mdm", "track-edit.mdm", "track-edit-2.mdm"]
    assert set(map(Path, paths)).isdisjoint({dst for _, dst in plan(paths)})
