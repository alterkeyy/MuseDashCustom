"""Repeatable offscreen viewport benchmark. Use --long for a 19m44 conversion."""

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def viewport():
    from musedashcustom.gui import QApplication, Editor

    app = QApplication.instance() or QApplication([])
    w = Editor()
    w.show()
    w.project = SimpleNamespace(duration=1184.0, wave=np.linspace(0, 1, 1800))
    w.charts = {1: [(j * 0.1, 11 + j % 2, "01") for j in range(11840)]}
    w.parts = []
    w.body.setEnabled(True)
    w.pages.setCurrentWidget(w.body)
    w.seek.setMaximum(1184000)
    w.refresh()
    app.processEvents()
    times = []
    for i in range(125):
        w.seek.blockSignals(True)
        w.seek.setValue(758000 + i * 32)
        w.seek.blockSignals(False)
        start = time.perf_counter()
        w.track.grab()
        w.overview.grab()
        times.append((time.perf_counter() - start) * 1000)
    print(
        f"Qt grab median {statistics.median(times[5:]):.3f} ms, p95 {sorted(times[5:])[113]:.3f} ms"
    )
    w.close()


def long_song():
    from musedashcustom.album import Project
    from musedashcustom.audio import ffmpeg, render_preview
    from musedashcustom.demo import synthesize
    from musedashcustom.session import FEATURES, Settings

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        audio = folder / "original.wav"
        synthesize(audio)
        src = folder / "synthetic-long.flac"
        ffmpeg("-stream_loop", -1, "-i", audio, "-t", 1184, "-c:a", "flac", src)
        start = time.perf_counter()
        project = Project(src, folder)
        print(
            f"Read {time.perf_counter() - start:.3f} s, {project.duration:.2f} s, BPM {project.bpm}, onsets {len(project.events)}, sustains {len(project.spans)}"
        )
        cfg = Settings(features=tuple(FEATURES), style="phrases", bpm=project.bpm)
        start = time.perf_counter()
        counts = project.export(folder / "long.mdm", settings=cfg)
        print(f"Export {time.perf_counter() - start:.3f} s, events {counts}")
        cfg = Settings(start=8, end=1160, gain=-1.5, fade=2, preview=1100, length=15)
        with tempfile.TemporaryDirectory() as dest:
            elapsed = []
            for _ in range(2):
                start = time.perf_counter()
                render_preview(folder, Path(dest), cfg, project.duration)
                elapsed.append(time.perf_counter() - start)
            print(f"15s preview average {statistics.mean(elapsed):.3f} s")
        if sys.platform.startswith("linux"):
            import resource

            print(
                "Peak RSS (KiB), excluding subprocesses",
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true")
    if parser.parse_args().long:
        long_song()
    else:
        viewport()
