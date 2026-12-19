"""Consistent one-level folder discovery for the desktop and CLI."""

import re
from pathlib import Path

MEDIA = set(
    "wav wave mp3 aac m4a m4b flac ogg oga opus wma mp4 webm mkv mov avi aif aiff ape alac mka ac3 dts caf wv m4v".split()
)


def media_files(folder):
    # Do not follow directory links or process past chart exports when scanning.
    return sorted(
        (
            entry
            for entry in folder.iterdir()
            if entry.suffix.lower()[1:] in MEDIA and entry.is_file()
        ),
        key=lambda f: (f.name.casefold(), f.name),
    )


def collect(paths):
    """Explicit files can have any extension supported by the decoder."""
    files = []
    known = set()
    for path in map(Path, paths):
        for candidate in media_files(path) if path.is_dir() else (path,):
            key = candidate.resolve()
            if key not in known:
                files.append(candidate)
                known.add(key)
    return files


def seconds(value):
    """Accept seconds, M:SS or H:MM:SS; colon notation must not roll over."""
    text = str(value).strip()
    if len(text) > 32 or not re.fullmatch(
        r"[0-9]+(?::[0-9]{1,2}){0,2}(?:\.[0-9]{1,6})?", text
    ):
        raise ValueError("请输入秒数或 时:分:秒，例如 01:23:45.5")
    parts = list(map(float, text.split(":")))
    if any(part >= 60 for part in parts[1:]):
        raise ValueError("冒号后的分或秒应小于 60")
    return sum(part * 60**i for i, part in enumerate(reversed(parts)))


def excerpt(start, length):
    start = seconds(start)
    length = seconds(length)
    if not 3 <= length <= 1200:
        raise ValueError("导入片段时长须在 3 秒至 20 分钟之间")
    return start, length
