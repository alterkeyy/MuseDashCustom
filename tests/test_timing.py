import zipfile
from dataclasses import replace
import pytest
from musedashcustom.album import Project
from musedashcustom.demo import synthesize
from musedashcustom.session import Settings, save_session
from musedashcustom.timing import BeatGrid, read_grids


def test_boundary_roundtrip_and_snap():
    grid = BeatGrid(120, [(5, 150), (10, 90)])
    for slot in (-192, 0, 1, 767, 768, 769, 1728, 19000):
        assert grid.position(grid.at(slot)) == pytest.approx(slot)
    assert grid.at(768) == 8
    assert grid.snap(8.25, 48) == pytest.approx(8.4)
    assert list(grid.ticks(7.5, 8.8, 48)) == pytest.approx([7.5, 8, 8.4, 8.8])
    assert grid.snap(-0.15, 12) == pytest.approx(-0.125)


@pytest.mark.parametrize(
    "changes",
    [
        [[1, 120]],
        [[2, 130], [2, 90]],
        [[4, 130], [3, 140]],
        [[4, 256]],
        [[1000, 120]],
        [[2, True]],
        [[5, "150"]],
    ],
)
def test_grid_input_checks(changes):
    with pytest.raises(ValueError):
        read_grids({"1": {"bpm": 130, "changes": changes}})


def test_different_imported_maps_remain_stable(tmp_path):
    source = tmp_path / "Orbit.wav"
    synthesize(source)
    p = Project(source, tmp_path)
    cfg = Settings(bpm=120, variable=True)
    p.grids = {
        1: BeatGrid(120),
        2: BeatGrid(120, [(3, 152)]),
        3: BeatGrid(120, [(4, 92), (7, 150)]),
    }
    charts = {
        i: [(0.6, 11, "0F"), (0.95, 12, "01"), (1.6, 11, "0F"), (13.318, 12, "04")]
        for i in (1, 2, 3)
    }
    a = tmp_path / "a.mdm"
    p.export(a, settings=cfg, charts=charts)
    for folder in ("open", "load"):
        (tmp_path / folder).mkdir()
    imported = Project(a, tmp_path / "open")
    saved = tmp_path / "preserved.mdc"
    save_session(
        saved, imported, replace(imported.settings, title="New title"), imported.saved
    )
    loaded = Project(saved, tmp_path / "load")
    assert loaded.grid(loaded.settings, 3).changes == [(4, 92), (7, 150)]
    assert loaded.grid(replace(loaded.settings, end=8), 3).changes == [(4, 92)]
    assert loaded.grid(replace(loaded.settings, variable=False), 3).changes == []
    b = tmp_path / "b.mdm"
    loaded.export(b, settings=loaded.settings, charts=loaded.saved)

    def events(path, i):
        with zipfile.ZipFile(path) as z:
            return [
                ln
                for ln in z.read(f"map{i}.bms").decode().splitlines()
                if ln[1].isdigit()
            ]

    for i in (1, 2, 3):
        assert events(a, i) == events(b, i)
