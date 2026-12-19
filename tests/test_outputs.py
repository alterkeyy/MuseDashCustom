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


def test_external_change_during_export_is_preserved(tmp_path):
    import pytest
    from musedashcustom.outputs import fingerprint, publish

    target = tmp_path / "old.mdm"
    source = tmp_path / "ready.mdm"
    source.write_bytes(b"newly exported")
    for original in (None, b"first version"):
        if original is not None:
            target.write_bytes(original)
        state = fingerprint(target)
        target.write_bytes(b"external update")
        with pytest.raises(FileExistsError):
            publish(source, target, state)
        assert target.read_bytes() == b"external update"
        assert source.exists()


def test_exclusive_creation_fallback_cleans_only_partial_file(tmp_path, monkeypatch):
    import pytest
    from musedashcustom.outputs import publish

    target = tmp_path / "out.mdc"
    stage = tmp_path / "saved.mdc"
    stage.write_bytes(b"new")

    def unsupported(*a):
        raise OSError("unsupported")

    def full(src, dst):
        dst.write(b"partial")
        raise OSError("full")

    monkeypatch.setattr("musedashcustom.outputs.os.link", unsupported)
    monkeypatch.setattr("musedashcustom.outputs.shutil.copyfileobj", full)
    with pytest.raises(OSError, match="full"):
        publish(stage, target, None)
    assert not target.exists()


def test_media_folder_order_and_multi_drop_dedup(tmp_path):
    from musedashcustom.imports import media_files, collect

    for name in ("a.MP3", "B.wav", "c.opus", "d.aif", "song.mdm", "doc.txt"):
        (tmp_path / name).touch()
    sub = tmp_path / "folder.mp3"
    sub.mkdir()
    (sub / "nested.mp3").touch()
    names = [f.name for f in media_files(tmp_path)]
    assert names == ["a.MP3", "B.wav", "c.opus", "d.aif"]
    files = collect(
        [tmp_path / "B.wav", tmp_path, tmp_path / "song.mdm", tmp_path / "B.wav"]
    )
    assert [p.name for p in files] == ["B.wav", "a.MP3", "c.opus", "d.aif", "song.mdm"]


def test_portable_automatic_names_keep_original_title_separate():
    from musedashcustom.outputs import portable_stem

    assert portable_stem("音乐 · 夜✦") == "音乐 · 夜✦"
    assert portable_stem("  test?.*  ") == "test_._"
    assert portable_stem("NUL.live") == "_NUL.live"
    assert portable_stem("com¹") == "_com¹"
    assert portable_stem("LPT10") == "LPT10"
    assert portable_stem("...") == "track"
    assert portable_stem("test\nfile") == "test_file"
    assert portable_stem("a" * 230 + "b") != portable_stem("a" * 230 + "c")
    assert len(portable_stem("歌" * 120).encode()) <= 210
    assert portable_stem("a\\b:c") == "a_b_c"
    paths = plan(["A?.wav", "A*.mp3"], Path("safe"))
    assert [p.name for _, p in paths] == ["A_.mdm", "A_-2.mdm"]


def test_stem_normalization_and_file_names():
    from musedashcustom.outputs import portable_stem

    assert portable_stem("e\u0301") == portable_stem("é")
    first = Path("冬" * 78 + ".mp3")
    files = plan([first, first.with_suffix(".flac")])
    assert files[0][1] != files[1][1]
    assert all(len(out.name.encode()) < 255 for _, out in files)
