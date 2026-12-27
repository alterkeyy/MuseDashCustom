"""Offline, generated-media round trips; never scans a personal music library."""

import argparse
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.media_extra import ffmpeg, run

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


def event_counts(sheets):
    """Count non-empty BMS slots on both lanes, including hold endpoints."""
    if set(sheets) != {"map1.bms", "map2.bms", "map3.bms"}:
        raise ValueError("预期导出简单、困难和大师三档")
    counts = {}
    for level in (1, 2, 3):
        count = 0
        for row in sheets[f"map{level}.bms"]:
            if row[4:6] in (b"15", b"03"):  # Music start and tempo changes.
                continue
            match = re.fullmatch(rb"#[0-9]{3}(?:11|12):((?:[A-Z0-9]{2})+)", row)
            if not match:
                raise ValueError(f"难度 {level} 出现无效的 BMS 数据行")
            data = match[1]
            count += sum(data[i : i + 2] != b"00" for i in range(0, len(data), 2))
        if not count:
            raise ValueError(f"难度 {level} 为空")
        counts[level] = count
    return counts


def legacy_counts(root, album):
    # Only execute the explicitly selected checkout. No fallback to installed
    # packages, local imports or PYTHONPATH. Do not write to the old source.
    package = root / "musedashcustom"
    if not all((package / f).is_file() for f in ("__init__.py", "album.py")):
        raise ValueError("请指定含 musedashcustom/album.py 的旧版源码根目录")
    script = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from musedashcustom.album import validate
print(json.dumps(validate(Path(sys.argv[2]))))
"""
    output = subprocess.check_output(
        [sys.executable, "-I", "-B", "-c", script, root, album],
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    return {int(i): count for i, count in json.loads(output).items()}


def native_roundtrip(cli, folder, src, flags, legacy_root=None):
    saved, first, second = (folder / name for name in ("a.mdc", "a.mdm", "b.mdm"))
    run(cli, "generate", src, "-o", saved, "--features", "all", *flags)
    current = run(cli, "check", saved)
    result = run(cli, "generate", saved, "-o", first)
    repeated = run(cli, "generate", first, "-o", second)
    checked = run(cli, "check", second, "--deep")
    if not checked["ok"]:
        raise ValueError("二次导出的单曲未通过深检")
    sheets = rows(second)
    if rows(first) != sheets:
        raise ValueError("二次导出的 BMS 数据行不一致")
    counts = event_counts(sheets)
    for report in (result, repeated, checked):
        if counts != {int(i): data["events"] for i, data in report["charts"].items()}:
            raise ValueError("导出或深检的事件数与 BMS 数据行不一致")
    if legacy_root is not None and counts != legacy_counts(legacy_root, second):
        raise ValueError("旧版读取的事件数与 BMS 数据行不一致")
    return dict(
        bpm=result["bpm"], seconds=round(current["duration_seconds"], 3), counts=counts
    )


def scenario(original, folder, fmt_index, profile_index, native, legacy_root=None):
    ext, rate = FORMATS[fmt_index]
    profile, flt = PROFILES[profile_index]
    src = folder / ("中文 稳定性." + ext)
    channels = 2 if profile == "phase" or (fmt_index + profile_index) % 2 else 1
    ffmpeg(
        "-i",
        original,
        "-af",
        flt,
        "-ar",
        str(rate),
        "-ac",
        str(channels),
        "-t",
        "22",
        src,
    )
    options = dict(
        title="自测 · " + profile,
        author="Local",
        style=STYLES[(fmt_index + profile_index) % len(STYLES)],
        scene=f"scene_0{(fmt_index + profile_index) % 5 + 1}",
        offset=(-45, 0, 17, 56)[fmt_index % 4],
        density=(60, 90, 110, 140)[fmt_index % 4],
        start=0.35 if fmt_index % 2 else 0,
        end=18 if profile_index % 2 else 0,
        fade=0.25 if fmt_index % 2 else 0,
    )
    flags = [
        item for key, value in options.items() for item in ("--" + key, str(value))
    ]
    if profile_index % 2 == 0:
        flags.append("--variable")
    return native_roundtrip(native, folder, src, flags, legacy_root)


def main():
    from examples.orbit import synthesize

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="all 48 combinations")
    parser.add_argument("--formats", nargs="+", choices=[x[0] for x in FORMATS])
    parser.add_argument("--profiles", nargs="+", choices=[x[0] for x in PROFILES])
    parser.add_argument(
        "--native", type=Path, required=True, help="path to the compiled Rust mdc CLI"
    )
    parser.add_argument(
        "--legacy-root",
        type=Path,
        help="可选。使用指定可信旧版源码中的 validate 追加对照",
    )
    args = parser.parse_args()
    native = args.native.resolve(strict=True)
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
                        report.update(
                            scenario(
                                original, Path(scratch), i, j, native, args.legacy_root
                            )
                        )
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
