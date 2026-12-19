"""Decode once to a common clock, then derive previews and onset features."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from .tasks import checkpoint, run_tool

RATE = 11025
HOP = 110
MAX_SECONDS = 1200


def executable(name):
    binary = Path(sys.executable).with_name(
        name + ".exe" if sys.platform == "win32" else name
    )
    return str(binary) if binary.is_file() else shutil.which(name)


def tags(source):
    """Metadata is optional. Never let a missing ffprobe block conversion."""
    probe = executable("ffprobe")
    if not probe:
        return {}
    try:
        result = run_tool(
            [
                probe,
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                "format_tags=title,artist:stream_tags=title,artist",
                "-of",
                "json",
                str(source),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            return {}
        data = json.loads(result.stdout)
        values = {}
        for group in [*data.get("streams", []), data.get("format", {})]:
            values.update(
                {k.lower(): v for k, v in group.get("tags", {}).items() if v.strip()}
            )
        return values
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def ffmpeg(*args, timeout=600):
    exe = executable("ffmpeg")
    if not exe:
        raise ValueError("未找到 FFmpeg，请安装并加入 PATH")
    try:
        result = run_tool(
            [
                exe,
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                *map(str, args),
            ],
            timeout=timeout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"FFmpeg 超过 {timeout} 秒未完成，请检查媒体文件或缩短歌曲"
        ) from exc
    if result.returncode:
        raise ValueError(
            result.stderr.decode(errors="replace")[-600:] or "FFmpeg 转换失败"
        )
    return result.stdout


def decode(source, folder):
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("请选择本地媒体文件")
    checkpoint("正在转换第一条音轨…")
    music = folder / "music.ogg"
    ffmpeg(
        "-i",
        source,
        "-map",
        "0:a:0",
        "-map_metadata",
        "-1",
        "-t",
        MAX_SECONDS + 1,
        "-ac",
        2,
        "-ar",
        44100,
        "-c:a",
        "libvorbis",
        "-q:a",
        5,
        music,
    )
    return samples_for(music)


def samples_for(music):
    checkpoint("正在读取音频样本…")
    raw = ffmpeg(
        "-t",
        MAX_SECONDS + 1,
        "-i",
        music,
        "-ac",
        1,
        "-ar",
        RATE,
        "-f",
        "f32le",
        "pipe:1",
    )
    samples = np.frombuffer(raw, dtype="<f4")
    duration = len(samples) / RATE
    if not 3 <= duration <= MAX_SECONDS:
        raise ValueError("支持 3 秒至 20 分钟的歌曲")
    return samples


def analyze(samples):
    # Positive spectral flux in overlapping windows. Keep FFT memory bounded.
    checkpoint("正在分析节拍和音符强度…")
    windows = np.lib.stride_tricks.sliding_window_view(samples, 512)[::HOP]
    bands = []
    previous = np.zeros(257)
    for start in range(0, len(windows), 512):
        checkpoint()
        spec = np.log1p(
            abs(np.fft.rfft(windows[start : start + 512] * np.hanning(512)))
        )
        delta = np.maximum(0, np.diff(spec, axis=0, prepend=previous[None, :]))
        previous = spec[-1]
        bands.append(np.stack([delta[:, :12].mean(1), delta[:, 12:].mean(1)], axis=1))
    low, high = np.concatenate(bands).T
    flux = low + high
    if flux.max() < 1e-5:
        raise ValueError("音频静音或未检测到节奏")
    floor = np.convolve(flux, np.ones(51) / 51, "same")
    strength = np.maximum(0, flux - floor * 1.25)
    peaks = np.where(
        (strength > np.percentile(strength, 98) * 0.16)
        & (strength > np.roll(strength, 1))
        & (strength >= np.roll(strength, -1))
    )[0]
    if len(peaks) < 3:
        raise ValueError("瞬态太少，无法可靠生成谱面")
    # Autocorrelation tempo estimate; actual placements follow measured timestamps.
    corr = np.fft.irfft(abs(np.fft.rfft(strength, n=2 * len(strength))) ** 2)
    lag = max(range(32, 86), key=lambda k: corr[k] + 0.35 * corr[k * 2])
    # Fit a sub-frame period to several autocorrelation peaks.
    periods = []
    for n in range(1, min(10, len(strength) // (lag * 2) + 1)):
        center = lag * n
        radius = max(2, n)
        best = (
            center
            - radius
            + int(np.argmax(corr[center - radius : center + radius + 1]))
        )
        if corr[best] > 0.2 * corr[lag]:
            periods.append(best / n)
    period = np.median(periods) if periods else lag
    estimate = 60 * RATE / HOP / period
    bpm = (
        round(estimate) if abs(estimate - round(estimate)) < 0.2 else round(estimate, 1)
    )
    balance = high[peaks] / (low[peaks] + 1e-8)
    split = np.median(balance)
    events = [
        (float((i * HOP + 170) / RATE), float(strength[i]), 11 if ratio > split else 12)
        for i, ratio in zip(peaks, balance)
    ]
    return float(bpm), events


def render_song(folder, output, settings, duration):
    checkpoint("正在处理裁剪与音量…")
    length = settings.check(duration)
    original = folder / "music.ogg"
    music = original
    if settings.start or settings.end or settings.gain or settings.fade:
        music = output / "music.ogg"
        filters = [f"volume={settings.gain}dB"]
        if settings.fade:
            filters.extend(
                [
                    f"afade=t=in:d={settings.fade}",
                    f"afade=t=out:st={length - settings.fade}:d={settings.fade}",
                ]
            )
        ffmpeg(
            "-ss",
            settings.start,
            "-i",
            original,
            "-t",
            length,
            "-af",
            ",".join(filters),
            "-c:a",
            "libvorbis",
            "-q:a",
            5,
            music,
        )
    preview = (
        settings.preview
        if settings.preview >= 0
        else max(0, min(length * 0.33, length - settings.length))
    )
    checkpoint("正在生成选曲试听片段…")
    demo = output / "demo.ogg"
    ffmpeg(
        "-i",
        music,
        "-ss",
        preview,
        "-t",
        settings.length,
        "-c:a",
        "libvorbis",
        "-q:a",
        4,
        demo,
    )
    return music, demo
