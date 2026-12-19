"""Local stem selection and optional variable-tempo estimation."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .audio import analyze, samples_for
from .tasks import checkpoint, run_tool


def stem_events(folder, stem, device):
    binary = shutil.which("demucs")
    if not binary:
        raise ValueError(
            "未找到 Demucs。请安装独立的 demucs 命令及 htdemucs 模型，或选择原曲。"
        )
    if device not in ("cpu", "cuda", "auto") or stem not in (
        "drums",
        "bass",
        "vocals",
        "other",
    ):
        raise ValueError("分轨参数无效")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        cmd = [binary, "-n", "htdemucs", "--two-stems", stem, "--out", tmp]
        if device != "auto":
            cmd += ["--device", device]
        cmd.append(str(folder / "music.ogg"))
        checkpoint("Demucs 正在分轨，首次使用可能需要下载模型…")
        try:
            job = run_tool(
                cmd,
                timeout=3600,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(
                "Demucs 超过一小时未完成，请检查模型或切换到原曲分析"
            ) from exc
        if job.returncode:
            raise ValueError(
                "Demucs 分轨失败 " + job.stderr.decode(errors="replace")[-350:]
            )
        return analyze(samples_for(Path(tmp) / "htdemucs" / "music" / (stem + ".wav")))


def tempo_map(events, duration, bpm):
    """Return (bar, integer BPM) changes, aligned to the preceding tempo grid."""
    if not events:
        return []
    values = np.zeros(int(duration * 100) + 1)
    for t, power, _ in events:
        index = round(t * 100)
        if 0 <= index < len(values):
            values[index] = max(values[index], power)
    values = np.convolve(values, [0.2, 0.7, 1, 0.7, 0.2], "same")
    bar = 1
    start = 0.0
    changes = []
    while start + 5 < duration and bar < 999:
        if bar > 1:
            section = values[round(start * 100) : round((start + 10) * 100)]
            corr = np.correlate(section, section, "full")[len(section) - 1 :]
            k = max(range(32, 86), key=lambda j: corr[j] + 0.4 * corr[2 * j])
            new = round(6000 / k)
            estimates = []
            for n in range(1, 6):
                center = k * n
                peak = center - 3 + int(np.argmax(corr[center - 3 : center + 4]))
                if corr[peak] > 0.15 * corr[0]:
                    estimates.append(6000 * n / peak)
            if estimates:
                new = round(float(np.median(estimates)))
            if (
                corr[k] > 0.27 * corr[0]
                and abs(new - bpm) >= 4
                and 0.65 < new / bpm < 1.6
            ):
                bpm = new
                changes.append((bar, bpm))
        start += 4 * 240 / bpm
        bar += 4
    return changes


def sections(events, duration):
    """Group adjacent 8-second windows of comparable onset energy."""
    count = max(1, int(np.ceil(duration / 8)))
    energy = np.zeros(count)
    for t, power, _ in events:
        energy[min(count - 1, int(t // 8))] += power
    mean = max(1e-8, energy.mean())
    output = []
    for i, value in enumerate(energy):
        name = (
            "密集" if value > mean * 1.25 else "舒缓" if value < mean * 0.65 else "常规"
        )
        if not output or output[-1][1] != name:
            output.append((i * 8, name))
    return output
