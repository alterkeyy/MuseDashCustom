"""CustomAlbums BMS subset. Time in seconds relative to music start."""

from bisect import bisect_right
from collections import defaultdict

import numpy as np

from .gameplay import check, crop, enrich
from .timing import SLOTS, BeatGrid, PlaybackClock

LEVELS = {1: ("简单", 3, 0.39), 2: ("困难", 6, 0.235), 3: ("大师", 9, 0.135)}


def select_events(events, duration, level, offset, density, style, bpm):
    """Choose compatible onsets without letting a crescendo erase earlier beats."""
    gap = max(0.10, LEVELS[level][2] * 100 / density)
    percentile = float(
        np.clip({1: 65, 2: 35, 3: 0}[level] + (100 - density) * 0.55, 0, 92)
    )
    shift = offset / 1000
    emphasis = {"bass": 12, "treble": 11}.get(style)
    candidates = []
    for t, power, lane in events:
        if emphasis and lane != emphasis:
            power *= 0.5
        if 0 <= t + shift < duration - 0.08 and power > 0:
            candidates.append((t + shift, power, lane))
    if not candidates:
        return [], 0.0
    powers = np.array([p for _, p, _ in candidates])
    threshold = float(np.percentile(powers, percentile))
    # Preserve soft passages without filling silence with invented hits.
    phrases = defaultdict(list)
    for i, (t, _, _) in enumerate(candidates):
        phrases[int(t * bpm / 480)].append(i)
    filtered = []
    for indices in phrases.values():
        floor = threshold
        if max(powers[indices]) < threshold or len(indices) >= 4:
            floor = min(
                threshold,
                max(
                    0.04 * threshold, float(np.percentile(powers[indices], percentile))
                ),
            )
        filtered.extend(candidates[i] for i in indices if powers[i] >= floor)
    # Weighted interval scheduling. A group of overlapping candidates cannot
    # keep pushing the same surviving event towards the end of the phrase.
    times = [n[0] for n in filtered]
    best = [0.0]
    predecessors = []
    for i, (t, power, _) in enumerate(filtered):
        j = bisect_right(times, t - gap + 1e-9, 0, i)
        score = best[j] + 1 + power / (power + threshold)
        if score > best[-1] + 1e-10:
            predecessors.append(j)
            best.append(score)
        else:
            predecessors.append(None)
            best.append(best[-1])
    result = []
    k = len(filtered)
    while k:
        pred = predecessors[k - 1]
        if pred is None:
            k -= 1
        else:
            result.append(filtered[k - 1])
            k = pred
    return result[::-1], threshold


def arrange(
    events,
    duration,
    level,
    offset=0,
    special=False,
    density=100,
    style="balanced",
    *,
    features=(),
    spans=None,
    bpm=120,
):
    selected, threshold = select_events(
        events, duration, level, offset, density, style, bpm
    )
    if special and not features and spans is not None:
        features = ("holds", "gears")
    if features or style == "phrases":
        return enrich(
            selected, duration, level, bpm, features, spans or (), offset, style
        )
    notes = []
    for i, (t, power, lane) in enumerate(selected):
        if style == "alternate":
            lane = 12 - i % 2
        elif style == "mirror":
            lane = 23 - lane
        space = (selected[i + 1][0] if i + 1 < len(selected) else duration) - t
        kind = "04" if power > threshold * 2 else "01"
        if special and level > 1 and i and space >= 0.85 and i % 4 == 0:
            notes.extend([(t, lane, "0F"), (t + min(space - 0.24, 1.3), lane, "0F")])
            continue
        if (
            special
            and level == 3
            and i % 16 == 10
            and space > 0.48
            and t - selected[i - 1][0] > 0.42
        ):
            lane, kind = 12, "0H"
        notes.append((t, lane, kind))
    return notes


def bms(info, notes, level, changes=()):
    bpm = float(info["bpm"])
    grid = BeatGrid(bpm, changes)
    if not notes:
        raise ValueError("谱面为空，请调整偏移或更换音乐")
    lines = [
        "#PLAYER 1",
        "#GENRE " + info["scene"],
        "#TITLE " + info["name"],
        "#ARTIST " + info["author"],
        "#LEVELDESIGN " + info.get("levelDesigner", "MuseDashCustom"),
        "#BPM " + info["bpm"],
        "#PLAYLEVEL " + info[f"difficulty{level}"],
        "#00115:10",
    ]
    rows = defaultdict(lambda: ["00"] * SLOTS)
    lines.extend(f"#{bar:03}03:{tempo:02X}" for bar, tempo in grid.changes)
    slots = PlaybackClock(grid).nearest([n[0] for n in notes])
    events = [
        (slot, lane, code) for slot, (_, lane, code) in zip(slots, notes, strict=True)
    ]
    check(events)
    for slot, lane, code in events:
        bar, index = divmod(slot, SLOTS)
        row = rows[bar + 1, lane]
        if row[index] != "00":
            raise ValueError("同轨音符重叠")
        row[index] = code
    lines.extend(
        f"#{bar:03}{lane}:{''.join(row)}" for (bar, lane), row in sorted(rows.items())
    )
    return "\n".join(lines) + "\n"


def clipped(notes, start, end):
    return crop(notes, start, end)
