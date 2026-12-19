import numpy as np
import pytest
from musedashcustom.audio import RATE
from musedashcustom.chart import arrange
from musedashcustom.gameplay import change, check, crop, groups, sustains, BRUSHES
from musedashcustom.session import FEATURES


def test_cross_and_cut():
    notes = change([], 1, 12, "0F", 10, 3)
    notes = change(notes, 1.5, 11, "01", 10)
    notes = change(notes, 2, 11, "04", 10)
    assert len(list(groups(notes))) == 3
    assert crop(notes, 1.3, 4) == [(1.5 - 1.3, 11, "01"), (2 - 1.3, 11, "04")]
    assert change(notes, 2.4, 12, None, 10) == notes[1:3]
    for lane, kind in [(12, "01"), (11, "0E"), (11, "0H"), (11, "0G")]:
        with pytest.raises(ValueError):
            change(notes, 2.25, lane, kind, 10, 2.75)


def test_double_and_masher():
    pair = change([], 1, 11, "0E", 10)
    assert pair == [(1, 11, "0E"), (1, 12, "0E")]
    assert change(pair, 1, 12, None, 10) == []
    with pytest.raises(ValueError):
        check(pair[:1])
    mash = change(pair, 2, 12, "0G", 10, 3)
    with pytest.raises(ValueError):
        change(mash, 2.5, 11, "04", 10)
    assert crop(mash, 0, 2.8) == pair


def test_tonal_support():
    t = np.arange(3 * RATE) / RATE
    sound = 0.3 * np.sin(2 * np.pi * 440 * t) * (t > 0.5) * (t < 2.4)
    spans = sustains(sound, RATE)
    assert any(abs(a - 0.5) < 0.1 and abs(b - 2.4) < 0.1 for a, b in spans)
    assert not sustains(sound * 0, RATE)
    events = [(i * 0.25, 1, 11) for i in range(12)]
    notes = arrange(events, 3, 3, features=("holds", "cross"), spans=spans)
    assert sum(n[2] == "0F" for n in notes) == 2
    assert any(0.6 < t < 2 and lane == 12 for t, lane, _ in notes)


@pytest.mark.parametrize("seed", range(8))
def test_random_phrases(seed):
    rng = np.random.default_rng(seed)
    events = [
        (float(t), float(rng.uniform(0.1, 2)), int(rng.choice([11, 12])))
        for t in np.cumsum(rng.uniform(0.03, 0.52, 800))
    ]
    spans = [(t, t + 2.1) for t in range(3, 180, 8)]
    for level in (1, 2, 3):
        notes = arrange(
            events,
            180,
            level,
            features=tuple(FEATURES),
            spans=spans,
            style="phrases",
            density=150,
            bpm=70 + seed * 20,
        )
        check(notes, 0.075)
        check(crop(notes, 3.2, 172.1))
        assert all(0 <= n[0] < 180 and n[2] in BRUSHES for n in notes)


@pytest.mark.parametrize("kind", ["0F", "0G"])
@pytest.mark.parametrize(
    "start,end", [(0.1, 1.7), (0.1, 3.1), (1.2, 1.8), (1.6, 3.1), (2, 2.5)]
)
def test_interleaved_endpoints_do_not_change_old_hold(start, end, kind):
    notes = [(1, 11, kind), (2, 11, kind)]
    with pytest.raises(ValueError):
        change(notes, start, 11, kind, 4, end)
    assert notes == [(1, 11, kind), (2, 11, kind)]


def test_density_profile_counts_groups_and_intervals():
    from musedashcustom.gameplay import profile

    notes = [
        (1, 11, "0F"),
        (1.4, 12, "01"),
        (1.6, 12, "04"),
        (4, 11, "0F"),
        (7, 11, "0E"),
        (7, 12, "0E"),
        (9, 12, "0G"),
        (12, 12, "0G"),
    ]
    result = profile(notes)
    assert result["lanes"] == {"air": 1, "ground": 3, "both": 1}
    assert (result["peak_groups"], result["peak_at"]) == (3, 1)
    assert (result["gap_seconds"], result["gap_at"]) == (3, 4)
    assert profile([(0, 11, "04"), (2, 11, "04")])["peak_groups"] == 1
    assert profile([(5, 11, "04")])["gap_seconds"] == 0


@pytest.mark.parametrize(
    "feature,code,minimum", [("doubles", "0E", 0.21), ("gears", "0H", 0.42)]
)
def test_obstacle_and_double_spacing_use_release_not_onset(feature, code, minimum):
    for offset in [0, 25, -32]:
        notes = arrange(
            [(3, 1, 11), (3.5, 1, 12), (4.0, 1, 11), (5.0, 1, 12), (6.0, 1, 11)],
            7,
            3,
            offset=offset,
            features=("holds", "cross", feature),
            spans=[(3, 4)],
        )
        end = max(t for t, _, c in notes if c == "0F")
        assert any(t < end and c == "04" for t, _, c in notes)
        assert not any(0 < t - end < minimum and c == code for t, _, c in notes)
        assert any(t >= end + minimum and c == code for t, _, c in notes)
