"""Estimate timing bias against known attacks across tempos and timbres."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from musedashcustom.audio import analyze, RATE
import numpy as np


def sample(bpm, mode):
    rng = np.random.default_rng(173227)
    audio = np.zeros(RATE * 30, dtype=np.float32)
    targets = np.arange(0.573, 29.7, 60 / bpm)
    t = np.arange(int(RATE * 0.25)) / RATE
    for i, at in enumerate(targets):
        start = round(at * RATE)
        f = 60 if mode == "bass" else [440, 330, 220, 660][i % 4]
        note = np.sin(2 * np.pi * f * t)
        if mode == "soft":
            note *= np.minimum(t / 0.032, 1)
        elif mode == "noise":
            note = rng.normal(size=len(t)) * 0.2
        elif mode == "click":
            note = np.where(t < 0.002, 0.6, 0)
        elif mode == "chord":
            note += np.sin(2 * np.pi * f * 1.5 * t) + 0.7 * np.cos(
                2 * np.pi * f * 2 * t
            )
        audio[start : start + len(t)] += note * np.exp(
            -t * (60 if mode == "noise" else 13)
        )
    if mode == "mixed":
        audio += 0.07 * np.sin(
            np.arange(len(audio)) * 2 * np.pi * 155 / RATE
        ) + 0.003 * rng.normal(size=len(audio))
    return audio, targets


def metrics(analyzer=analyze):
    for mode in ("click", "bass", "note", "soft", "noise", "chord", "mixed"):
        errors = []
        eventcounts = []
        tempos = []
        for bpm in (77, 95, 120, 137.5, 160, 178):
            pcm, targets = sample(bpm, mode)
            try:
                speed, events = analyzer(pcm)
            except ValueError:
                print("fail", mode, bpm)
                continue
            times = np.array([t for t, _, _ in events])
            eventcounts.append(len(times) - len(targets))
            tempos.append(speed)
            errors.extend(
                [1000 * (times[np.argmin(abs(times - x))] - x) for x in targets]
            )
        print(
            mode,
            "median %.2f; abs p95 %.2f; meanAbs %.2f;"
            % (
                np.median(errors),
                np.percentile(np.abs(errors), 95),
                np.mean(np.abs(errors)),
            ),
            "extras",
            eventcounts,
            "BPM",
            tempos,
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--native", type=Path, help="Rust measure_onsets example binary"
    )
    native = parser.parse_args().native
    if native:

        def run_native(pcm):
            result = subprocess.run(
                [native.resolve()],
                input=pcm.astype("<f4", copy=False).tobytes(),
                stdout=subprocess.PIPE,
                check=True,
                timeout=60,
            )
            return json.loads(result.stdout)

        metrics(run_native)
    else:
        metrics()
