"""CustomAlbums BMS subset. Time in seconds relative to music start."""

import math
from collections import defaultdict

import numpy as np

SLOTS = 192
LEVELS = {1: ("简单", 3, 0.39), 2: ("困难", 6, 0.235), 3: ("大师", 9, 0.135)}


def arrange(events, duration, level, offset=0, special=False):
    gap = LEVELS[level][2]
    threshold = np.percentile([e[1] for e in events], {1: 65, 2: 35, 3: 0}[level])
    selected = []
    for t, power, lane in events:
        t += offset / 1000
        if power < threshold or t < 0 or t >= duration - 0.08:
            continue
        if selected and t - selected[-1][0] < gap:
            if power > selected[-1][1]:
                selected[-1] = (t, power, lane)
        else:
            selected.append((t, power, lane))
    notes = []
    for i, (t, power, lane) in enumerate(selected):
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


def bms(info, notes, level):
    bpm = float(info["bpm"])
    if not math.isfinite(bpm) or not 40 <= bpm <= 300:
        raise ValueError("BPM 须在 40–300 之间")
    if not notes:
        raise ValueError("谱面为空，请调整偏移或更换音乐")
    lines = [
        "#PLAYER 1",
        "#GENRE " + info["scene"],
        "#TITLE " + info["name"],
        "#ARTIST " + info["author"],
        "#LEVELDESIGN MuseDashCustom",
        "#BPM " + info["bpm"],
        "#PLAYLEVEL " + info[f"difficulty{level}"],
        "#00115:10",
    ]
    rows = defaultdict(lambda: ["00"] * SLOTS)
    for t, lane, code in notes:
        bar, index = divmod(round(t * bpm * SLOTS / 240), SLOTS)
        if not 0 <= bar < 999:
            raise ValueError("歌曲超过 BMS 小节范围，请降低 BPM 或裁剪")
        row = rows[bar + 1, lane]
        if row[index] != "00":
            raise ValueError("同轨音符重叠")
        row[index] = code
    lines.extend(
        f"#{bar:03}{lane}:{''.join(row)}" for (bar, lane), row in sorted(rows.items())
    )
    return "\n".join(lines) + "\n"
