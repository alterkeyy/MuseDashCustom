import argparse
import sys
import tempfile
from pathlib import Path

from .album import Project, validate


def main(argv=None):
    parser = argparse.ArgumentParser(description="MuseDashCustom · 本地制谱")
    modes = parser.add_subparsers(dest="mode")
    modes.add_parser("gui")
    modes.add_parser("check").add_argument("file", type=Path)
    for mode in ("generate", "batch"):
        p = modes.add_parser(mode)
        p.add_argument("source", type=Path)
        p.add_argument("-o", "--output", type=Path, help="输出目录")
        p.add_argument("--author", default="")
        if mode == "generate":
            p.add_argument("--title", default="")
        p.add_argument("--cover", type=Path)
        p.add_argument("--bpm", type=float)
        p.add_argument("--offset", type=int, default=0, help="毫秒，正数延后音符")
        p.add_argument(
            "--scene", choices=[f"scene_0{i}" for i in range(1, 6)], default="scene_01"
        )
        p.add_argument("--difficulty", choices=["all", "1", "2", "3"], default="all")
        p.add_argument("--special", action="store_true", help="实验性长按、齿轮")
        p.add_argument("--force", action="store_true")
    a = parser.parse_args(argv)
    if a.mode in (None, "gui"):
        try:
            from .gui import run
        except ImportError as e:
            parser.error(f"请安装 GUI 依赖 pip install '.[gui]' — {e}")
        return run()
    if a.mode == "check":
        try:
            print("结构校验通过，事件数", validate(a.file))
            return 0
        except Exception as e:
            parser.error(str(e))
    if a.mode == "batch":
        if not a.source.is_dir():
            parser.error("请选择目录")
        files = sorted(
            f
            for f in a.source.iterdir()
            if f.is_file()
            and f.suffix.lower().lstrip(".")
            in "wav mp3 aac m4a flac ogg opus wma mp4 webm mkv mov avi aiff ape".split()
        )
        if not files:
            parser.error("没有支持的媒体文件")
    else:
        files = [a.source]
    failed = False
    from collections import Counter

    stems = Counter(f.stem.casefold() for f in files)
    for source in files:
        name = source.name if stems[source.stem.casefold()] > 1 else source.stem
        target = (a.output or source.parent) / (name + ".mdm")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                project = Project(source, tmp, a.cover)
                counts = project.export(
                    target,
                    title=getattr(a, "title", ""),
                    author=a.author,
                    bpm=a.bpm,
                    scene=a.scene,
                    offset=a.offset,
                    special=a.special,
                    overwrite=a.force,
                    levels=(1, 2, 3) if a.difficulty == "all" else [int(a.difficulty)],
                )
                print(target, "BPM", a.bpm or project.bpm, "事件数", counts)
        except Exception as e:
            print(source, e, file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
