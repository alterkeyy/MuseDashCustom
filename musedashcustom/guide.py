"""Offline audio proof for an edited difficulty, using the serialized BMS clock."""

import tempfile
import wave
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from .audio import _render_segment
from .gameplay import groups
from .outputs import AUTO, fingerprint, publish, unchanged
from .sheets import read_sheet
from .tasks import checkpoint

RATE = 22050


def cues(notes):
    for obj in groups(notes):
        when, lane, kind = obj[0]
        end = obj[-1][0]
        if kind == "0G":
            for index in range(max(1, int(np.ceil((end - when) / 0.12)))):
                yield when + 0.12 * index, lane, kind
        elif kind == "0F":
            yield when, lane, kind
            yield end, lane, "release"
        elif kind == "0E":
            yield when, 11, kind
            yield when, 12, kind
        else:
            yield when, lane, kind


@lru_cache(maxsize=40)
def tone(lane, kind):
    hz = 1240 if lane == 11 else 640
    duration = 0.055
    glide = 0
    volume = 0.63
    if kind == "0H":
        hz, glide, duration = 490, -300, 0.14
    elif kind == "0F":
        glide, duration = 420, 0.11
    elif kind == "release":
        glide, duration, volume = -350, 0.09, 0.47
    elif kind == "0G":
        duration = 0.035
    elif kind == "0E":
        volume = 0.46
    elif kind in ("22", "23"):
        hz, volume = 1780, 0.34
    elif kind in ("04", "0A"):
        volume = 0.86
    t = np.arange(round(duration * RATE)) / RATE
    phase = 2 * np.pi * (hz * t + 0.5 * glide * t * t / duration)
    envelope = (
        np.minimum(1, t / 0.0015)
        * np.exp(-4 * t / duration)
        * np.clip((duration - t) / 0.006, 0, 1)
    )
    return (volume * envelope * np.sin(phase)).astype(np.float32)


def write_cues(path, notes, length):
    """Mix in bounded chunks. The carry retains cues straddling block edges."""
    total = round(length * RATE)
    events = iter(
        sorted((round(t * RATE), lane, code) for t, lane, code in cues(notes))
    )
    current = next(events, None)
    carry = np.zeros(RATE // 4, dtype=np.float32)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, total, "NONE", ""))
        for start in range(0, total, RATE):
            checkpoint()
            samples = np.zeros(RATE + len(carry), dtype=np.float32)
            samples[: len(carry)] = carry
            while current and current[0] < start + RATE:
                at, lane, code = current
                burst = tone(lane, code)
                offset = at - start
                samples[offset : offset + len(burst)] += burst
                current = next(events, None)
            carry = samples[RATE:]
            block = samples[: min(RATE, total - start)]
            wav.writeframesraw((np.clip(block, -1, 1) * 32767).astype("<i2").tobytes())


def export_guide(
    project, target, settings, charts, level, *, expected=AUTO, overwrite=False
):
    target = Path(target)
    if target.suffix.lower() != ".ogg" or target.resolve() == project.source.resolve():
        raise ValueError("请为试听选择独立的 .ogg 文件")
    if expected is AUTO:
        expected = fingerprint(target)
    unchanged(target, expected)
    if expected is not None and not overwrite:
        raise FileExistsError(f"文件已存在 {target}")
    cfg = replace(settings, levels=(level,))
    info, sheets, _ = project.prepare(cfg, charts)
    _, (notes, _) = read_sheet(sheets[level].encode("utf-8"), info, level, decode=True)
    length = cfg.audio_duration(project.duration)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        backing = Path(tmp) / "pulses.wav"
        out = Path(tmp) / "guide.ogg"
        checkpoint("正在绘制音符提示…")
        write_cues(backing, notes, length)
        checkpoint("正在混合试听文件…")
        _render_segment(
            project.folder / "music.ogg", out, cfg, length, 0, length, 5, cues=backing
        )
        checkpoint()
        publish(out, target, expected)
    return len(notes)
