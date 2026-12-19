"""Decode once to a common clock, then derive previews and onset features."""

import json
import subprocess
from pathlib import Path

import numpy as np

from .doctor import executable
from .tasks import checkpoint, run_tool

RATE = 11025
HOP = 110
MAX_SECONDS = 1200


def tags(source, track=1):
    """Metadata is optional. Never let a missing ffprobe block conversion."""
    source = Path(source).resolve()
    if not source.is_file():
        raise ValueError("请选择本地音视频文件")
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
                "format_tags=title,artist:stream_tags=title,artist,language:stream=index,codec_type,codec_name,channels,sample_rate:stream_disposition=attached_pic",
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
        streams = data.get("streams", [])
        for stream in streams:
            if (
                stream.get("codec_type") == "video"
                and stream.get("disposition", {}).get("attached_pic") == 1
                and stream.get("codec_name") in ("png", "mjpeg", "webp")
                and type(stream.get("index")) is int
            ):
                values["cover_stream"] = stream["index"]
                break
        streams = [s for s in streams if s.get("codec_type") == "audio"]
        values["tracks"] = []
        for i, stream in enumerate(streams, 1):
            labels = {
                k.lower(): " ".join(v.split())[:120]
                for k, v in stream.get("tags", {}).items()
                if isinstance(v, str)
            }
            values["tracks"].append(
                dict(
                    number=i,
                    codec=stream.get("codec_name", "?"),
                    channels=stream.get("channels", 0),
                    rate=stream.get("sample_rate", "?"),
                    title=labels.get("title", ""),
                    language=labels.get("language", ""),
                )
            )
        audio = streams[track - 1] if 1 <= track <= len(streams) else {}
        for group in (data.get("format", {}), audio):
            values.update(
                {
                    k.lower(): v
                    for k, v in group.get("tags", {}).items()
                    if k.lower() in ("title", "artist")
                    and isinstance(v, str)
                    and v.strip()
                }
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


def decode(source, folder, track=1, window=None):
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("请选择本地媒体文件")
    if type(track) is not int or track < 1:
        raise ValueError("音轨编号从 1 开始")
    checkpoint(f"正在转换第 {track} 条音轨…")
    music = folder / "music.ogg"
    seek = []
    limit = MAX_SECONDS + 1
    if window:
        start, limit = window
        if not 0 <= start < 1e12 or not 3 <= limit <= MAX_SECONDS:
            raise ValueError("导入片段起点或时长无效")
        seek = ["-ss", start]
    ffmpeg(
        *seek,
        "-i",
        source,
        "-map",
        f"0:a:{track - 1}",
        "-map_metadata",
        "-1",
        "-t",
        limit,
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


def _decode_pcm(music, *filters):
    raw = ffmpeg(
        "-t",
        MAX_SECONDS + 1,
        "-i",
        music,
        *filters,
        "-ac",
        1,
        "-ar",
        RATE,
        "-f",
        "f32le",
        "pipe:1",
    )
    pcm = np.frombuffer(raw, dtype="<f4")
    if not 3 <= len(pcm) / RATE <= MAX_SECONDS:
        raise ValueError(
            "输入须为 3 秒至 20 分钟。长文件可在分析选项指定片段或使用 --extract"
        )
    if not np.isfinite(pcm).all():
        raise ValueError("音频包含非有限采样值")
    return pcm


def _peak(pcm):
    return float(max(pcm.max(), -pcm.min()))


def samples_for(music):
    checkpoint("正在读取音频样本…")
    samples = _decode_pcm(music)
    peak = _peak(samples)
    # Opposite-polarity channels can cancel during mono conversion. For a
    # suspiciously low mix, compare the first channel before declaring silence.
    if peak < 0.03:
        checkpoint("正在检查声道相消…")
        left = _decode_pcm(music, "-af", "pan=mono|c0=c0")
        if _peak(left) > max(1e-6, 4 * peak):
            samples = left
            peak = _peak(left)
        del left
    # Normalize only the detector input, never the audio delivered to the game.
    if 1e-6 < peak < 0.03:
        samples = samples * (0.5 / peak)
    return samples


def _localize(samples, peaks, strength):
    """Confirm spectral peaks using the waveform around the analysis window.

    A new transient raises positive spectral flux before the FFT centre reaches
    it. Track the first plausible rise, excluding abrupt fades into silence.
    """
    peak_indices = []
    times = []
    for group in range(0, len(peaks), 512):
        checkpoint()
        for i in peaks[group : group + 512]:
            start = i * HOP
            frame = np.abs(samples[start : start + 640])
            before = frame[:140].max()
            after = frame[160:].max()
            if after < 1e-7 or (
                before > 0 and frame[460:].max() < before * 0.1 and after < before * 1.5
            ):
                continue
            if start == 0 and before > after * 0.3:
                point = int(np.argmax(frame > frame.max() * 0.05))
            elif after > before * 1.32:
                threshold = max(before * 1.2, after * 0.05)
                point = 160 + int(np.argmax(frame[160:] >= threshold))
                if point > 505:
                    continue
            else:
                # Spectral changes can also be real onsets over a loud backing.
                point = 320
            seconds = (start + point) / RATE
            if times and seconds - times[-1] < 0.065:
                if strength[i] > strength[peak_indices[-1]]:
                    peak_indices[-1] = i
                continue
            peak_indices.append(i)
            times.append(seconds)
    return np.array(peak_indices, dtype=int), np.array(times)


def _steady_tempo(times, powers):
    """Estimate a stable pulse, accounting for interruptions and weak subdivisions."""
    intervals = np.diff(times)
    if len(intervals) < 4:
        return None
    period = float(np.median(intervals))
    if not 60 / 188 <= period <= 60 / 70:
        return None
    tolerance = min(0.025, period * 0.06)
    regular = np.abs(intervals - period) < tolerance
    if regular.mean() >= 0.8:
        if regular.all():
            period = (times[-1] - times[0]) / len(intervals)
        else:
            period = float(intervals[regular].mean())
    elif len(times) >= 16 and regular.mean() >= 0.48:
        # Extra off-grid notes may split a beat. Verify strong support for
        # one phase and refine period using the inlier beat numbers.
        period = float(np.median(intervals[regular]))
        phase = (times - times[0]) / period
        angle = np.exp(2j * np.pi * phase).mean()
        error = phase - np.angle(angle) / (2 * np.pi)
        index = np.rint(error)
        keep = abs(error - index) < 0.08
        if keep.mean() < 0.72 or abs(angle) < 0.6:
            return None
        x = index[keep]
        y = times[keep]
        x = x - x.mean()
        norm = np.sum(x * x)
        if norm <= 0:
            return None
        period = float(np.sum(x * (y - y.mean())) / norm)
    else:
        return None
    bpm = 60 / period
    if bpm >= 140 and len(times) >= 16:
        # Uniform weak hi-hats between stronger pulses can double the estimate.
        index = np.rint((times - times[0]) / period).astype(int)
        sides = [powers[index % 2 == parity] for parity in (0, 1)]
        if min(map(len, sides)) >= 6:
            weak, strong = sorted(sides, key=np.median)
            if np.median(weak) < 0.38 * np.median(strong) and np.percentile(
                weak, 80
            ) < 0.7 * np.percentile(strong, 30):
                bpm *= 0.5
    return float(bpm)


def _resolve_half_speed(estimate, times, powers):
    """Check the faster hypothesis only when both beat parities carry accents."""
    if not 70 <= estimate <= 94 or len(times) < 24:
        return estimate
    high = float(np.percentile(powers, 85))
    strong = times[powers >= 0.55 * high]
    # A tiny error in an autocorrelation lag can move the phase by an
    # entire beat over a long recording. Vote on bounded windows instead.
    if len(strong) < 12:
        return estimate
    duration = strong[-1] - strong[0]
    if duration <= 40:
        return _accent_hypothesis(estimate, strong)
    groups = np.floor((strong - strong[0]) / 24.0).astype(int)
    blocks = np.split(strong, np.flatnonzero(np.diff(groups)) + 1)
    votes = []
    for block in blocks:
        if len(block) < 12:
            continue
        fast = _accent_hypothesis(estimate, block)
        if fast > estimate * 1.9:
            votes.append((fast, len(block)))
    if sum(size for _, size in votes) < 0.65 * len(strong):
        return estimate
    return float(np.median([speed for speed, _ in votes]))


def _accent_hypothesis(estimate, strong):
    phase = (strong - strong[0]) * (estimate / 30)
    vector = np.exp(2j * np.pi * phase).mean()
    if abs(vector) < 0.54:
        return estimate
    shifted = phase - np.angle(vector) / (2 * np.pi)
    indices = np.rint(shifted).astype(int)
    keep = np.abs(shifted - indices) < 0.10
    if keep.mean() < 0.65:
        return estimate
    hits = indices[keep]
    # A genuinely slow pulse should leave alternate positions empty, even
    # with a persistent echo or a quieter subdivision between the beats.
    coverage = np.bincount(hits % 2, minlength=2)
    if min(coverage) < 0.2 * (hits[-1] - hits[0] + 1):
        return estimate
    x = hits - hits.mean()
    y = strong[keep]
    period = np.sum(x * (y - y.mean())) / np.sum(x * x)
    fast = 60 / period
    return float(fast) if abs(fast / estimate - 2) < 0.02 else estimate


def _steady_tone(samples):
    """Guard against Hann-window leakage on unmodulated sustained test tones."""
    count = min(96, len(samples) // 4096)
    if count < 2:
        return False
    starts = np.linspace(0, len(samples) - 4096, count, dtype=int)
    frames = np.lib.stride_tricks.sliding_window_view(samples, 4096)[starts]
    power = np.abs(np.fft.rfft(frames * np.hanning(4096))) ** 2
    modes = power.argmax(axis=1)
    if modes.min() != modes.max():
        return False
    dominant = int(modes[0])
    total = power.sum(axis=1)
    main = power[:, max(0, dominant - 2) : dominant + 3].sum(axis=1)
    return bool(np.all(main >= total * 0.995) and total.min() >= total.max() * 0.97)


def analyze(samples):
    # Positive spectral flux in overlapping windows. Keep FFT memory bounded.
    checkpoint("正在分析节拍和音符强度…")
    if len(samples) < RATE * 3 or _steady_tone(samples):
        raise ValueError(
            "音频静音或持续单音。非静音素材可先选择「分析选项 → 手动 BPM」"
        )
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
    peaks, times = _localize(samples, peaks, strength)
    if len(peaks) < 3:
        raise ValueError(
            "瞬态太少，请选择「分析选项 → 手动 BPM」或使用 --pulse 和 --bpm"
        )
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
    estimate = _steady_tempo(times, strength[peaks])
    if estimate is None:
        estimate = _resolve_half_speed(60 * RATE / HOP / period, times, strength[peaks])
    bpm = (
        round(estimate) if abs(estimate - round(estimate)) < 0.2 else round(estimate, 1)
    )
    balance = high[peaks] / (low[peaks] + 1e-8)
    split = np.median(balance)
    events = [
        (float(t), float(strength[i]), 11 if ratio > split else 12)
        for i, ratio, t in zip(peaks, balance, times)
    ]
    return float(bpm), events


def _render_segment(source, target, cfg, full, start, length, quality, *, cues=None):
    """Apply fades on the trimmed song clock, not the excerpt's local clock."""
    filters = [f"volume={cfg.gain}dB"]
    if cfg.fade:
        # Input seeking starts the stream at zero. Restore the segment's
        # position for the fade envelopes and reset PTS for output duration.
        filters.extend(
            [
                f"asetpts=N/SR/TB+{start}/TB",
                f"afade=t=in:d={cfg.fade}",
                f"afade=t=out:st={full - cfg.fade}:d={cfg.fade}",
                "asetpts=N/SR/TB",
            ]
        )
    source_args = ["-ss", round(cfg.start + start, 9), "-i", source]
    if cues is not None:
        mix = (
            "[0:a:0]"
            + ",".join(filters)
            + ",asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo[music];[1:a:0]aformat=sample_rates=44100:channel_layouts=stereo[ticks];[music][ticks]amix=inputs=2:duration=first:weights='0.72 0.4':normalize=0[out]"
        )
        source_args.extend(["-i", cues, "-filter_complex", mix, "-map", "[out]"])
    else:
        source_args.extend(["-map", "0:a:0", "-af", ",".join(filters)])
    ffmpeg(
        *source_args,
        "-map_metadata",
        "-1",
        "-t",
        round(length, 9),
        "-c:a",
        "libvorbis",
        "-q:a",
        quality,
        target,
    )


def render_preview(folder, output, settings, duration):
    """Seek directly to the requested excerpt, even on very long tracks."""
    full = settings.audio_duration(duration)
    start = (
        settings.preview
        if settings.preview >= 0
        else max(0, min(full * 0.33, full - settings.length))
    )
    length = min(settings.length, full - start)
    checkpoint("正在生成选曲试听片段…")
    target = output / "demo.ogg"
    _render_segment(folder / "music.ogg", target, settings, full, start, length, 4)
    return target


def render_song(folder, output, settings, duration):
    checkpoint("正在处理裁剪与音量…")
    full = settings.check(duration)
    original = folder / "music.ogg"
    music = original
    if settings.start or settings.end or settings.gain or settings.fade:
        music = output / "music.ogg"
        _render_segment(original, music, settings, full, 0, full, 5)
    return music, render_preview(folder, output, settings, duration)
