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
