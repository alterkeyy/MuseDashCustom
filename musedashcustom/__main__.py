import argparse
import sys
import tempfile
from pathlib import Path

from .gameplay import FEATURES
from .outputs import fingerprint, plan


def main(argv=None):
    if argv is None and sys.argv[1:] == ["--probe-audio-backend"]:
        from .doctor import audio_child

        return audio_child()
    parser = argparse.ArgumentParser(description="MuseDashCustom · 本地制谱")
    modes = parser.add_subparsers(dest="mode")
    modes.add_parser("gui", help="打开桌面编辑器")
    doctor = modes.add_parser("doctor", help="检查本地转换依赖与可选工具")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--gui", action="store_true", help="要求桌面依赖")
    doctor.add_argument(
        "--audio", action="store_true", help="在独立进程探测 Qt 音频设备"
    )
    modes.add_parser("check").add_argument("file", type=Path)
    for mode in ("generate", "batch"):
        p = modes.add_parser(mode)
        p.add_argument("source", type=Path)
        p.add_argument("-o", "--output", type=Path, help="输出目录")
        p.add_argument("--designer", default="MuseDashCustom")
        p.add_argument("--romanized", default="")
        p.add_argument("--keywords", default="")
        p.add_argument("--stars", nargs=3, type=int, default=[3, 6, 9])
        p.add_argument(
            "--style",
            choices=["balanced", "alternate", "mirror", "bass", "treble", "phrases"],
            default="balanced",
        )
        p.add_argument("--features", nargs="+", choices=[*FEATURES, "all"], default=[])
        p.add_argument("--density", type=int, default=100)
        for key, default in dict(
            start=0, end=0, preview=-1, length=20, gain=0, fade=0
        ).items():
            p.add_argument("--" + key, type=float, default=default)
        p.add_argument("--author", default="")
        if mode == "generate":
            p.add_argument("--title", default="")
        images = p.add_mutually_exclusive_group()
        images.add_argument("--cover", type=Path)
        images.add_argument(
            "--embedded-cover",
            action="store_true",
            help="优先使用内嵌封面，没有时生成波形",
        )
        p.add_argument("--variable", action="store_true", help="实验性分段变速")
        p.add_argument(
            "--stem", choices=["mix", "drums", "bass", "vocals", "other"], default="mix"
        )
        p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
        p.add_argument("--bpm", type=float)
        p.add_argument(
            "--pulse",
            type=int,
            choices=[1, 2, 4],
            default=0,
            help="人工铺拍，每拍 1/2/4 个候选",
        )
        p.add_argument("--first", type=float, default=0, help="人工首拍位置，秒")
        p.add_argument("--offset", type=int, default=0, help="毫秒，正数延后音符")
        p.add_argument(
            "--scene", choices=[f"scene_0{i}" for i in range(1, 6)], default="scene_01"
        )
        p.add_argument("--difficulty", choices=["all", "1", "2", "3"], default="all")
        p.add_argument("--special", action="store_true", help="实验性长按、齿轮")
        p.add_argument("--force", action="store_true")
    a = parser.parse_args(argv)
    if a.mode == "doctor":
        from .doctor import report

        return report(a)
    try:
        from .album import Project, validate
        from .session import Settings
    except (ImportError, OSError) as exc:
        parser.error(f"缺少核心依赖，请运行 doctor 检查环境 · {exc}")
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
    if a.pulse and (a.bpm is None or a.stem != "mix" or a.variable):
        parser.error("人工铺拍需要 --bpm，不能与分轨或变速同时启用")
    if a.first and not a.pulse:
        parser.error("--first 需要 --pulse")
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
    for source, target in plan(files, a.output):
        try:
            expected = fingerprint(target)
            if expected is not None and not a.force:
                raise FileExistsError(f"文件已存在 {target}")
            with tempfile.TemporaryDirectory() as tmp:
                project = Project(
                    source,
                    tmp,
                    a.cover,
                    "manual" if a.pulse else a.stem,
                    a.device,
                    manual_bpm=a.bpm,
                    embedded=a.embedded_cover,
                )
                if project.cover_fallback:
                    print("未找到可用内嵌封面，已生成波形封面", file=sys.stderr)
                cfg = Settings(
                    **{
                        key: getattr(a, key)
                        for key in (
                            "designer",
                            "romanized",
                            "keywords",
                            "stars",
                            "style",
                            "density",
                            "start",
                            "end",
                            "preview",
                            "length",
                            "gain",
                            "fade",
                        )
                    },
                    title=getattr(a, "title", ""),
                    author=a.author,
                    bpm=a.bpm if a.bpm is not None else project.bpm,
                    scene=a.scene,
                    offset=a.offset,
                    special=a.special,
                    pulse=a.pulse,
                    first=a.first,
                    features=tuple(FEATURES)
                    if "all" in a.features
                    else tuple(a.features),
                    variable=a.variable,
                    levels=(1, 2, 3) if a.difficulty == "all" else [int(a.difficulty)],
                )
                if project.saved is not None:
                    cfg = project.settings
                counts = project.export(
                    target,
                    settings=cfg,
                    charts=project.saved,
                    overwrite=a.force,
                    expected=expected,
                )
                print(target, "BPM", cfg.bpm, "事件数", counts)
        except Exception as e:
            print(source, e, file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
