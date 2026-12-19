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


def test_clock_round_trip_for_all_slots():
    import numpy as np
    from musedashcustom.timing import PlaybackClock, SLOTS

    slots = np.arange(999 * SLOTS)
    for grid in (BeatGrid(191.4), BeatGrid(120, [(2, 90), (351, 155), (999, 250)])):
        clock = PlaybackClock(grid)
        times = clock.times(slots)
        assert times[0] == 0 and np.all(np.diff(times) > 0)
        assert np.array_equal(slots, clock.nearest(times))


def test_drift_compensation_beats_ideal_slot_choice():
    import numpy as np
    from musedashcustom.timing import PlaybackClock, SLOTS

    grid = BeatGrid(191.4)
    clock = PlaybackClock(grid)
    targets = np.arange(1080.0, 1184.0, 0.125)
    original = clock.times(np.rint(targets * 191.4 * SLOTS / 240))
    corrected = clock.times(clock.nearest(targets))
    assert np.max(np.abs(original - targets)) > 0.009
    assert np.max(np.abs(corrected - targets)) < 0.0035


def test_tap_tempo_rejects_double_clicks_and_resets_on_pause():
    from musedashcustom.timing import TapTempo

    tap = TapTempo()
    for t in (1.0, 1.02, 1.5, 2.0):
        assert tap.tap(t) is None
    assert tap.tap(2.5) == 120.0
    assert tap.tap(6.0) is None
    assert tap.taps == [6.0]


def test_manual_pulses_do_not_accumulate_error():
    from musedashcustom.timing import pulses

    points = pulses(1198, 137.5, 4, 0.137)
    assert points[0][0] == 0.137
    assert points[-1][0] == pytest.approx(
        0.137 + (len(points) - 1) * 15 / 137.5, abs=1e-9
    )
    assert all(a[2] != b[2] for a, b in zip(points, points[1:]))
    with pytest.raises(ValueError):
        pulses(10, 130, 2, 10)


def test_cross_lane_grid_collision_rejected_during_compile():
    from musedashcustom.chart import bms

    info = dict(
        name="测试", author="Studio", scene="scene_01", bpm="40", difficulty1="3"
    )
    with pytest.raises(ValueError, match="双押"):
        bms(info, [(0.001, 11, "01"), (0.004, 12, "04")], 1)


def test_tempo_origin_and_mdc_round_trip(tmp_path):
    source = tmp_path / "song.wav"
    synthesize(source)
    p = Project(source, tmp_path)
    cfg = Settings(title="校准", start=1.5, end=26, bpm=120, variable=True, levels=(3,))
    p.grids[3] = BeatGrid(120, [(4, 142), (6, 91)], origin=1.5)
    charts = {i: p.compose(cfg, i) for i in (1, 2, 3)}
    file = tmp_path / "changes.mdc"
    save_session(file, p, cfg, charts)
    work = tmp_path / "open"
    work.mkdir()
    loaded = Project(file, work)
    assert loaded.grid(cfg, 3).changes == [(4, 142), (6, 91)]
    assert loaded.grid(replace(cfg, end=9), 3).changes == [(4, 142)]
    assert loaded.grid(replace(cfg, start=0), 3).origin == 0
    assert loaded.grid(cfg, 3).origin == 1.5
    path = tmp_path / "changes.mdm"
    loaded.export(path, settings=cfg, charts=loaded.saved)
    with zipfile.ZipFile(path) as z:
        assert b"#00403:8E" in z.read("map3.bms")
        assert b"#00603:5B" in z.read("map3.bms")
