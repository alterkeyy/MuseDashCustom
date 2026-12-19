"""Shared lane rules for editing, importing, quantization and trimming."""

from collections import Counter
from itertools import groupby
from math import isfinite

from .tasks import checkpoint

FEATURES = {
    "holds": "延音长按",
    "cross": "长按跨轨",
    "doubles": "双押",
    "mash": "密集连打",
    "gears": "齿轮",
    "items": "爱心与音符",
    "variants": "幽灵与变体",
}


BRUSHES = {
    "01": "单击",
    "04": "重击",
    "0F": "长按",
    "0H": "齿轮",
    "0E": "双押",
    "0G": "连打",
    "0A": "大型",
    "21": "幽灵",
    "22": "爱心",
    "23": "音符",
    "02": "上飘",
    "03": "下落",
}
RANGES = {"0F", "0G"}


def groups(notes):
    """Yield logical objects, preserving matching endpoints across opposite-lane taps."""
    active = None
    last = None
    for t, items in groupby(notes, key=lambda n: n[0]):
        row = list(items)
        if not isfinite(t) or last is not None and t <= last:
            raise ValueError("事件必须按时间排列")
        last = t
        if len(row) > 1 or row[0][2] == "0E":
            if active or sorted(row) != [(t, 11, "0E"), (t, 12, "0E")]:
                raise ValueError("双押必须同一时刻上下轨各一个，且不能与长按重叠")
            yield tuple(row)
            continue
        note = row[0]
        _, lane, code = note
        if lane not in (11, 12) or code not in BRUSHES:
            raise ValueError("轨道或音符类型无效")
        if active:
            if (lane, code) == active[1:]:
                yield active, note
                active = None
                continue
            if lane == active[1] or active[2] == "0G" or code in RANGES or code == "0H":
                raise ValueError("长按期间只可在另一轨加入单点，连打期间需留空")
        if code in RANGES:
            active = note
        else:
            yield (note,)
    if active:
        raise ValueError("长按或连打缺少终点")


def check(notes, minimum=0):
    previous = None
    for _ in groups(notes):
        pass
    if minimum:
        for t, _, _ in notes:
            if previous is not None and 0 < t - previous < minimum - 1e-8:
                raise ValueError("音符间隔太短")
            previous = t


def crop(notes, start, end):
    return sorted(
        (t - start, lane, code)
        for obj in groups(notes)
        if start <= obj[0][0] and obj[-1][0] < end
        for t, lane, code in obj
    )


def objects_at(notes, t, lane, radius):
    choices = []
    for obj in groups(notes):
        if not any(n[1] == lane for n in obj):
            continue
        distance = max(obj[0][0] - t, t - obj[-1][0], 0.0)
        if distance <= radius:
            choices.append((distance, obj))
    return min(choices, default=(None, ()), key=lambda x: x[0])[1]


def merge_events(notes, added):
    """Validate both sets as objects before interleaving their endpoints."""
    if any(code in RANGES for _, _, code in added):
        spans = sorted(
            (obj[0][0], obj[-1][0])
            for source in (notes, added)
            for obj in groups(source)
            if obj[0][2] in RANGES
        )
        if any(left[1] >= right[0] for left, right in zip(spans, spans[1:])):
            raise ValueError("持续段重叠，不能改变原有长按或连打的配对")
    merged = sorted([*notes, *added])
    check(merged, 0.08)
    return merged


def change(notes, t, lane, code, duration, end=None, radius=0.08):
    if not 0 <= t < duration:
        raise ValueError("请选择歌曲范围内的位置")
    if not code:
        obj = objects_at(notes, t, lane, radius)
        return [note for note in notes if note not in obj]
    if code == "0E":
        added = [(t, 11, code), (t, 12, code)]
    elif code in RANGES:
        if end is None or end - t < 0.15 - 1e-8 or end >= duration:
            raise ValueError("长按或连打至少 0.15 秒且不能超过曲尾")
        added = [(t, lane, code), (end, lane, code)]
    else:
        added = [(t, 12 if code == "0H" else lane, code)]
    return merge_events(notes, added)


