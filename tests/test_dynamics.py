import pytest

from musedashcustom.chart import arrange


@pytest.mark.parametrize("level", [1, 2, 3])
def test_crescendo_does_not_replace_entire_phrase(level):
    from musedashcustom.chart import LEVELS

    events = [(i * 0.1, i + 1, 11) for i in range(120)]
    out = arrange(events, 12, level)
    assert len(out) > 6
    assert out[0][0] < 4 and out[-1][0] > 9
    assert all(b[0] - a[0] >= LEVELS[level][2] - 1e-8 for a, b in zip(out, out[1:]))


@pytest.mark.parametrize("style", ["balanced", "bass", "treble"])
def test_soft_bridge_and_dynamics(style):
    events = [(i * 0.25, 0.09 if 40 <= i < 80 else 1.0, 11) for i in range(120)]
    notes = arrange(events, 30, 1, style=style)
    assert sum(12 <= t < 20 for t, _, _ in notes) >= 8
    assert not any(
        12 <= t < 20
        for t, _, _ in arrange(
            [x for x in events if not 12 <= x[0] < 20], 30, 1, style=style
        )
    )


def test_emphasis_retains_off_lane_beats_and_density():
    events = [(i * 0.25, 1.0, 12) for i in range(40)]
    assert len(arrange(events, 10, 1, style="treble", density=50)) >= 8
    assert not arrange([], 10, 1)
