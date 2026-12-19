import json
import zipfile

import pytest

from musedashcustom.album import Project, validate
from musedashcustom.demo import synthesize
from musedashcustom.session import save_session, read_session


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    folder = tmp_path_factory.mktemp("package")
    source = folder / "song.wav"
    synthesize(source)
    project = Project(source, folder)
    project.export(folder / "source.mdm", levels=(1,))
    save_session(
        folder / "source.mdc", project, project.settings, {1: [], 2: [], 3: []}
    )
    return project


def mutate(path, out, **fields):
    with zipfile.ZipFile(path) as z:
        members = {name: z.read(name) for name in z.namelist()}
    members.update(fields)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in members.items():
            if content is not None:
                z.writestr(name, content)


@pytest.mark.parametrize(
    "member,value",
    [
        ("info.json", b" " * 65537),
        ("info.json", b'{"name":"test","name":"x"}'),
        ("music.ogg", b"OggS"),
        ("cover.png", b"\x89PNG"),
        ("map1.bms", None),
        ("map2.bms", ""),
        ("info.json", b"null"),
        ("info.json", b'{"name":true}'),
    ],
)
def test_reject_bad_album(data, tmp_path, member, value):
    bad = tmp_path / "bad.mdm"
    mutate(data.folder / "source.mdm", bad, **{member: value})
    with pytest.raises(ValueError):
        validate(bad)


@pytest.mark.parametrize(
    "fields",
    [
        {"charts": {}},
        {"events": [[2, 1, 11], [1, 1, 11]]},
        {"version": True},
        {"events": [[True, 1, 11]]},
        {"events": [[0, 2, 11, 4]]},
        {"settings": {"features": "holds"}},
    ],
)
def test_reject_invalid_session_before_copy(data, tmp_path, fields):
    source = data.folder / "source.mdc"
    with zipfile.ZipFile(source) as z:
        doc = json.loads(z.read("project.json"))
    doc.update(fields)
    bad = tmp_path / "bad.mdc"
    mutate(source, bad, **{"project.json": json.dumps(doc)})
    with pytest.raises(ValueError):
        read_session(bad, tmp_path)
    assert not (tmp_path / "music.ogg").exists()


def test_damaged_save_never_replaces_project(data, tmp_path):
    old = tmp_path / "existing.mdc"
    old.write_bytes(b"original")
    with pytest.raises(ValueError, match="三档"):
        save_session(old, data, data.settings, {1: []})
    assert old.read_bytes() == b"original"


def test_refuse_scratch_collision(data, tmp_path):
    existing = tmp_path / "cover.png"
    existing.write_bytes(b"user data")
    with pytest.raises(FileExistsError):
        Project(data.folder / "source.mdc", tmp_path)
    assert existing.read_bytes() == b"user data"


def test_ambiguous_duplicate_file(data, tmp_path):
    bad = tmp_path / "bad.mdc"
    mutate(data.folder / "source.mdc", bad)
    with pytest.warns(UserWarning), zipfile.ZipFile(bad, "a") as z:
        z.writestr("project.json", "{}")
    with pytest.raises(ValueError, match="重复"):
        read_session(bad, tmp_path)


def test_deep_check_audio_and_structured_stats(data, capsys):
    from musedashcustom.__main__ import main

    assert main(["check", str(data.folder / "source.mdm"), "--deep", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["duration_seconds"] == pytest.approx(32, abs=0.03)
    assert result["preview_seconds"] == pytest.approx(20, abs=0.03)
    assert result["charts"]["1"]["events"] > 0
    assert result["charts"]["1"]["objects"] == sum(
        result["charts"]["1"]["types"].values()
    )


def test_truncated_ogg_passes_magic_but_not_deep_check(data, tmp_path, capsys):
    from musedashcustom.__main__ import main

    target = tmp_path / "truncated.mdm"
    with zipfile.ZipFile(data.folder / "source.mdm") as original:
        header = original.read("music.ogg")[:80]
    mutate(data.folder / "source.mdm", target, **{"music.ogg": header})
    assert validate(target)
    assert main(["check", str(target), "--json", "--deep"]) == 2
    error = json.loads(capsys.readouterr().out)
    assert not error["ok"] and "music.ogg" in error["error"]


def test_chart_outside_music_rejected(data, tmp_path):
    from musedashcustom.inspection import inspect_album

    target = tmp_path / "late.mdm"
    with zipfile.ZipFile(data.folder / "source.mdm") as original:
        chart = original.read("map1.bms") + b"#03011:01" + b"00" * 191 + b"\n"
    mutate(data.folder / "source.mdm", target, **{"map1.bms": chart})
    with pytest.raises(ValueError, match="末尾音符"):
        inspect_album(target, True)


@pytest.mark.parametrize(
    "extra", [b"#PLAYER 2", b"#BPM 90", b"#02003:AA", b"#WARP 12", b"#00115:10"]
)
def test_unrepresentable_sheet_does_not_pass(data, tmp_path, extra):
    path = tmp_path / "bad.mdm"
    with zipfile.ZipFile(data.folder / "source.mdm") as original:
        rows = original.read("map1.bms")
    mutate(data.folder / "source.mdm", path, **{"map1.bms": rows + extra + b"\n"})
    with pytest.raises(ValueError, match="map1.bms"):
        validate(path)


def test_extra_difficulty_cannot_be_silently_lost(data, tmp_path):
    path = tmp_path / "extra.mdm"
    mutate(data.folder / "source.mdm", path, **{"map4.bms": b"#BPM 130"})
    with pytest.raises(ValueError, match="额外难度"):
        validate(path)
