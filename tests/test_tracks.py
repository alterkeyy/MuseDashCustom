import json
import os
import shutil
import time
import zipfile

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from musedashcustom.__main__ import main
from musedashcustom.audio import ffmpeg, RATE, tags
from musedashcustom.demo import synthesize


@pytest.fixture(scope="module")
def two_tracks(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tracks")
    media = folder / "concert.mkv"
    synthesize(folder / "music.wav")
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=duration=9:size=32x32",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-i",
        folder / "music.wav",
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-map",
        "2:a",
        "-t",
        8,
        "-c:v",
        "ffv1",
        "-c:a",
        "flac",
        "-metadata:s:a:0",
        "title=Silent",
        "-metadata:s:a:1",
        "title=Concert",
        "-metadata:s:a:1",
        "language=jpn",
        media,
    )
    return media


@pytest.mark.skipif(
    not shutil.which("ffprobe"), reason="optional ffprobe not installed"
)
def test_tracks_metadata_and_bounds(two_tracks, capsys, tmp_path):
    assert main(["tracks", str(two_tracks), "--json"]) == 0
    tracks = json.loads(capsys.readouterr().out)["tracks"]
    assert len(tracks) == 2 and tracks[1]["language"] == "jpn"
    assert tags(two_tracks, 2)["title"] == "Concert"
    assert main(["generate", str(two_tracks), "--track", "3", "-o", str(tmp_path)]) == 1
    assert "只有 2 条音轨" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_second_audio_track_export(two_tracks, tmp_path, capsys):
    assert (
        main(
            ["generate", str(two_tracks), "--track", "2", "--json", "-o", str(tmp_path)]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["track"] == 2 and result["ok"]
    with zipfile.ZipFile(tmp_path / "concert.mdm") as z:
        music = tmp_path / "selected.ogg"
        music.write_bytes(z.read("music.ogg"))
        pcm = ffmpeg("-i", music, "-ar", RATE, "-ac", 1, "-f", "f32le", "pipe:1")
        assert np.std(np.frombuffer(pcm, dtype="<f4")) > 0.01
        if shutil.which("ffprobe"):
            assert json.loads(z.read("info.json"))["name"] == "Concert"


@pytest.mark.skipif(
    not shutil.which("ffprobe"), reason="optional ffprobe not installed"
)
def test_bad_stream_switch_keeps_previous_track(two_tracks):
    pytest.importorskip("PySide6")
    from musedashcustom.gui import QApplication, Editor

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()

    def wait():
        deadline = time.monotonic() + 30
        while editor.worker and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not editor.worker

    editor.load(two_tracks, track=2)
    wait()
    assert editor.project and editor.title.text() == "Concert"
    previous = editor.project
    assert editor.input_selector.count() == 2
    editor.switch_input(0)
    wait()
    assert editor.project is previous
    assert editor.input_selector.currentIndex() == 1
    assert editor.body.isEnabled()
    assert editor.close()
