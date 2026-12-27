"""Estimate timing bias against known attacks across tempos and timbres."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

# Mono f32 input of src-tauri/examples/measure_onsets.rs (dsp::RATE).
RATE = 11_025
EXAMPLE = Path(
    os.environ.get(
        "MDC_MEASURE_ONSETS",
        Path(__file__).resolve().parents[1]
        / "src-tauri/target/release/examples"
        / ("measure_onsets.exe" if sys.platform == "win32" else "measure_onsets"),
    )
)
BUILD = "cargo build --manifest-path src-tauri/Cargo.toml --release --locked --no-default-features --example measure_onsets"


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


def metrics(analyzer):
    for mode in ("click", "bass", "note", "soft", "noise", "chord", "mixed"):
        errors = []
        eventcounts = []
        tempos = []
        for bpm in (77, 95, 120, 137.5, 160, 178):
            pcm, targets = sample(bpm, mode)
            speed, events = analyzer(pcm)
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


def native_analyzer(binary: Path, reference: Path | None = None):
    """Compare all reported event times, strengths and lanes, including BPM."""
    binary = binary.resolve(strict=True)
    reference = reference.resolve(strict=True) if reference else None

    def invoke(program, payload):
        result = subprocess.run(
            [program], input=payload, capture_output=True, check=True, timeout=60
        )
        return json.loads(result.stdout)

    def run(pcm):
        payload = pcm.astype("<f4", copy=False).tobytes()
        current = invoke(binary, payload)
        if reference:
            previous = invoke(reference, payload)
            if previous != current:
                old_bpm, old = previous
                bpm, new = current
                index = next(
                    (i for i, (a, b) in enumerate(zip(old, new)) if a != b),
                    min(len(old), len(new)),
                )
                raise AssertionError(
                    f"Native analysis differs at {len(pcm)} samples. "
                    f"BPM {old_bpm} -> {bpm}, {len(old)} -> {len(new)} events, "
                    f"first differing row {index}: {old[index : index + 1]} -> {new[index : index + 1]}"
                )
        return current

    return run


def analysis_args(parser):
    parser.add_argument(
        "--native",
        type=Path,
        default=EXAMPLE,
        help="Rust measure_onsets example binary",
    )
    parser.add_argument(
        "--compare",
        type=Path,
        help="require identical output from this reference binary",
    )
    args = parser.parse_args()
    if not args.native.is_file():
        parser.error(f"找不到 {args.native}，请先运行 {BUILD}")
    if args.compare and not args.compare.is_file():
        parser.error(f"找不到对照程序 {args.compare}")
    return args, native_analyzer(args.native, args.compare)


if __name__ == "__main__":
    _, analyzer = analysis_args(argparse.ArgumentParser(description=__doc__))
    metrics(analyzer)
