import numpy as np
import pytest

from musedashcustom.audio import RATE, analyze
from scripts.measure_onsets import sample


@pytest.mark.parametrize(
    "mode", ["click", "bass", "note", "soft", "noise", "chord", "mixed"]
)
@pytest.mark.parametrize("bpm", [77, 137.5, 160])
def test_onset_alignment_and_beat_octave(mode, bpm):
    pcm, targets = sample(bpm, mode)
    estimate, events = analyze(pcm)
    times = np.array([t for t, _, _ in events])
    error = np.abs(times[:, None] - targets).min(axis=0)
    assert estimate == pytest.approx(bpm, abs=0.3)
    assert np.percentile(error, 95) < 0.003
    assert len(targets) <= len(times) <= len(targets) + (6 if mode == "mixed" else 0)
    assert (np.diff(times) >= 0.065).all()


@pytest.mark.parametrize("frequency", [50, 110, 220, 440, 1000, 2000])
def test_sustained_unmodulated_sine_is_not_a_song(frequency):
    pcm = np.sin(2 * np.pi * frequency * np.arange(8 * RATE) / RATE).astype(np.float32)
    with pytest.raises(ValueError, match="单音"):
        analyze(pcm)
