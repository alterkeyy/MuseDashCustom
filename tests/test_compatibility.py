from pathlib import Path
import pytest
from scripts.check_upstream import stage, compare


def test_unreviewed_source_cannot_be_compiled(tmp_path):
    (tmp_path / "BmsLoader.cs").write_text("unreviewed")
    with pytest.raises(ValueError, match="停止编译"):
        stage(tmp_path, tmp_path)
    assert not (tmp_path / "Probe.csproj").exists()


def test_comparison_detects_lane_and_length_errors(monkeypatch):
    def reference(path, parsed):
        parsed[1] = ([(0.0, 11, "0F"), (0.5, 12, "04"), (1.0, 11, "0F")], [])

    monkeypatch.setattr("musedashcustom.album.validate", reference)
    record = dict(Code="0F", Lane=1, Time=2, Hold=1)
    observed = {
        "1": dict(
            raw=[dict(Tone="15", Value="10", Time=2)] + [dict(Tone="11")] * 3,
            notes=[dict(Code="10"), record, dict(Code="04", Lane=0, Time=2.5, Hold=0)],
        )
    }
    compare(Path("a.mdm"), observed, 3)
    record["Lane"] = 0
    with pytest.raises(ValueError, match="音符映射"):
        compare(Path("a.mdm"), observed, 3)
    record.update(Lane=1, Hold=0.9)
    with pytest.raises(ValueError, match="时间偏差"):
        compare(Path("a.mdm"), observed, 3)


def test_native_reader_filters_supplements_and_preserves_chords(tmp_path, monkeypatch):
    import json
    import zipfile

    def cli(binary, *args):
        assert binary == "local"
        assert "--member=测试.mdm" in args
        body = {
            "settings": {"levels": [3]},
            "charts": {
                "1": [[1.0, 11, "01"]],
                "2": [],
                "3": [[1.0, 11, "0E"], [1.0, 12, "0E"]],
            },
        }
        with zipfile.ZipFile(args[-1], "x") as archive:
            archive.writestr("project.json", json.dumps(body))

    monkeypatch.setattr("scripts.check_upstream.native_call", cli)
    chart = dict(
        raw=[dict(Tone="15", Value="10", Time=2), dict(Tone="11"), dict(Tone="12")],
        notes=[
            dict(Code="10"),
            dict(Code="0E", Lane=0, Time=3, Hold=0),
            dict(Code="0E", Lane=1, Time=3, Hold=0),
        ],
    )

    def check(result):
        compare(tmp_path / "source.mdp", result, 3, native="local", member="测试.mdm")

    check({"3": chart})
    with pytest.raises(ValueError, match="难度数量"):
        check({"3": chart, "1": chart})
    chart["raw"][0]["Time"] = float("nan")
    with pytest.raises(ValueError, match="音乐起点"):
        check({"3": chart})


def test_native_pack_cross_checks_registration_order(monkeypatch):
    from scripts.check_upstream import compare_pack

    info = dict(title="Test", color="#abcdef", members=["A.mdm", "B.mdm"])
    monkeypatch.setattr("scripts.check_upstream.native_call", lambda *_: info)
    observed = dict(
        Title="Test", TitleColorHex="#abcdef", items=[dict(key="album_B_Test")]
    )
    with pytest.raises(ValueError, match="登记名称"):
        compare_pack(Path("tracks.mdp"), observed, 3, native="local")
    observed["items"] = []
    with pytest.raises(ValueError, match="shorter"):
        compare_pack(Path("tracks.mdp"), observed, 3, native="local")
