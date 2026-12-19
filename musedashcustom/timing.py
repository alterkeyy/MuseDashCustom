"""Convert between the BMS slot grid and elapsed music time."""

from bisect import bisect_right
from math import ceil

import numpy as np

SLOTS = 192


class BeatGrid:
    def __init__(self, bpm, changes=(), *, origin=0):
        if type(origin) not in (int, float) or not 0 <= origin <= 1200:
            raise ValueError("变速表起点无效")
        self.origin = origin
        if type(bpm) not in (float, int) or not 40 <= bpm <= 300:
            raise ValueError("BPM 须在 40–300 之间")
        self.bpm = bpm
        self.slots = [0]
        self.seconds = [0.0]
        self.rates = [bpm * SLOTS / 240]
        self.changes = []
        for item in changes:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValueError("无效的变速事件")
            bar, tempo = item
            if (
                type(bar) is not int
                or type(tempo) is not int
                or not 2 <= bar <= 999
                or not 40 <= tempo <= 255
            ):
                raise ValueError("变速小节或速度越界")
            slot = (bar - 1) * SLOTS
            if slot <= self.slots[-1]:
                raise ValueError("变速小节必须递增")
            self.seconds.append(self.at(slot))
            self.slots.append(slot)
            self.rates.append(tempo * SLOTS / 240)
            self.changes.append((bar, tempo))

    def at(self, slot):
        i = max(0, bisect_right(self.slots, slot) - 1)
        return self.seconds[i] + (slot - self.slots[i]) / self.rates[i]

    def position(self, seconds):
        i = max(0, bisect_right(self.seconds, seconds) - 1)
        return self.slots[i] + (seconds - self.seconds[i]) * self.rates[i]

    def snap(self, seconds, step):
        left = int(self.position(seconds) // step) * step
        return min(self.at(left), self.at(left + step), key=lambda x: abs(x - seconds))

    def ticks(self, start, end, step):
        first = ceil(self.position(start) / step - 1e-9)
        stop = ceil(self.position(end) / step + 1e-9)
        for n in range(first, stop):
            yield self.at(n * step)


def read_grids(data):
    if not isinstance(data, dict) or not set(data) <= {"1", "2", "3"}:
        raise ValueError("工程时间网格无效")
    result = {}
    for key, value in data.items():
        if not isinstance(value, dict) or not isinstance(value.get("changes"), list):
            raise ValueError("工程变速表无效")
        result[int(key)] = BeatGrid(
            value.get("bpm"), value["changes"], origin=value.get("origin", 0)
        )
    return result


class PlaybackClock:
    """Mirror the loader's rounded single-precision bar accumulator.

    BeatGrid remains the exact musical grid. BMS locations must be selected
    against the clock that will actually interpret them, including measure 000.
    """

    def __init__(self, grid):
        rates = np.full(1001, grid.bpm, dtype=np.float32)
        for bar, tempo in grid.changes:
            rates[bar:] = tempo
        self.length = np.float32(60) / rates * np.float32(4)
        # The parser rounds each increment to microseconds before adding it
        # to a float. Summing in double here would reintroduce long-song drift.
        self.starts = np.cumsum(self.round_step(self.length), dtype=np.float32)
        self.boundaries = self.starts.astype(np.float64) - float(self.starts[0])

    @staticmethod
    def round_step(values):
        micro = np.float32(1e-6)
        return np.rint(values / micro) * micro

    def times(self, slots):
        bars, sub = np.divmod(np.asarray(slots, dtype=np.int64), SLOTS)
        # Tick rounding also depends on the magnitude of the absolute bar.
        whole = (bars + 1).astype(np.float32)
        part = (whole + sub.astype(np.float32) / SLOTS) - whole
        delta = self.round_step(part * self.length[bars + 1])
        return (self.starts[bars] + delta).astype(np.float64) - float(self.starts[0])

    def nearest(self, times):
        target = np.asarray(times, dtype=np.float64)
        if (
            not np.all(np.isfinite(target))
            or np.any(target < 0)
            or np.any(target >= self.boundaries[999])
        ):
            raise ValueError("歌曲超过 BMS 小节范围，请降低 BPM 或裁剪")
        bars = np.searchsorted(self.boundaries, target, side="right") - 1
        left = bars * SLOTS + np.floor(
            (target - self.boundaries[bars]) * SLOTS / self.length[bars + 1]
        ).astype(np.int64)
        left = np.clip(left, 0, 999 * SLOTS - 1)
        right = left + 1
        best = np.where(
            abs(self.times(left) - target) <= abs(self.times(right) - target),
            left,
            right,
        )
        if np.any(best >= 999 * SLOTS):
            raise ValueError("歌曲超过 BMS 小节范围，请降低 BPM 或裁剪")
        return best.tolist()


def pulses(duration, bpm, subdivision=1, first=0):
    """An explicit metrical scaffold for weak or absent transients."""
    if (
        not 40 <= bpm <= 300
        or subdivision not in (1, 2, 4)
        or not 0 <= first < duration - 0.08
    ):
        raise ValueError("请检查 BPM、每拍细分和首拍位置")
    period = 60 / bpm / subdivision
    count = ceil((duration - first - 0.08) / period)
    return [
        (
            first + i * period,
            1.0 if i % (4 * subdivision) == 0 else 0.8 if i % subdivision == 0 else 0.5,
            12 - i % 2,
        )
        for i in range(count)
    ]


class TapTempo:
    def __init__(self):
        self.taps = []

    def tap(self, now):
        if self.taps and now - self.taps[-1] > 1.55:
            self.taps.clear()
        if self.taps and now - self.taps[-1] < 0.18:
            return None
        self.taps = (self.taps + [now])[-9:]
        if len(self.taps) < 4:
            return None
        gaps = np.diff(self.taps)
        typical = np.median(gaps)
        valid = gaps[abs(gaps - typical) <= typical * 0.2]
        if len(valid) < len(gaps) * 0.65:
            return None
        bpm = 60 / valid.mean()
        return round(float(bpm), 2) if 40 <= bpm <= 300 else None