def summary(notes):
    counts = Counter(obj[0][2] for obj in groups(notes))
    return "  ·  ".join(
        [f"{sum(counts.values())} 组"]
        + [
            f"{BRUSHES[key]} {counts[key]}"
            for key in ("0F", "0E", "0G", "0H")
            if counts[key]
        ]
    )


def sustains(samples, rate):
    """Find persistent spectral peaks at 40 ms intervals, allowing one weak frame."""
    import numpy as np

    hop = round(0.04 * rate)
    size = 1024
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::hop]
    window = np.hanning(size)
    tracks = {}
    result = []
    for start in range(0, len(frames), 512):
        checkpoint()
        spectrum = np.abs(np.fft.rfft(frames[start : start + 512] * window))[:, 6:190]
        peaks = (
            (spectrum[:, 1:-1] > spectrum[:, :-2])
            & (spectrum[:, 1:-1] >= spectrum[:, 2:])
            & (
                spectrum[:, 1:-1]
                > np.maximum(0.18, spectrum.max(axis=1, keepdims=True) * 0.23)
            )
        )
        for idx, row in enumerate(peaks, start):
            candidates = set(np.flatnonzero(row).tolist())
            for freq, (first, last, peak) in list(tracks.items()):
                match = next(
                    (f for f in (freq, freq - 1, freq + 1) if f in candidates), None
                )
                if match is not None and spectrum[idx - start, match + 1] > 0.16 * peak:
                    tracks[freq] = (
                        first,
                        idx,
                        max(peak, spectrum[idx - start, match + 1]),
                    )
                    candidates.remove(match)
                elif idx - last >= 2:
                    if last - first >= 14:
                        result.append((first, last))
                    del tracks[freq]
            for f in candidates:
                tracks.setdefault(f, (idx, idx, spectrum[idx - start, f + 1]))
    result.extend(
        (first, last) for first, last, _ in tracks.values() if last - first >= 14
    )
    merged = []
    for first, last in sorted(result):
        a = first * hop / rate
        b = (last * hop + size / 2) / rate
        if merged and a - merged[-1][0] < 0.16:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def enrich(selected, duration, level, bpm, features, spans, offset, style):
    """Compose phrases from real onsets. Reserve both lanes during mashers."""
    import numpy as np

    if not selected:
        return []
    beat = 60 / bpm
    accent = float(np.percentile([p for _, p, _ in selected], 72))
    notes = []
    last_release = -10.0
    next_range = next_gear = 0
    next_double = next_item = 2 * beat
    next_mash = 4 * beat
    intervals = [(a + offset / 1000, b + offset / 1000) for a, b in spans]
    cursor = i = 0
    streak = 0
    while i < len(selected):
        t, power, lane = selected[i]
        # A generated sustain can end after the most recent source onset.
        # Cooldowns must start at the release, even after an opposite-lane tap.
        prev = t - max(last_release, selected[i - 1][0] if i else -10.0)
        gap = selected[i + 1][0] - t if i + 1 < len(selected) else duration - t
        if style == "alternate":
            lane = 12 - i % 2
        elif style == "mirror":
            lane = 23 - lane
        elif style == "phrases":
            pattern = (
                (12, 11, 12, 11),
                (12, 12, 11, 11),
                (11, 12, 12, 11),
                (11, 11, 12, 11),
            )[int(t / (beat * 8)) % 4]
            lane = pattern[i % 4]
        if notes and lane == notes[-1][1]:
            streak += 1
        else:
            streak = 0
        if style == "phrases" and streak >= 3:
            lane = 23 - lane
            streak = 0
        while cursor < len(intervals) and intervals[cursor][1] < t + 0.4:
            cursor += 1
        if level > 1 and t >= next_range:
            if (
                "holds" in features
                and cursor < len(intervals)
                and intervals[cursor][0] <= t + 0.13
            ):
                end = min(
                    intervals[cursor][1],
                    duration - 0.12,
                    t + beat * (6 if level == 3 else 4),
                )
                j = i + 1
                while j < len(selected) and selected[j][0] < end + 0.12:
                    if selected[j][0] >= end - 0.12:
                        end = selected[j][0] - 0.14
                        break
                    j += 1
                if end - t >= 0.43:
                    notes.extend([(t, lane, "0F"), (end, lane, "0F")])
                    if level == 3 and "cross" in features:
                        last = t
                        for u, force, _ in selected[i + 1 : j]:
                            if u - last >= 0.22 and end - u >= 0.17:
                                notes.append(
                                    (u, 23 - lane, "04" if force >= accent else "01")
                                )
                                last = u
                    i = j
                    last_release = end
                    next_range = end + beat * 3
                    cursor += 1
                    continue
            pending_hold = (
                "holds" in features
                and cursor < len(intervals)
                and intervals[cursor][0] < t + 1.6 + beat * 2
            )
            if (
                "mash" in features
                and level == 3
                and i + 4 < len(selected)
                and t >= next_mash
                and not pending_hold
            ):
                j = i
                while (
                    j + 1 < len(selected)
                    and selected[j + 1][0] - selected[j][0] <= min(0.26, beat * 0.56)
                    and selected[j + 1][0] - t <= 1.6
                ):
                    j += 1
                if j - i >= 4 and selected[j][0] - t >= 0.5:
                    end = selected[j][0]
                    notes.extend([(t, lane, "0G"), (end, lane, "0G")])
                    next_range = end + beat * 2
                    next_mash = end + beat * 12
                    next_double = max(next_double, end + 0.45)
                    i = j + 1
                    continue
        code = "04" if power >= accent else "01"
        if (
            level > 1
            and "doubles" in features
            and power >= accent
            and t >= next_double
            and min(prev, gap) >= 0.21
        ):
            notes.extend([(t, 11, "0E"), (t, 12, "0E")])
            next_double = t + beat * (6 if level == 3 else 10)
            i += 1
            continue
        if (
            "gears" in features
            and level == 3
            and t >= next_gear
            and min(prev, gap) >= 0.42
            and t >= 3
        ):
            code, lane = "0H", 12
            next_gear = t + beat * 12
        elif "items" in features and t >= next_item and gap >= 0.35 and power < accent:
            code = "22" if t > 12 and gap >= 0.48 else "23"
            next_item = t + beat * 14
        elif "variants" in features and level > 1:
            if power >= accent and gap >= 0.35 and i % 3 == 0:
                code = "0A"
            elif i % 7 == 4 and prev > 0.2:
                code = "21"
            elif prev <= 0.3 and i % 4 in (1, 2):
                code = "02" if lane == 12 else "03"
        notes.append((t, lane, code))
        i += 1
    notes.sort()
    check(notes)
    return notes


def profile(notes):
    """Find the busiest half-open two-second window and longest interior rest."""
    objects = sorted(groups(notes), key=lambda obj: obj[0][0])
    lanes = {"air": 0, "ground": 0, "both": 0}
    peak = 0
    peak_at = gap = gap_at = 0.0
    covered = None
    first = 0
    for i, obj in enumerate(objects):
        start, lane, code = obj[0]
        lanes["both" if code == "0E" else "air" if lane == 11 else "ground"] += 1
        while objects[first][0][0] <= start - 2 + 1e-10:
            first += 1
        if i - first + 1 > peak:
            peak = i - first + 1
            peak_at = objects[first][0][0]
        if covered is not None and start - covered > gap:
            gap = start - covered
            gap_at = covered
        covered = max(covered if covered is not None else start, obj[-1][0])
    return dict(
        lanes=lanes,
        peak_groups=peak,
        peak_at=round(peak_at, 5),
        gap_seconds=round(gap, 5),
        gap_at=round(gap_at, 5),
    )
