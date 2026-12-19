"""Check the automatic arranger’s own cooldowns before BMS quantization."""

from collections import Counter
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from musedashcustom.chart import arrange
from musedashcustom.gameplay import groups
from musedashcustom.session import FEATURES


def main():
    stats = Counter()
    examples = {}
    for seed in range(2000):
        rng = Random(seed)
        bpm = rng.randint(70, 188)
        beat = 60 / bpm
        t = 0
        events = []
        while t < 120:
            t += beat * rng.choice(
                (0.25, 0.33, 0.5, 0.5, 0.66, 0.75, 1.0, 1.0, 1.5, 2.0)
            )
            events.append((t, rng.uniform(0.01, 2), rng.choice((11, 12))))
        spans = [
            (v, v + rng.uniform(0.6, 4)) for v in sorted(rng.sample(range(2, 117), 17))
        ]
        selected = arrange(
            events,
            120,
            3,
            density=rng.randrange(40, 181),
            style="phrases",
            features=tuple(FEATURES),
            spans=spans,
            bpm=bpm,
        )
        objects = sorted(groups(selected))
        stats["charts"] += 1
        stats["objects"] += len(objects)
        for i, (t, lane, c) in enumerate(selected):
            if c not in ("0H", "0E", "0G", "0F"):
                continue
            prev = t - selected[i - 1][0] if i > 0 else 1.0
            nxt = selected[i + 1][0] - t if i + 1 < len(selected) else 120.0 - t
            if c == "0E" and lane == 11:
                nxt = selected[i + 2][0] - t if i + 2 < len(selected) else 120.0 - t
            if c == "0E" and lane == 12:
                continue
            stats[c] += 1
            window = {"0H": 0.42, "0E": 0.21, "0G": 0.1, "0F": 0.1}[c]
            if min(prev, nxt) < window - 1e-8:
                stats[c + "_tight"] += 1
                if c not in examples:
                    examples[c] = seed, selected[i - 2 : i + 3]
    print(stats)
    print(examples)
    return int(bool(examples))


if __name__ == "__main__":
    raise SystemExit(main())
