"""Privacy-preserving local diagnostics. Works even without the core dependencies."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .tasks import run_tool, system_environment


def executable(name):
    binary = Path(sys.executable).with_name(
        name + ".exe" if sys.platform == "win32" else name
    )
    return str(binary) if binary.is_file() else shutil.which(name)


def audio_child():
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

    app = QGuiApplication([])
    player = QMediaPlayer()
    output = QAudioOutput()
    player.setAudioOutput(output)
    app.processEvents()
    return 0 if QMediaDevices.audioOutputs() and player.isAvailable() else 1


def display_issue():
    """Detect a missing Linux session before Qt can abort the interpreter."""
    if not sys.platform.startswith("linux"):
        return None
    platform = os.environ.get("QT_QPA_PLATFORM", "").split(":")[0]
    if platform and platform not in ("xcb", "wayland", "wayland-egl"):
        return None
    x11 = os.environ.get("DISPLAY")
    wayland = os.environ.get("WAYLAND_DISPLAY") or os.environ.get("WAYLAND_SOCKET")
    if not wayland and os.environ.get("XDG_RUNTIME_DIR"):
        wayland = (Path(os.environ["XDG_RUNTIME_DIR"]) / "wayland-0").is_socket()
    if (
        (platform == "xcb" and not x11)
        or (platform.startswith("wayland") and not wayland)
        or not (x11 or wayland)
    ):
        return (
            "未找到可用的图形会话。请在桌面终端启动，或用 generate / batch 命令制谱。"
        )
    return None


def display_child():
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    app.processEvents()
    return 0 if app.primaryScreen() else 1


def _probe_command(mode):
    flag = f"--probe-{mode}-backend"
    env = os.environ.copy()
    if mode == "audio":
        env["QT_QPA_PLATFORM"] = "offscreen"
    if getattr(sys, "frozen", False):
        return [sys.executable, flag], env
    entry = Path(sys.argv[0])
    if entry.suffix.lower() == ".pyz":
        return [sys.executable, str(entry.resolve()), flag], env
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path(__file__).resolve().parent.parent), env.get("PYTHONPATH", "")]
    )
    return [
        sys.executable,
        "-c",
        f"from musedashcustom.doctor import {mode}_child;raise SystemExit({mode}_child())",
    ], env


def display_status(timeout=8):
    if issue := display_issue():
        return False, issue
    if os.environ.get("QT_QPA_PLATFORM", "").split(":")[0] in ("offscreen", "minimal"):
        return False, "当前为离屏测试模式，未连接可见桌面"
    command, env = _probe_command("display")
    try:
        child = run_tool(
            command,
            env=env,
            timeout=timeout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return False, "Qt 显示后端启动超时"
    except OSError:
        return False, "无法启动图形检查进程"
    return (
        (True, "Qt 已连接显示后端")
        if child.returncode == 0
        else (False, "无法连接显示后端，请检查图形会话与 Qt 平台插件")
    )


def audio_status(timeout=8):
    command, env = _probe_command("audio")
    try:
        result = run_tool(
            command,
            env=env,
            timeout=timeout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return False, "音频后端启动超时，请检查默认输出设备和系统音频服务"
    except OSError:
        return False, "无法启动音频检查进程"
    if result.returncode:
        return False, "没有可用的 Qt 音频输出，请检查 Qt Multimedia 和默认设备"
    return True, "检测到音频输出设备，未播放声音"


def vorbis_status():
    ffmpeg = executable("ffmpeg")
    if not ffmpeg:
        return False, "未找到 FFmpeg，请将其加入 PATH"
    try:
        data = bytes(4410 * 2)
        flags = dict(
            env=system_environment(),
            stderr=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            timeout=12,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        base = [ffmpeg, "-nostdin", "-loglevel", "error"]
        encoded = subprocess.run(
            [
                *base,
                "-f",
                "s16le",
                "-ar",
                "44100",
                "-ac",
                "1",
                "-i",
                "pipe:0",
                "-c:a",
                "libvorbis",
                "-f",
                "ogg",
                "pipe:1",
            ],
            input=data,
            **flags,
        )
        pcm = subprocess.run(
            [*base, "-f", "ogg", "-i", "pipe:0", "-f", "s16le", "pipe:1"],
            input=encoded.stdout,
            **flags,
        )
        if encoded.stdout.startswith(b"OggS") and pcm.stdout:
            return True, "OGG Vorbis 编码及解码通过"
    except (OSError, subprocess.SubprocessError):
        pass
    return False, "FFmpeg 转换失败，请使用带 libvorbis 的版本"


def version_result(value, minimum):
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:$|[+.-])", value)
    valid = bool(match and tuple(map(int, match.groups())) >= minimum)
    floor = ".".join(map(str, minimum))
    return valid, value if valid else f"{value} · 请使用 {floor} 或更高稳定版"


def inspect_environment(audio=False, gui=False, display=False):
    from .steam import locations

    checks = []

    def add(name, required, ok, detail):
        checks.append(dict(name=name, required=required, ok=ok, detail=detail))

    add("Python", True, sys.version_info >= (3, 11), sys.version.split()[0])
    try:
        import numpy

        numpy.fft.rfft(numpy.ones(8))
        add("NumPy", True, *version_result(numpy.__version__, (1, 26, 0)))
    except (ImportError, OSError, RuntimeError):
        add("NumPy", True, False, "请安装 numpy")
    try:
        import PIL
        from PIL import Image

        Image.new("RGB", (1, 1))
        add("Pillow", True, *version_result(PIL.__version__, (13, 0, 0)))
    except (ImportError, OSError, RuntimeError):
        add("Pillow", True, False, "请安装 Pillow")
    add("FFmpeg", True, *vorbis_status())
    try:
        import PySide6
        from PySide6.QtMultimedia import QMediaPlayer
        from PySide6.QtWidgets import QApplication

        ok, detail = version_result(PySide6.__version__, (6, 7, 0))
        add("PySide6", gui or audio, ok and bool(QApplication and QMediaPlayer), detail)
    except (ImportError, OSError, RuntimeError):
        add("PySide6", gui or audio, False, "请安装 PySide6 和 Qt Multimedia 运行库")
    if display:
        add("Qt display", True, *display_status())
    if audio:
        add("Qt audio", True, *audio_status())
    for name, reason in [("ffprobe", "读取标签"), ("demucs", "可选分轨，未测试模型")]:
        found = bool(executable(name) if name == "ffprobe" else shutil.which(name))
        add(name, False, found, reason)
    try:
        count = len(list(locations()))
    except (OSError, RuntimeError):
        count = 0
    add("Custom_Albums", False, count > 0, f"自动发现 {count} 个目录，可手动另存为")
    return dict(ok=all(x["ok"] or not x["required"] for x in checks), checks=checks)


def report(args):
    result = inspect_environment(args.audio, args.gui or args.display, args.display)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for row in result["checks"]:
            status = (
                "通过" if row["ok"] else "未通过" if row["required"] else "可选未就绪"
            )
            print(f"[{status}] {row['name']}  {row['detail']}")
    return 0 if result["ok"] else 1
