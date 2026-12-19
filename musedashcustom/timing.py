"""Convert between the BMS slot grid and elapsed music time."""

from bisect import bisect_right
from math import ceil

SLOTS = 192


class BeatGrid:
    def __init__(self, bpm, changes=()):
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
        result[int(key)] = BeatGrid(value.get("bpm"), value["changes"])
    return result
