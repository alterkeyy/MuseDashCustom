"""Create a square cover from samples or a user-selected still image."""

import io
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from .audio import ffmpeg, tags
from .tasks import checkpoint


def waveform_cover(samples):
    image = Image.new("RGB", (512, 512), "#10132c")
    draw = ImageDraw.Draw(image)
    for y in range(512):
        draw.line((0, y, 512, y), fill=(30 + y // 6, 25, 80 + y // 7))
    draw.ellipse((90, 90, 422, 422), outline="#ffb69a", width=3)
    values = np.array(
        [np.sqrt(np.mean(chunk**2)) for chunk in np.array_split(samples, 108)]
    )
    high = max(values.max(), 0.00001)
    for i, value in enumerate(values):
        h = int(152 * value / high) + 2
        x = 42 + i * 4
        draw.line((x, 256 - h, x, 256 + h), fill=(255, 210 - i, 150 + i // 2), width=3)
    return encode(image)


def encode(image):
    # Only publish pixels. Do not embed EXIF, location, comments or source paths.
    image.info.clear()
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


def picture(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("请选择不超过 32 MiB 的本地图片")
    try:
        with Image.open(path, formats=["PNG", "JPEG", "WEBP", "BMP"]) as src:
            if src.width * src.height > 25_000_000:
                raise ValueError("图片超过 2500 万像素，请先缩小")
            if getattr(src, "is_animated", False):
                raise ValueError("封面需为静态图片")
            src.draft("RGB", (1024, 1024))
            fitted = ImageOps.fit(
                ImageOps.exif_transpose(src),
                (512, 512),
                method=Image.Resampling.LANCZOS,
            )
            if "A" in fitted.getbands() or "transparency" in fitted.info:
                alpha = fitted.convert("RGBA")
                fitted = Image.new("RGB", (512, 512), "#17152e")
                fitted.paste(alpha, mask=alpha.getchannel("A"))
            return encode(fitted.convert("RGB"))
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("封面无法解码，请使用 PNG、JPEG、WebP 或 BMP") from exc


def attachment(source, index):
    if index is None or tags(source.resolve()).get("cover_stream") != index:
        raise ValueError("未发现可用的内嵌封面，请检查 ffprobe 或手动选择图片")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cover.bin"
        ffmpeg(
            "-i",
            source.resolve(),
            "-map",
            f"0:{index}",
            "-frames:v",
            1,
            "-c:v",
            "copy",
            "-fs",
            32 * 1024**2,
            "-f",
            "image2pipe",
            path,
            timeout=30,
        )
        return picture(path)


def replace_cover(folder, data):
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / "cover.png"
        stage.write_bytes(data)
        checkpoint()
        stage.replace(folder / "cover.png")
