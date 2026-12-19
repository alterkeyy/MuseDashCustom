import pytest

from musedashcustom.audio import analyze
from scripts.rhythm_lab import song


@pytest.mark.parametrize(
    ("style", "bpm", "seed"),
    [
        ("eighth", 73, 42),
        ("eighth", 83.5, 42),
        ("rests", 73, 42),
        ("syncopated", 160, 42),
        ("syncopated", 175, 42),
        ("rock", 160, 42),
        ("backbeat", 83.5, 42),
        ("quarter", 160, 42),
        ("swing", 75, 55),
        ("triple", 139, 614),
        ("rock", 173, 55),
    ],
)
def test_octave_and_syncopation(style, bpm, seed):
    detected, _ = analyze(song(style, bpm, seed))
    assert detected == pytest.approx(bpm, rel=0.02)


@pytest.mark.parametrize("beats", [192, 384, 768])
def test_high_tempo_syncopation_length_does_not_flip_octave(beats):
    detected, _ = analyze(song("syncopated", 184, 67290, beats))
    assert detected == pytest.approx(184, rel=0.01)


def test_alternating_silence_does_not_create_false_octave():
    import numpy as np
    from musedashcustom.audio import _resolve_half_speed

    times = np.arange(0, 280, 60 / 82)
    powers = np.ones_like(times)
    assert _resolve_half_speed(82.03, times, powers) == 82.03
