"""End-to-end acceptance on a generated library of full-length songs.

Default to eight representative files. --all sweeps every tempo/style pair,
without retaining audio or loading any files from the user's music library.
"""

import argparse
import json
import sys
import tempfile
import time
import wave
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.rhythm_lab import STYLES, TEMPOS, song
from scripts.media_matrix import FORMATS, descriptor_count, rows
from musedashcustom.audio import RATE, ffmpeg
from musedashcustom.album import Project
from musedashcustom.inspection import inspect_album
from musedashcustom.session import Settings, FEATURES, save_session


def run_case(folder, style, bpm, seed, beats, codec):
    ext, rate = codec
    pcm = song(style, bpm, seed, beats=beats)
    reference = folder / "reference.wav"
    with wave.open(str(reference), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes((pcm * 29000).astype("<i2").tobytes())
    del pcm
    source = folder / f"试听曲目-{seed}.{ext}"
    ffmpeg("-i", reference, "-ar", rate, "-ac", 1 + seed % 2, source)
    project = Project(source, folder)
    cfg = Settings(
        title="Catalog",
        author="Studio",
        scene=f"scene_0{1 + seed % 5}",
        features=tuple(FEATURES),
        style="phrases",
        bpm=project.bpm,
        variable=bool(seed % 2),
        density=(80, 100, 135)[seed % 3],
        start=0.05,
        fade=0.25,
    )
    charts = {i: project.compose(cfg, i) for i in cfg.levels}
    portable = folder / "edit.mdc"
    save_session(portable, project, cfg, charts)
    work = folder / "work"
    work.mkdir()
    restored = Project(portable, work)
    if restored.saved != charts:
        raise ValueError("Session events changed")
    first = folder / "first.mdm"
    counts = restored.export(first, settings=restored.settings, charts=restored.saved)
    full = inspect_album(first, True)
    delta = abs(full["duration_seconds"] - (project.duration - cfg.start))
    if delta > 0.05:
        raise ValueError(f"Audio duration changed {delta:.3f} s")
    other = folder / "other"
    other.mkdir()
    imported = Project(first, other)
    second = folder / "second.mdm"
    again = imported.export(second, settings=imported.settings, charts=imported.saved)
    if counts != again or rows(first) != rows(second):
        raise ValueError("Chart timing or objects changed during round trip")
    return dict(
        estimate=project.bpm,
        tempo_ok=abs(project.bpm / bpm - 1) <= 0.02,
        seconds=round(project.duration, 3),
        duration_error_ms=round(delta * 1000, 2),
        counts=counts,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--beats", type=int, default=384, choices=(64, 192, 384, 512))
    parser.add_argument(
        "--only", type=int, nargs="+", help="one or more case numbers (1–96)"
    )
    parser.add_argument(
        "--require-tempo",
        action="store_true",
        help="Also fail when estimated tempo deviates by more than 2 percent",
    )
    args = parser.parse_args()
    if args.only and not set(args.only) <= set(range(1, 1 + len(TEMPOS) * len(STYLES))):
        parser.error("case outside catalog")
    errors = 0
    for j, tempo in enumerate(TEMPOS):
        for i, style in enumerate(STYLES):
            case = j * len(STYLES) + i + 1
            if args.only and case not in args.only:
                continue
            if not args.only and not args.all and j != i:
                continue
            fmt = FORMATS[(i + 2 * j) % len(FORMATS)]
            seed = 67011 + case + j * 17
            start = time.perf_counter()
            result = dict(
                case=case,
                style=style,
                bpm=tempo,
                format=fmt[0],
                seed=seed,
                beats=args.beats,
            )
            with tempfile.TemporaryDirectory() as folder:
                try:
                    result.update(
                        run_case(Path(folder), style, tempo, seed, args.beats, fmt)
                    )
                except Exception as exc:
                    result["failure"] = str(exc).replace(folder, "<tmp>")[:250]
                    errors += 1
            if args.require_tempo and result.get("tempo_ok") is False:
                errors += 1
            result["elapsed"] = round(time.perf_counter() - start, 2)
            result["fds"] = descriptor_count()
            print(json.dumps(result, ensure_ascii=False), flush=True)
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
