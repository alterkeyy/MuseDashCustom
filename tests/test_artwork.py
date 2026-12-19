import shutil
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from musedashcustom.__main__ import main
from musedashcustom.artwork import picture, replace_cover
from musedashcustom.audio import ffmpeg, tags
from musedashcustom.demo import synthesize


def test_private_metadata_stripped(tmp_path):
    image = Image.new("RGBA", (640, 400), (255, 0, 0, 0))
    path = tmp_path / "test.png"
    extra = PngImagePlugin.PngInfo()
    extra.add_text("Comment", "location here")
    image.save(path, pnginfo=extra)
    clean = picture(path)
    assert b"location here" not in clean
    with Image.open(BytesIO(clean)) as cover:
        assert cover.size == (512, 512) and cover.mode == "RGB"
        assert cover.getpixel((1, 1)) == (23, 21, 46)


def test_corrupt_replacement_keeps_original(tmp_path, monkeypatch):
    old = tmp_path / "cover.png"
    old.write_bytes(b"original")

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError):
        replace_cover(tmp_path, b"changed")
    assert old.read_bytes() == b"original"


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="ffprobe not installed")
def test_actual_mp3_art_and_tag_selection(tmp_path):
    cover = tmp_path / "photo.png"
    Image.new("RGB", (280, 320), "#269345").save(cover)
    source = tmp_path / "song.wav"
    synthesize(source)
    media = tmp_path / "tagged.mp3"
    ffmpeg(
        "-i",
        source,
        "-i",
        cover,
        "-map",
        "0:a",
        "-map",
        "1:v",
        "-t",
        8,
        "-c:a",
        "libmp3lame",
        "-c:v",
        "copy",
        "-disposition:v:0",
        "attached_pic",
        "-metadata:s:v",
        "title=cover title",
        "-metadata",
        "title=song title",
        media,
    )
    data = tags(media)
    assert data["title"] == "song title" and data["cover_stream"] == 1
    assert main(["generate", str(media), "--embedded-cover"]) == 0
    with zipfile.ZipFile(media.with_suffix(".mdm")) as z:
        with Image.open(BytesIO(z.read("cover.png"))) as img:
            assert img.getpixel((256, 256)) == (38, 147, 69)


def test_video_frames_are_not_used(tmp_path):
    if not shutil.which("ffprobe"):
        pytest.skip("ffprobe not installed")
    media = tmp_path / "video.mkv"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=duration=1:size=32x32",
        "-metadata:s:v",
        "title=video title",
        "-c:v",
        "ffv1",
        media,
    )
    assert "cover_stream" not in tags(media)
    assert "title" not in tags(media)
