"""Atomic A/B phrase operations. A continuous object can never be split."""

from dataclasses import dataclass
from .gameplay import check, groups, merge_events


@dataclass(frozen=True)
class Phrase:
    length: float
    events: tuple


def split(notes, span):
    if not span:
        raise ValueError("请先在定位页设置 A、B 点")
    start, end = span
    selected = []
    kept = []
    for obj in groups(notes):
        # Editor positions are integer milliseconds. Tolerate conversion of a
        # boundary to its closest slider value without moving any stored notes.
        left = round(obj[0][0] * 1000)
        right = round(obj[-1][0] * 1000)
        if left >= end or (left < start and right <= start):
            kept.extend(obj)
        elif left < start or right > end:
            raise ValueError("区间边界穿过长按或连打，请移动 A/B 点后再试")
        else:
            selected.extend(obj)
    if not selected:
        raise ValueError("当前区间没有可编辑音符")
    return sorted(selected), sorted(kept)


def copy_phrase(notes, span):
    selected, _ = split(notes, span)
    start, end = span
    return Phrase(
        (end - start) / 1000,
        tuple((max(0, t - start / 1000), lane, code) for t, lane, code in selected),
    )


def transformed(notes, span, operation):
    selected, kept = split(notes, span)
    if operation == "mirror":
        for t, lane, code in selected:
            if code == "0H":
                kept.append((t, lane, code))
            else:
                kept.append((t, 23 - lane, {"02": "03", "03": "02"}.get(code, code)))
    elif operation != "remove":
        raise ValueError("未知区间操作")
    kept.sort()
    check(kept)
    return kept


def paste(notes, phrase, at, duration):
    if not phrase:
        raise ValueError("请先复制 A/B 区间")
    if at < 0 or at + phrase.length > duration + 0.0005:
        raise ValueError("粘贴区间超出曲尾，原谱未修改")
    inserted = [(t + at, lane, code) for t, lane, code in phrase.events]
    if any(t >= duration for t, _, _ in inserted):
        raise ValueError("粘贴音符超出曲尾")
    try:
        result = merge_events(notes, inserted)
    except ValueError as exc:
        raise ValueError(f"粘贴存在冲突，原谱未修改 · {exc}") from exc
    return result
