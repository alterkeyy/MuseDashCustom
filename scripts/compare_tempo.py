"""Compare tempo-only changes without tolerating any side effects on note candidates."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.measure_onsets import native_analyzer
from scripts.rhythm_lab import HOLDOUT, STYLES, TEMPOS, randomized_cases, song


def fixed_cases():
    for style in STYLES:
        for bpm in (*TEMPOS, *HOLDOUT):
            yield style, bpm, 42, 56


def compare(cases, reference, candidate):
    count = old_hits = new_hits = changed = regressions = 0
    for case in cases:
        bpm = case[1]
        pcm = song(*case)
        old, expected = reference(pcm)
        new, events = candidate(pcm)
        if events != expected:
            raise ValueError(f"Onsets, strengths or lanes changed for {case}")
        before = abs(old / bpm - 1) <= 0.02
        after = abs(new / bpm - 1) <= 0.02
        count += 1
        old_hits += before
        new_hits += after
        changed += old != new
        regressions += before and not after
        if not after or old != new:
            print(json.dumps({"case": case, "before": old, "after": new}), flush=True)
    return {
        "count": count,
        "before": old_hits,
        "after": new_hits,
        "changed": changed,
        "regressions": regressions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--seeds", nargs="+", type=int, default=[42])
    args = parser.parse_args()
    old = native_analyzer(args.reference)
    new = native_analyzer(args.candidate)
    sources = {
        "fixed": fixed_cases(),
        **{str(seed): randomized_cases(seed) for seed in args.seeds},
    }
    regressions = 0
    for name, cases in sources.items():
        row = compare(cases, old, new)
        print(json.dumps({"suite": name, **row}), flush=True)
        regressions += row["regressions"]
    return int(regressions > 0)


if __name__ == "__main__":
    raise SystemExit(main())
