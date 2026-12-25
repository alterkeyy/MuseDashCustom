"""Offline, generated-media round trips; never scans a personal music library."""

import argparse
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

FORMATS = (
    ("wav", 22050),
    ("flac", 96000),
    ("mp3", 44100),
    ("m4a", 48000),
    ("ogg", 44100),
    ("opus", 48000),
    ("aiff", 32000),
    ("webm", 48000),
)
PROFILES = (
    ("plain", "anull"),
    ("quiet", "volume=-38dB"),
    ("lead", "adelay=3000:all=1"),
    ("reverse", "areverse"),
    ("phase", "pan=stereo|c0=c0|c1=-1*c0"),
    ("faster", "atempo=1.3"),
)
STYLES = ("balanced", "phrases", "mirror", "alternate", "bass", "treble")


def descriptor_count():
    folder = Path("/proc/self/fd")
    return len(list(folder.iterdir())) if folder.is_dir() else None


def rows(path):
    with zipfile.ZipFile(path) as z:
        return {
            name: [
                ln
                for ln in z.read(name).splitlines()
                if ln[:1] == b"#" and ln[1:2].isdigit()
            ]
            for name in z.namelist()
            if name.endswith(".bms")
        }


def native_roundtrip(cli, folder, src, cfg):
    from musedashcustom.album import validate

    def run(*args):
        result = subprocess.run(
            [cli, *args, "--json"],
            capture_output=True,
            timeout=120,
            encoding="utf-8",
        )
        if result.returncode:
            raise ValueError(result.stderr.strip())
        return json.loads(result.stdout)

    saved, first, second = (folder / name for name in ("a.mdc", "a.mdm", "b.mdm"))
    flags = []
    for key in (
        "title",
        "author",
        "style",
        "scene",
        "offset",
        "density",
        "start",
        "end",
        "fade",
    ):
        flags.extend(["--" + key, str(getattr(cfg, key))])
    if cfg.variable:
        flags.append("--variable")
    run("generate", src, "-o", saved, "--features", "all", *flags)
    current = run("check", saved)
    result = run("generate", saved, "-o", first)
    counts = {int(i): data["events"] for i, data in result["charts"].items()}
    run("generate", first, "-o", second)
    run("check", second, "--deep")
    if counts != validate(second) or rows(first) != rows(second):
        raise ValueError("Rust 与旧版读取结果或二次导出的 BMS 数据行不一致")
    return dict(
        bpm=result["bpm"], seconds=round(current["duration_seconds"], 3), counts=counts
    )


def scenario(original, folder, fmt_index, profile_index, native=None):
    from musedashcustom.audio import ffmpeg
    from musedashcustom.album import Project, validate
    from musedashcustom.session import Settings, FEATURES, save_session

    ext, rate = FORMATS[fmt_index]
    profile, flt = PROFILES[profile_index]
    src = folder / ("中文 稳定性." + ext)
    channels = 2 if profile == "phase" or (fmt_index + profile_index) % 2 else 1
    ffmpeg("-i", original, "-af", flt, "-ar", rate, "-ac", channels, "-t", 22, src)
    item = None if native else Project(src, folder)
    cfg = Settings(
        title="自测 · " + profile,
        author="Local",
        style=STYLES[(fmt_index + profile_index) % len(STYLES)],
        scene=f"scene_0{(fmt_index + profile_index) % 5 + 1}",
        bpm=item.bpm if item else 120,
        offset=(-45, 0, 17, 56)[fmt_index % 4],
        features=tuple(FEATURES),
        density=(60, 90, 110, 140)[fmt_index % 4],
        variable=profile_index % 2 == 0,
        start=0.35 if fmt_index % 2 else 0,
        end=18 if profile_index % 2 else 0,
        fade=0.25 if fmt_index % 2 else 0,
    )
    if native:
        return native_roundtrip(native, folder, src, cfg)
    charts = {i: item.compose(cfg, i) for i in cfg.levels}
    saved = folder / "a.mdc"
    save_session(saved, item, cfg, charts)
    work = folder / "session"
    work.mkdir()
    p = Project(saved, work)
    if p.saved != charts:
        raise ValueError("工程保存发生变化")
    first = folder / "a.mdm"
    counts = p.export(first, settings=p.settings, charts=p.saved)
    reopened = folder / "album"
    reopened.mkdir()
    album = Project(first, reopened)
    second = folder / "b.mdm"
    album.export(second, settings=album.settings, charts=album.saved)
    if counts != validate(second) or rows(first) != rows(second):
        raise ValueError("回读导出的 BMS 数据行不一致")
    return dict(bpm=item.bpm, seconds=round(item.duration, 3), counts=counts)


def main():
    from musedashcustom.demo import synthesize

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="all 48 combinations")
    parser.add_argument("--formats", nargs="+", choices=[x[0] for x in FORMATS])
    parser.add_argument("--profiles", nargs="+", choices=[x[0] for x in PROFILES])
    parser.add_argument("--native", type=Path, help="path to the compiled Rust mdc CLI")
    args = parser.parse_args()
    native = args.native.resolve(strict=True) if args.native else None
    profiles = args.profiles or (
        [key for key, _ in PROFILES] if args.full else ["plain"]
    )
    failures = 0
    with TemporaryDirectory() as tmp:
        original = Path(tmp) / "base.wav"
        synthesize(original)
        for j, (key, _) in enumerate(PROFILES):
            if key not in profiles:
                continue
            for i, (ext, _) in enumerate(FORMATS):
                if args.formats and ext not in args.formats:
                    continue
                report = dict(profile=key, format=ext)
                start = time.monotonic()
                with TemporaryDirectory(dir=tmp) as scratch:
                    try:
                        report.update(scenario(original, Path(scratch), i, j, native))
                    except Exception as exc:
                        failures += 1
                        report.update(
                            error=type(exc).__name__,
                            reason=str(exc)[:240].replace(tmp, "<tmp>"),
                        )
                report.update(
                    elapsed=round(time.monotonic() - start, 3), fds=descriptor_count()
                )
                print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
