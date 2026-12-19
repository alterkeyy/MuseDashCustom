"""Immutable per-edit projection of chart times for scrolling and playback."""

from bisect import bisect_left, bisect_right

from .gameplay import RANGES


class Timeline:
    def __init__(self, notes):
        self.lanes = {11: [], 12: []}
        self.ends = {11: set(), 12: set()}
        self.times = []
        self._notes = notes
        active = set()
        for note in notes:
            t, lane, kind = note
            self.times.append(t * 1000)
            row = self.lanes[lane]
            if kind in RANGES:
                if lane in active:
                    self.ends[lane].add(len(row))
                    active.remove(lane)
                else:
                    active.add(lane)
            row.append(note)

    def visible(self, lane, start, end):
        """Include range endpoints even when the hold spans the whole viewport."""
        row = self.lanes[lane]
        first = bisect_left(row, (start,))
        stop = bisect_right(row, (end, 13))
        if first in self.ends[lane]:
            first -= 1
        if stop in self.ends[lane]:
            stop += 1
        return row[first:stop]

    def hit(self, previous_ms, current_ms):
        i = bisect_right(self.times, previous_ms)
        return i < len(self.times) and self.times[i] <= current_ms

    def adjacent(self, ms, direction):
        if direction > 0:
            index = bisect_right(self.times, ms + 0.50001)
        else:
            index = bisect_left(self.times, ms - 0.50001) - 1
        if index < 0 or index >= len(self.times):
            return None
        return round(self.times[index]), self._notes[index][1]
