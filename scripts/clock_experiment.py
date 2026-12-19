"""Compare placement against exact input timestamps, using two charts in one MDM.

Pass a long synthetic MDM such as a 1,184 second benchmark fixture. Audio stays
in a temporary directory. Notes are evenly spaced and independent of analysis.
"""

import argparse
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from statistics import mean

from check_upstream import probe

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def experiment(upstream, album, bpm):
    from musedashcustom.album import validate
    from musedashcustom.chart import bms
    from musedashcustom.timing import BeatGrid, PlaybackClock

    validate(album)
    # Use the new writer for both maps, requesting exactly the old slot positions
    # on level 1; neither reference timestamp array is inferred from the output.
    targets = [i / 8 for i in range(1, 1184 * 8)]
    grid = BeatGrid(bpm)
    clock = PlaybackClock(grid)
    original = clock.times([round(grid.position(t)) for t in targets]).tolist()
    with tempfile.TemporaryDirectory() as directory:
        test = Path(directory) / "clock.mdm"
        with zipfile.ZipFile(album) as z, zipfile.ZipFile(test, "w") as dest:
            for name in ("cover.png", "music.ogg", "demo.ogg"):
                dest.writestr(name, z.read(name))
            info = dict(
                name="Clock",
                author="Studio",
                levelDesigner="MuseDashCustom",
                scene="scene_01",
                bpm=str(bpm),
                difficulty1="3",
                difficulty2="6",
            )
            dest.writestr("info.json", json.dumps(info))
            for level, values in enumerate((original, targets), 1):
                text = bms(info, [(t, 11, "01") for t in values], level)
                dest.writestr(f"map{level}.bms", text)
        _, result = next(probe(upstream, [test]))
        metrics = []
        for level in ("1", "2"):
            notes = result[level]["notes"]
            music = next(x["Time"] for x in notes if x["Code"] == "10")
            points = [n["Time"] - music for n in notes if n["Code"] == "01"]
            if len(points) != len(targets):
                raise ValueError("Notes dropped")
            errors = [abs(actual - t) * 1000 for actual, t in zip(points, targets)]
            metrics.append(max(errors))
            print(
                f"level {level} · {len(errors)} taps · mean={mean(errors):.4f} ms · max={max(errors):.4f} ms"
            )
        if metrics[1] > metrics[0] + 0.001:
            raise ValueError("Calibration regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("album", type=Path)
    parser.add_argument("--bpm", type=float, default=191.4)
    args = parser.parse_args()
    experiment(args.upstream, args.album, args.bpm)
