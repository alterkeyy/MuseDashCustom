"""Offline checks for the native media round-trip harness."""

import zipfile

import pytest

from scripts import media_matrix as matrix


def write_album(path, last=b"#00211:0001"):
    with zipfile.ZipFile(path, "x") as z:
        for level in (1, 2, 3):
            lines = [
                b"#TITLE Fixture",
                b"#00115:10",
                b"#00203:80",
                b"#00111:0F000F",
                b"#00112:000E00",
                last,
            ]
            z.writestr(f"map{level}.bms", b"\r\n".join(lines))


def test_count_excludes_tempo_and_music_but_includes_hold_endpoints(tmp_path):
    path = tmp_path / "sample.mdm"
    write_album(path)
    sheets = matrix.rows(path)
    assert matrix.event_counts(sheets) == {1: 4, 2: 4, 3: 4}
    sheets["map2.bms"] = [b"#00112:010"]
    with pytest.raises(ValueError, match="无效"):
        matrix.event_counts(sheets)
    sheets["map2.bms"] = [b"#00112:0000"]
    with pytest.raises(ValueError, match="为空"):
        matrix.event_counts(sheets)
    del sheets["map2.bms"]
    with pytest.raises(ValueError, match="三档"):
        matrix.event_counts(sheets)


def test_legacy_validator_uses_only_the_selected_checkout(tmp_path):
    album = tmp_path / "test.mdm"
    album.write_bytes(b"test")
    with pytest.raises(ValueError, match="旧版源码"):
        matrix.legacy_counts(tmp_path, album)
    package = tmp_path / "musedashcustom"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "album.py").write_text(
        "def validate(path): return {1: len(path.read_bytes())}", encoding="utf-8"
    )
    assert matrix.legacy_counts(tmp_path, album) == {1: 4}
    assert not (package / "__pycache__").exists()


@pytest.mark.parametrize(
    ("last", "events", "error"),
    [(b"#00211:0100", 4, "数据行"), (b"#00211:0001", 3, "事件数")],
)
def test_roundtrip_rejects_moved_notes_or_wrong_deep_counts(
    tmp_path, monkeypatch, last, events, error
):
    write_album(tmp_path / "a.mdm")
    write_album(tmp_path / "b.mdm", last)

    def run(*args):
        count = events if "--deep" in args else 4
        return dict(ok=True, charts={i: {"events": count} for i in "123"})

    monkeypatch.setattr(matrix, "run", run)
    with pytest.raises(ValueError, match=error):
        matrix.native_roundtrip("mdc", tmp_path, "input.wav", [])


def test_example_cannot_replace_existing_song(tmp_path):
    from examples.orbit import synthesize

    source = tmp_path / "Orbit.wav"
    source.write_bytes(b"personal recording")
    with pytest.raises(FileExistsError):
        synthesize(source)
    assert source.read_bytes() == b"personal recording"
