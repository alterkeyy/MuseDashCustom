"""Build synthetic MDC fixtures for native timing, IPC and WebKit tests."""

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from musedashcustom.demo import synthesize


def dense_project(source: Path, dest: Path):
    """Replace the generated project charts with 10k gestures per level."""
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(dest, "x") as out:
        for key in ("cover.png", "music.ogg"):
            out.writestr(key, src.read(key))
        project = json.loads(src.read("project.json"))
        project["settings"].update(
            title="Large fixture", bpm=120, pulse=0, variable=False
        )
        notes = [[i / 10, 11 + i % 2, "01"] for i in range(10000)]
        project["charts"] = {str(i): notes for i in (1, 2, 3)}
        out.writestr(
            "project.json", json.dumps(project), compress_type=zipfile.ZIP_DEFLATED
        )


def generate(binary: Path, dest: Path):
    # Never replace a user's project or reuse fixtures from a different build.
    dest.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=dest) as scratch:
        work = Path(scratch)
        synthesize(work / "orbit.wav")
        for seconds, name, flags in [
            (180, "180", ["--variable"]),
            (1020, "oversize", ["--bpm", "240", "--pulse", "1"]),
        ]:
            path = work / f"{seconds}.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-stream_loop",
                    "-1",
                    "-i",
                    work / "orbit.wav",
                    "-t",
                    str(seconds),
                    "-ar",
                    "44100",
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    path,
                ],
                check=True,
                timeout=180,
            )
            subprocess.run(
                [binary, "generate", path, *flags, "-o", dest / f"{name}.mdc"],
                check=True,
                timeout=900,
            )
        dense_project(dest / "oversize.mdc", dest / "large.mdc")
    subprocess.run(
        [
            binary,
            "generate",
            dest / "large.mdc",
            "--difficulty",
            "3",
            "-o",
            dest / "master.mdm",
        ],
        check=True,
        timeout=300,
    )
    subprocess.run(
        [binary, "check", dest / "large.mdc", "--json"], check=True, timeout=300
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True, help="compiled mdc CLI")
    parser.add_argument("--output", type=Path, required=True, help="new test directory")
    args = parser.parse_args()
    generate(args.binary.resolve(strict=True), args.output.resolve())
