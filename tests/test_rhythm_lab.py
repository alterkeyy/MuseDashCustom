import pytest

from scripts.measure_onsets import BUILD, EXAMPLE, native_analyzer
from scripts.rhythm_lab import song

pytestmark = pytest.mark.skipif(not EXAMPLE.is_file(), reason=f"请先运行 {BUILD}")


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
    detected, _ = native_analyzer(EXAMPLE)(song(style, bpm, seed))
    assert detected == pytest.approx(bpm, rel=0.02)


@pytest.mark.parametrize("beats", [192, 384, 768])
def test_high_tempo_syncopation_length_does_not_flip_octave(beats):
    detected, _ = native_analyzer(EXAMPLE)(song("syncopated", 184, 67290, beats))
    assert detected == pytest.approx(184, rel=0.01)
