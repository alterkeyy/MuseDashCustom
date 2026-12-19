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
