import numpy as np
import pytest

from musedashcustom.album import waveform
from musedashcustom.timeline import Timeline


@pytest.mark.parametrize("start,end", [(1, 4), (2, 3), (0, 1), (4, 5), (1.01, 4.1)])
def test_hold_visible_through_boundaries(start, end):
    hold = [(1, 11, "0F"), (4, 11, "0F")]
    view = Timeline([hold[0], (2, 12, "01"), hold[1]])
    assert view.visible(11, start, end) == hold
    assert view.visible(11, 4.01, 6) == []
    assert view.visible(11, -1, 0.99) == []
    assert view.visible(12, start, end) == (
        [(2, 12, "01")] if start <= 2 <= end else []
    )


def test_viewport_and_hit_boundaries():
    notes = [(1, 11, "0E"), (1, 12, "0E"), (2, 12, "04"), (3, 12, "0G"), (5, 12, "0G")]
    t = Timeline(notes)
    assert t.visible(12, 1, 2) == notes[1:3]
    assert t.visible(11, 1, 1) == [notes[0]]
    assert t.hit(999, 1000)
    assert not t.hit(1000, 1500)
    assert t.hit(1000, 2000)
    assert not t.hit(5000, 6000)


def test_waveform_retains_tail_and_negative_peaks():
    samples = np.zeros(18001, dtype=np.float32)
    samples[-1] = -0.92
    samples[4] = 0.5
    wave = waveform(samples)
    assert wave[0] == 0.5 and wave[-1] == pytest.approx(0.92)
    assert len(wave) == 1800
    assert waveform(np.array([-0.3, 0.4])).tolist() == [0.3, 0.4]


def test_adjacent_avoids_getting_stuck_on_rounded_double():
    view = Timeline(
        [(0.25, 12, "01"), (0.50041, 11, "0E"), (0.50041, 12, "0E"), (0.9872, 11, "04")]
    )
    assert view.adjacent(0, -1) is None
    assert view.adjacent(250, 1) == (500, 11)
    assert view.adjacent(500, 1) == (987, 11)
    assert view.adjacent(500, -1) == (250, 12)
    assert view.adjacent(987, 1) is None
