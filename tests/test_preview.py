from dataclasses import replace
import numpy as np
import pytest
from musedashcustom.audio import RATE, ffmpeg, render_preview, render_song
from musedashcustom.session import Settings


def decoded(path):
    return np.frombuffer(
        ffmpeg("-i", path, "-ar", RATE, "-ac", 1, "-f", "f32le", "pipe:1"), dtype="<f4"
    )


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    folder = tmp_path_factory.mktemp("preview")
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=15",
        "-ac",
        2,
        "-c:a",
        "libvorbis",
        folder / "music.ogg",
    )
    return folder


@pytest.mark.parametrize(
    ("pos", "seconds", "change"), [(0, 2, "up"), (4, 2, "flat"), (9, 1, "down")]
)
def test_preview_matches_trimmed_time_and_envelope(
    tone, tmp_path, pos, seconds, change
):
    cfg = Settings(start=2, end=12, fade=2, preview=pos, length=2, gain=-1)
    clip = decoded(render_preview(tone, tmp_path, cfg, 15))
    assert not (tmp_path / "music.ogg").exists()
    assert len(clip) / RATE == pytest.approx(seconds, abs=0.02)
    before, after = [np.std(x) for x in (clip[:2000], clip[-2000:])]
    if change == "up":
        assert before < after * 0.2
    elif change == "down":
        assert after < before * 0.2
    else:
        assert before == pytest.approx(after, rel=0.05)


def test_preview_identical_to_export_and_independent_of_difficulties(tone, tmp_path):
    cfg = Settings(start=2, end=12, fade=1.5, preview=1.03, length=6)
    standalone = decoded(render_preview(tone, tmp_path, replace(cfg, levels=()), 15))
    main, clip = render_song(tone, tmp_path, cfg, 15)
    assert len(decoded(main)) / RATE == pytest.approx(10, abs=0.02)
    assert np.array_equal(standalone, decoded(clip))
