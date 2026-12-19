"""Read-only post-export verification. Optional decoding never starts playback."""

import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .album import validate
from .archive import opened, read_json
from .audio import MAX_SECONDS, ffmpeg
from .gameplay import groups, profile


def decoded_duration(z, name, folder):
    path = folder / name
    with z.open(name) as src, path.open("xb") as dst:
        shutil.copyfileobj(src, dst, 256 * 1024)
    maximum = MAX_SECONDS if name == "music.ogg" else 60
    try:
        output = ffmpeg(
            "-xerror",
            "-f",
            "ogg",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-t",
            maximum + 1,
            "-progress",
            "pipe:1",
            "-nostats",
            "-f",
            "null",
            "-",
        )
        fields = dict(
            line.split("=", 1)
            for line in output.decode("utf-8", errors="replace").splitlines()
            if "=" in line
        )
        seconds = int(fields["out_time_us"]) / 1e6
    except (ValueError, KeyError) as exc:
        raise ValueError(f"{name} 解码失败，请检查 FFmpeg 和音频完整性") from exc
    minimum = 2.95 if name == "music.ogg" else 0.05
    if not minimum <= seconds <= maximum + 0.05:
        raise ValueError(f"{name} 时长异常 · {seconds:.3f} 秒")
    return seconds


def inspect_album(path, deep=False):
    parsed = {}
    counts = validate(path, parsed=parsed)
    with opened(path) as z:
        meta = read_json(z, "info.json")
        result = dict(
            ok=True,
            mode="deep" if deep else "structure",
            bpm=float(meta["bpm"]),
            scene=meta["scene"],
            charts={},
        )
        if deep:
            with tempfile.TemporaryDirectory() as tmp:
                duration = decoded_duration(z, "music.ogg", Path(tmp))
                demo = decoded_duration(z, "demo.ogg", Path(tmp))
                if demo > duration + 0.05:
                    raise ValueError("试听比主音轨长")
                result.update(duration_seconds=duration, preview_seconds=demo)
    for level, (notes, changes) in parsed.items():
        if deep and notes[-1][0] > duration + 0.02:
            raise ValueError(f"难度 {level} 的末尾音符超出音乐时长")
        histogram = Counter(obj[0][2] for obj in groups(notes))
        result["charts"][level] = dict(
            stars=int(meta[f"difficulty{level}"]),
            events=counts[level],
            objects=sum(histogram.values()),
            types=dict(sorted(histogram.items())),
            **profile(notes),
            tempo_changes=len(changes),
            first_seconds=round(notes[0][0], 5),
            last_seconds=round(notes[-1][0], 5),
        )
    return result
