"""Additional native import checks. Uses only mdc's built-in Orbit fixture."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import zipfile

# File extension, video (png means attached artwork), audio, sample rate, channels.
CASES = (
    ("mp4", "libx264", "aac", 48000, 2),
    ("webm", "libvpx", "libopus", 48000, 2),
    ("mkv", "mpeg4", "flac", 44100, 2),
    ("mov", "mpeg4", "pcm_s24le", 96000, 2),
    ("ts", "mpeg2video", "mp2", 48000, 2),
    ("flv", "flv", "libmp3lame", 44100, 2),
    ("m4a", None, "alac", 48000, 2),
    ("ac3", None, "ac3", 48000, 6),
    ("wma", None, "wmav2", 44100, 2),
    ("aac", None, "aac", 48000, 1),
    ("wav", None, "adpcm_ima_wav", 8000, 1),
    ("wav", None, "pcm_s24le", 192000, 2),
    ("mp3", "png", "libmp3lame", 44100, 2),
    ("m4a", "png", "aac", 44100, 2),
)


def run(binary, *args):
    return json.loads(
        subprocess.check_output(
            [binary, *args, "--json"], stdin=subprocess.DEVNULL, timeout=180
        )
    )


def ffmpeg(*args, data=None):
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            *args,
        ],
        input=data,
        stdout=subprocess.PIPE,
        check=True,
        timeout=90,
    )
    return result.stdout


def pixels(png):
    return ffmpeg(
        "-f",
        "image2pipe",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
        data=png,
    )


def exercise(binary, folder, case):
    ext, video, audio, rate, channels = case
    media = folder / ("中文 # 样本." + ext)
    dest = folder / "输出.mdm"
    args = ["-i", folder.parent / "music.ogg"]
    if video == "png":
        args += [
            "-i",
            folder.parent / "cover.png",
            "-map",
            "0:a:0",
            "-map",
            "1:v:0",
            "-c:v",
            "copy",
            "-disposition:v:0",
            "attached_pic",
        ]
    elif video:
        args += [
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=128x96:r=25:d=16",
            "-map",
            "1:v:0",
            "-map",
            "0:a:0",
            "-c:v",
            video,
            "-pix_fmt",
            "yuv420p",
            "-threads:v",
            "1",
        ]
    ffmpeg(
        *args, "-ar", str(rate), "-ac", str(channels), "-c:a", audio, "-t", "16", media
    )
    probe = run(binary, "probe", media)
    if len(probe["tracks"]) != 1 or (probe["cover"] is not None) != (video == "png"):
        raise ValueError("未正确区分画面、封面与音轨")
    flags = ["--embedded-cover"] if video == "png" else []
    run(
        binary,
        "generate",
        media,
        *flags,
        "--extract",
        "2.5",
        "10",
        "--features",
        "all",
        "-o",
        dest,
    )
    check = run(binary, "check", dest, "--deep")
    if check["sha256"] != hashlib.sha256(dest.read_bytes()).hexdigest():
        raise ValueError("文件校验值不同")
    if abs(check["duration_seconds"] - 10) > 0.06:
        raise ValueError("实际截取时长不符")
    counts = [check["charts"][str(i)]["objects"] for i in (1, 2, 3)]
    if min(counts) < 1:
        raise ValueError("档位为空")
    if video == "png":
        with zipfile.ZipFile(dest) as z:
            expected = pixels((folder.parent / "cover.png").read_bytes())
            if (
                len(expected) != 512 * 512 * 3
                or pixels(z.read("cover.png")) != expected
            ):
                raise ValueError("封面像素不一致")
    return {"duration": check["duration_seconds"], "counts": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument(
        "--formats", choices=sorted({row[0] for row in CASES}), nargs="+"
    )
    options = parser.parse_args()
    binary = options.binary.resolve(strict=True)
    failed = 0
    with TemporaryDirectory(prefix="studio-inputs-") as tmp:
        root = Path(tmp)
        source = root / "Orbit.mdc"
        run(binary, "demo", "-o", source)
        with zipfile.ZipFile(source) as z:
            for name in ("cover.png", "music.ogg"):
                (root / name).write_bytes(z.read(name))
        for case in CASES:
            if options.formats and case[0] not in options.formats:
                continue
            try:
                with TemporaryDirectory(dir=root) as work:
                    result = exercise(binary, Path(work), case)
            except (
                OSError,
                ValueError,
                KeyError,
                subprocess.SubprocessError,
                zipfile.BadZipFile,
            ) as exc:
                failed += 1
                result = {"error": str(exc)}
            print(json.dumps({"input": case, **result}, ensure_ascii=False), flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
