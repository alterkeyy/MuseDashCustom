"""Measure tempo estimation on independently generated, annotated rhythm patterns."""

import argparse
import math
from itertools import groupby
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from musedashcustom.audio import RATE, analyze
from scripts.measure_onsets import analysis_args

STYLES = (
    "quarter",
    "eighth",
    "swing",
    "syncopated",
    "rock",
    "rests",
    "backbeat",
    "triple",
)
TEMPOS = (73, 83.5, 95, 108, 120, 131, 147.5, 153, 160, 168, 175, 184)
HOLDOUT = (75, 81, 87.25, 92, 103, 111, 118, 126.5, 139, 150, 163, 173, 181)


def song(style, bpm, seed, beats=56):
    """Use only oscillators and seeded noise. No recorded music is needed."""
    rng = np.random.default_rng(seed)
    period = 60 / bpm
    start = rng.uniform(0.15, 0.8)
    audio = np.zeros(math.ceil((start + beats * period + 0.4) * RATE), dtype=np.float32)
    t = np.arange(int(RATE * 0.24)) / RATE
    kick = np.sin(2 * np.pi * (55 * t + 1.8 * (1 - np.exp(-53 * t)))) * np.exp(-20 * t)
    hiss = rng.normal(size=len(t))
    snare = (0.4 * hiss + 0.6 * np.sin(2 * np.pi * 162 * t)) * np.exp(-22 * t)
    hat = np.diff(hiss, prepend=0) * np.exp(-75 * t) * 0.26

    def place(when, clip, level):
        offset = round((when + rng.normal(0, 0.0015)) * RATE)
        audio[offset : offset + len(clip)] += level * clip[: len(audio) - offset]

    for i in range(beats):
        if style == "rests" and i % 16 in (0, 1, 2, 10, 11):
            continue
        beat = start + period * i
        strength = rng.uniform(0.79, 1.1)
        if style == "triple":
            place(beat, kick, strength if i % 3 == 0 else strength * 0.68)
            place(beat + period / 3, hat, 0.32)
            place(beat + 2 * period / 3, hat, 0.26)
        elif style in ("rock", "backbeat"):
            place(beat, snare if i % 2 else kick, strength)
            place(beat + period * 0.5, hat, 0.65)
            if style == "rock" and i % 8 in (2, 6):
                place(beat + period * 0.75, kick, 0.5)
        else:
            if style == "syncopated" and i % 4 == 2:
                place(beat - period * 0.25, kick, strength * 0.94)
            else:
                place(beat, kick, strength)
            if style != "quarter":
                off = 2 / 3 if style == "swing" else 0.5
                place(beat + period * off, hat, 0.64)
            if i % 4 in (1, 3):
                place(beat, snare, 0.5)
        pitch = (220, 330, 247, 440, 392, 294)[rng.integers(0, 6)]
        melody = np.sin(2 * np.pi * pitch * t) * np.exp(-10 * t)
        if i % 4 != 3:
            place(beat, melody, 0.32)
    if seed % 2:
        delay = round(0.083 * RATE)
        audio[delay:] += 0.13 * audio[:-delay]
        audio += rng.normal(scale=0.0015, size=len(audio))
    return audio / np.max(np.abs(audio))


def measure(seed, tempos=TEMPOS, analyzer=analyze):
    total = 0
    right = 0
    for style in STYLES:
        misses = []
        for bpm in tempos:
            total += 1
            estimate, _ = analyzer(song(style, bpm, seed))
            if abs(estimate - bpm) / bpm <= 0.02:
                right += 1
            else:
                misses.append(f"{bpm:g}→{estimate:g}")
        print(
            style,
            len(tempos) - len(misses),
            "/",
            len(tempos),
            " ".join(misses),
            flush=True,
        )
    print("Within 2%", right, "/", total)


def randomized_cases(seed):
    rng = np.random.default_rng(seed)
    for style in STYLES:
        for _ in range(32):
            bpm = round(float(rng.uniform(70, 187.5)), 2)
            sound_seed = int(rng.integers(10**8))
            yield style, bpm, sound_seed, int(rng.integers(22, 89))


def randomized(seed, analyzer=analyze):
    total = 0
    for style, cases in groupby(randomized_cases(seed), key=lambda case: case[0]):
        misses = []
        for _, bpm, sound_seed, beats in cases:
            estimated, _ = analyzer(song(style, bpm, sound_seed, beats=beats))
            if abs(estimated / bpm - 1) > 0.02:
                misses.append((bpm, estimated))
        total += len(misses)
        print(style, "misses", misses)
    print("Within 2%", 32 * len(STYLES) - total, "/", 32 * len(STYLES))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--holdout", action="store_true", help="Additional tempos and timbres"
    )
    parser.add_argument(
        "--randomized", action="store_true", help="32 tempos and lengths per style"
    )
    args, analyzer = analysis_args(parser)
    if args.randomized:
        randomized(args.seed, analyzer)
    elif args.holdout:
        measure(
            args.seed,
            HOLDOUT,
            analyzer,
        )
    else:
        measure(args.seed, analyzer=analyzer)
