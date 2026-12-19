"""Bounded readers shared by portable editor projects and exported albums."""

import io
import json
import shutil
import zipfile
from contextlib import contextmanager

from PIL import Image

MiB = 1024**2
LIMITS = {
    "cover.png": 5 * MiB,
    "music.ogg": 192 * MiB,
    "demo.ogg": 16 * MiB,
    "project.json": 20 * MiB,
    "info.json": 64 * 1024,
    **{f"map{i}.bms": 2 * MiB for i in range(1, 4)},
}


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("JSON 含重复字段")
        result[k] = v
    return result


def read_json(z, name):
    try:
        obj = json.loads(z.read(name), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"{name} 格式无效") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"{name} 应为对象")
    return obj


def _media(z):
    try:
        with Image.open(io.BytesIO(z.read("cover.png")), formats=["PNG"]) as image:
            if image.size != (512, 512) or getattr(image, "is_animated", False):
                raise ValueError("封面必须是 512×512 静态 PNG")
            image.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("无法读取工程封面") from exc
    for member in ("music.ogg", "demo.ogg"):
        if member not in z.namelist():
            continue
        with z.open(member) as file:
            header = file.read(27)
            if len(header) != 27 or header[:5] != b"OggS\x00":
                raise ValueError(f"{member} 不是有效的 OGG")
            file.read(header[26])
            if file.read(7) != b"\x01vorbis":
                raise ValueError(f"{member} 缺少 Vorbis 识别头")


@contextmanager
def opened(path, *, session=False):
    required = {"music.ogg", "cover.png"} | (
        {"project.json"} if session else {"info.json", "demo.ogg"}
    )
    try:
        with zipfile.ZipFile(path) as z:
            entries = z.infolist()
            names = set(z.namelist())
            if len(entries) > 32 or len(names) != len(entries):
                raise ValueError("归档条目重复或过多")
            missing = required - names
            if missing:
                raise ValueError("缺少文件 " + ", ".join(sorted(missing)))
            if sum(item.file_size for item in entries) > 256 * MiB:
                raise ValueError("归档解压后超过 256 MiB")
            for item in entries:
                if item.flag_bits & 1:
                    raise ValueError("不支持加密归档")
                if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ValueError("不支持此归档压缩方式")
                if item.file_size > LIMITS.get(item.filename, MiB):
                    raise ValueError(f"{item.filename[:64]} 超出大小限制")
            _media(z)
            yield z
    except (zipfile.BadZipFile, EOFError) as exc:
        raise ValueError("归档损坏，请重新复制或生成文件") from exc


def copy_assets(z, folder):
    for name in ("music.ogg", "cover.png"):
        with z.open(name) as src, (folder / name).open("xb") as dst:
            shutil.copyfileobj(src, dst, 256 * 1024)
