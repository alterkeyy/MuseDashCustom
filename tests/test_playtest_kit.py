"""The user's actual game checks must always begin as pending."""

import csv
import sys
from pathlib import Path

import pytest

from scripts.playtest_kit import build_kit, cases, worksheet


def test_kit_reports_every_actual_combination_but_never_claims_playability(tmp_path):
    charts = {str(i): {"objects": i * 10, "types": {"0F": i - 1}} for i in range(1, 4)}
    original = {"title": "Orbit", "scene": "scene_01", "charts": charts}
    single = {**original, "sha256": "a" * 64, "file_bytes": 4096}
    pack = {
        "sha256": "b" * 64,
        "members": ["Orbit.mdm", "Aurora.mdm"],
        "albums": [original, {**original, "title": "Aurora", "scene": "scene_02"}],
    }
    worksheet(tmp_path, single, pack, {"version": "test", "commit": "c" * 40})
    with (tmp_path / "Playtest.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert (
        len(
            {
                tuple(row[k] for k in ["平台", "安装文件", "曲名", "难度"])
                for row in rows
            }
        )
        == 18
    )
    assert len(rows) == 18
    assert all(row["结论"] == "待验收" and row["开头偏差 ms"] == "" for row in rows)
    assert all(
        row["文件 SHA-256"]
        == ("a" * 64 if row["安装文件"] == "Orbit.mdm" else "b" * 64)
        for row in rows
    )
    assert rows[0]["长按释放"] == "不适用" and rows[1]["长按释放"] == "待验收"
    assert sum(r["变速过渡"] == "待验收" for r in rows) == 6
    with pytest.raises(ValueError, match="排序"):
        list(cases(single, {**pack, "members": pack["members"][::-1]}))
    with pytest.raises(ValueError, match="三档"):
        list(
            cases(
                single,
                {
                    **pack,
                    "albums": [original, {**original, "title": "Aurora", "charts": {}}],
                },
            )
        )


def test_playtest_kit_never_overwrites_a_previous_result(tmp_path):
    target = tmp_path / "kit.zip"
    target.write_bytes(b"prior")
    with pytest.raises(FileExistsError):
        build_kit(Path(sys.executable), tmp_path, target)
    assert target.read_bytes() == b"prior"
