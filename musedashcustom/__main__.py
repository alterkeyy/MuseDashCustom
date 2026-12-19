import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import __version__
from .gameplay import FEATURES
from .imports import media_files, excerpt
from .outputs import fingerprint, plan, portable_stem


def main(argv=None):
    if argv is None and sys.argv[1:] == ["--probe-audio-backend"]:
        from .doctor import audio_child

        return audio_child()
    if argv is None and sys.argv[1:] == ["--probe-display-backend"]:
        from .doctor import display_child

        return display_child()
    parser = argparse.ArgumentParser(description="MuseDashCustom · 本地制谱")
    parser.add_argument(
        "--version", action="version", version="MuseDashCustom " + __version__
    )
    modes = parser.add_subparsers(dest="mode")
    gui = modes.add_parser("gui", help="打开桌面编辑器")
    gui.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="单个文件进入编辑器，多个文件或目录进入批量制谱",
    )
    doctor = modes.add_parser("doctor", help="检查本地转换依赖与可选工具")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument(
        "--display", action="store_true", help="在独立进程检查当前桌面连接"
    )
    doctor.add_argument("--gui", action="store_true", help="要求桌面依赖")
    doctor.add_argument(
        "--audio", action="store_true", help="在独立进程探测 Qt 音频设备"
    )
    inspect = modes.add_parser("check", help="校验本工具导出的谱包")
    inspect.add_argument("file", type=Path)
    inspect.add_argument(
        "--json", action="store_true", help="输出每档事件、操作组和变速统计"
    )
    inspect.add_argument(
        "--deep", action="store_true", help="实际解码两份音频并核对曲尾"
    )

    tracks = modes.add_parser("tracks", help="列出文件中的可选音轨，需要 ffprobe")
    tracks.add_argument("source", type=Path)
    tracks.add_argument("--json", action="store_true")
    guide = modes.add_parser("guide", help="从 MDM 或 MDC 输出独立的带打击提示试听音轨")
    guide.add_argument("source", type=Path)
    guide.add_argument("-o", "--output", type=Path, help="输出 .ogg 文件路径")
    guide.add_argument("--difficulty", type=int, choices=(1, 2, 3), default=3)
    guide.add_argument("--force", action="store_true")
    unpack = modes.add_parser("unpack", help="将 MDP 曲包还原到全新目录")
    unpack.add_argument("source", type=Path)
    unpack.add_argument("-o", "--output", type=Path, required=True)
    collection = modes.add_parser(
        "pack", help="将多首 MDM 组合成一个 CustomAlbums MDP 曲包"
    )
    collection.add_argument(
        "sources", nargs="+", type=Path, help=".mdm 文件或目录，按传入顺序"
    )
    collection.add_argument(
        "-o", "--output", required=True, type=Path, help=".mdp 文件路径"
    )
    collection.add_argument("--title", required=True, help="曲包名称")
    collection.add_argument("--color", default="#b9a7ff", help="标题色，格式 #RRGGBB")
    collection.add_argument("--deep", action="store_true", help="深度校验每首曲目")
    collection.add_argument("--force", action="store_true")
    collection.add_argument("--json", action="store_true")
    for mode in ("generate", "batch"):
        p = modes.add_parser(
            mode, help="转换单个文件" if mode == "generate" else "批量转换媒体目录"
        )
        p.add_argument("source", type=Path)
        p.add_argument(
            "--extract",
            nargs=2,
            metavar=("起点", "时长"),
            help="只导入指定片段，支持秒或时:分:秒",
        )
        p.add_argument("-o", "--output", type=Path, help="输出目录")
        p.add_argument("--track", type=int, default=1, help="输入音轨序号，从 1 开始")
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
        p.add_argument("--force", action="store_true", help="允许覆盖已有输出")
        p.add_argument("--json", action="store_true", help="每个文件输出一行 JSON")
        p.add_argument(
            "--dry-run", action="store_true", help="解码与编译预检，不写入目标目录"
        )
    a = parser.parse_args(argv)
    if a.mode == "doctor":
        from .doctor import report

        return report(a)
    try:
        from .album import Project
        from .session import Settings
    except (ImportError, OSError) as exc:
        parser.error(f"缺少核心依赖，请运行 doctor 检查环境 · {exc}")
    if a.mode in (None, "gui"):
        from .doctor import display_issue

        if issue := display_issue():
            parser.error(issue)
        try:
            from .gui import run
        except ImportError as e:
            parser.error(f"请安装 GUI 依赖 pip install '.[gui]' — {e}")
        return run(getattr(a, "files", []))
    if a.mode == "guide":
        from .guide import export_guide

        if a.source.suffix.lower() not in (".mdm", ".mdc"):
            parser.error("guide 需要 .mdm 或 .mdc")
        target = a.output or a.source.with_name(
            f"{portable_stem(a.source.stem)}-guide-{a.difficulty}.ogg"
        )
        try:
            expected = fingerprint(target)
            if expected is not None and not a.force:
                raise FileExistsError(f"目标已存在 {target}")
            with tempfile.TemporaryDirectory() as tmp:
                project = Project(a.source, tmp)
                if (
                    a.source.suffix.lower() == ".mdm"
                    and a.difficulty not in project.settings.levels
                ):
                    raise ValueError("谱包未包含所选难度")
                count = export_guide(
                    project,
                    target,
                    project.settings,
                    project.saved,
                    a.difficulty,
                    expected=expected,
                    overwrite=a.force,
                )
                print(target, "事件数", count)
                return 0
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1
    if a.mode == "tracks":
        from .audio import tags

        try:
            tracks = tags(a.source).get("tracks")
            if tracks is None:
                raise ValueError("无法读取音轨，请检查 ffprobe 和输入文件")
            if not tracks:
                raise ValueError("文件不含音轨")
        except (OSError, ValueError) as exc:
            if a.json:
                print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
                return 2
            parser.error(str(exc))
        if a.json:
            print(json.dumps(dict(ok=True, tracks=tracks), ensure_ascii=False))
        else:
            for item in tracks:
                print(
                    "{number} · {codec} · {channels} 声道 · {rate} Hz  {language} {title}".format(
                        **item
                    )
                )
        return 0
    if a.mode == "unpack":
        from .packs import unpack

        try:
            files = unpack(a.source, a.output)
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(a.output, "已还原", len(files), "首")
        return 0
    if a.mode == "pack":
        from .packs import create_pack

        try:
            result = create_pack(
                a.sources,
                a.output,
                a.title,
                color=a.color,
                deep=a.deep,
                overwrite=a.force,
            )
        except Exception as exc:
            if a.json:
                print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            else:
                print(str(exc), file=sys.stderr)
            return 1
        if a.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(a.output, "已收录", len(result["albums"]), "首")
        return 0
    if a.mode == "check":
        try:
            from .inspection import inspect_album

            if a.file.suffix.lower() == ".mdp":
                from .packs import inspect_pack

                result = inspect_pack(a.file, a.deep)
            else:
                result = inspect_album(a.file, a.deep)
        except Exception as exc:
            if a.json:
                print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
                return 2
            parser.error(str(exc))
        if a.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif "pack" in result:
            print("曲包校验通过", result["pack"]["title"], len(result["albums"]), "首")
            for album in result["albums"]:
                print(album["file"], "难度", list(album["charts"]))
        else:
            print(
                "结构校验通过，事件数",
                {k: v["events"] for k, v in result["charts"].items()},
            )
            if a.deep:
                print(
                    f"音频解码通过 · 主音轨 {result['duration_seconds']:.3f} 秒 · 试听 {result['preview_seconds']:.3f} 秒"
                )
        return 0
    try:
        window = excerpt(*a.extract) if a.extract else None
    except ValueError as exc:
        parser.error(str(exc))
    if window and a.mode == "generate" and a.source.suffix.lower() in (".mdm", ".mdc"):
        parser.error("工程与谱包请在编辑器中裁剪")
    if a.track < 1:
        parser.error("--track 从 1 开始")
    if a.pulse and (a.bpm is None or a.stem != "mix" or a.variable):
        parser.error("人工铺拍需要 --bpm，不能与分轨或变速同时启用")
    if a.first and not a.pulse:
        parser.error("--first 需要 --pulse")
    if a.mode == "batch":
        if not a.source.is_dir():
            parser.error("请选择目录")
        try:
            files = media_files(a.source)
        except OSError as exc:
            parser.error(f"无法读取媒体目录 · {exc}")
        if not files:
            parser.error("没有支持的媒体文件")
    else:
        files = [a.source]
    failed = False
    for source, target in plan(files, a.output):
        try:
            expected = fingerprint(target)
            if expected is not None and not a.force and not a.dry_run:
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
                    track=a.track,
                    window=window,
                )
                if project.cover_fallback and not a.json:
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
                result = dict(
                    ok=True,
                    source=str(source),
                    target=str(target),
                    bpm=cfg.bpm,
                    seconds=round(project.duration, 4),
                    track=project.input_track,
                    source_window=project.window,
                    dry_run=a.dry_run,
                    exists=expected is not None,
                    cover_fallback=project.cover_fallback,
                )
                if a.dry_run:
                    result["profiles"] = {}
                    _, _, details = project.prepare(
                        cfg, project.saved, profiles=result["profiles"]
                    )
                    result["report"] = details
                else:
                    counts = project.export(
                        target,
                        settings=cfg,
                        charts=project.saved,
                        overwrite=a.force,
                        expected=expected,
                    )
                    result["events"] = counts
        except Exception as e:
            failed = True
            result = dict(
                ok=False,
                source=str(source),
                target=str(target),
                error=str(e),
                dry_run=a.dry_run,
            )
        if a.json:
            print(json.dumps(result, ensure_ascii=False), flush=True)
        elif not result["ok"]:
            print(source, result["error"], file=sys.stderr)
        elif a.dry_run:
            print(target, "预检通过", "· 目标已存在" if result["exists"] else "")
            for line in result["report"]:
                print("  " + line)
        else:
            print(target, "BPM", result["bpm"], "事件数", result["events"])
    return int(failed)


def cli():
    # Keep redirected reports valid UTF-8 even on legacy Windows code pages.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            if stream.isatty():
                stream.reconfigure(errors="backslashreplace")
            else:
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        return main()
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(cli())
