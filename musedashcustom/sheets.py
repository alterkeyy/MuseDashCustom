"""Reader for Studio's BMS subset, in the same timing order as CustomAlbums."""

import re

from .gameplay import check
from .timing import SLOTS, BeatGrid, PlaybackClock

TEMPO = re.compile(r"#([0-9]{3})03:([0-9A-F]{2})")
ROW = re.compile(r"#([0-9]{3})(11|12):([0-9A-Z]{384})")
MUSIC = "#00115:10"


def read_sheet(raw, info, level, *, decode=False):
    name = f"map{level}.bms"
    expected = {
        "#GENRE": info["scene"],
        "#PLAYER": "1",
        "#BPM": info["bpm"],
        "#TITLE": info["name"],
        "#ARTIST": info.get("author", ""),
        "#LEVELDESIGN": info.get("levelDesigner", ""),
        "#PLAYLEVEL": info[f"difficulty{level}"],
    }
    headers = set()
    music = False
    timeline = []
    changes = []
    for number, text in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        line = text.strip()
        if not line:
            continue
        key, _, value = line.partition(" ")
        if key in expected:
            if key in headers or value != expected[key].strip():
                raise ValueError(
                    f"{name} 第 {number} 行 · {key} 重复或与 info.json 不符"
                )
            if key == "#BPM" and (music or timeline or changes):
                raise ValueError(f"{name} · BPM 必须在时间事件之前")
            headers.add(key)
            continue
        if line == MUSIC:
            if music:
                raise ValueError(f"{name} · 重复的音乐事件")
            music = True
            continue
        change = TEMPO.fullmatch(line)
        if change:
            if timeline:
                raise ValueError(f"{name} · 变速必须写在音符之前，避免上游按旧速度解析")
            changes.append((int(change[1]), int(change[2], 16)))
            continue
        match = ROW.fullmatch(line)
        if not match:
            if line.startswith(("*", ";", "#WAV")):
                continue
            raise ValueError(f"{name} 第 {number} 行 · 不支持的通道、扩展或格式")
        bar, lane, row = match.groups()
        offset = (int(bar) - 1) * SLOTS
        for index in range(0, len(row), 2):
            code = row[index : index + 2]
            if code == "00":
                continue
            if len(timeline) >= 32766:
                raise ValueError(f"{name} · 事件过多，请降低密度或分段导出")
            timeline.append((offset + index // 2, int(lane), code))
    if not music or not {"#PLAYER", "#GENRE", "#BPM"} <= headers:
        raise ValueError(f"{name} · 缺少必要谱面头或音乐事件")
    grid = BeatGrid(float(info["bpm"]), changes)
    timeline.sort()
    if not timeline or timeline[0][0] < 0:
        raise ValueError(f"{name} · 谱面为空或事件早于音乐")
    check(timeline)
    if not decode:
        return len(timeline), None
    times = PlaybackClock(grid).times([n[0] for n in timeline])
    notes = [
        (float(t), lane, code)
        for t, (_, lane, code) in zip(times, timeline, strict=True)
    ]
    return len(timeline), (notes, changes)
