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
