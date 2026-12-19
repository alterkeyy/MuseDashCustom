"""Create one portable CustomAlbums collection without re-encoding its charts."""

import json
import os
from contextlib import contextmanager
import re
import tempfile
import zipfile
from pathlib import Path

from .archive import MiB, read_json
from .inspection import inspect_album
from .outputs import AUTO, fingerprint, portable_stem, publish, unchanged
from .tasks import checkpoint, Cancelled

MAX_TRACKS = 256
MAX_BYTES = 4 * 1024 * MiB
MAX_ALBUM = 256 * MiB
DEFAULT_COLOR = "#b9a7ff"


def metadata(title, color, scroll=False):
    if (
        not isinstance(title, str)
        or not 1 <= len(title.strip()) <= 120
        or any(ord(c) < 32 for c in title)
    ):
        raise ValueError("请填写 1 至 120 个字符的单行曲包名称")
    if not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
        raise ValueError("标题颜色请使用 #RRGGBB 格式")
    if type(scroll) is not bool:
        raise ValueError("标题滚动参数无效")
    return dict(title=title.strip(), titleColorHex=color, longTextScroll=scroll)


def collect_albums(inputs):
    files = []
    names = set()
    total = 0
    for path in map(Path, inputs):
        matches = (
            sorted(
                (
                    p
                    for p in path.iterdir()
                    if p.is_file() and p.suffix.lower() == ".mdm"
                ),
                key=lambda x: x.name.casefold(),
            )
            if path.is_dir()
            else [path]
        )
        for source in matches:
            if source.suffix.lower() != ".mdm" or not source.is_file():
                raise ValueError(f"需要本地 .mdm 文件 · {source.name}")
            name = portable_stem(source.stem) + ".mdm"
            if name.casefold() in names:
                raise ValueError(f"曲包内同名 · {name}，请先为谱包设置不同文件名")
            names.add(name.casefold())
            size = source.stat().st_size
            total += size
            if size > MAX_ALBUM or total > MAX_BYTES or len(files) >= MAX_TRACKS:
                raise ValueError("超出本工具的曲包容量限制")
            files.append((source, name))
    if not files:
        raise ValueError("至少需要一个 .mdm 谱包")
    return files


def transfer(src, dst, limit):
    total = 0
    while chunk := src.read(256 * 1024):
        checkpoint()
        total += len(chunk)
        if total > limit:
            raise ValueError("谱包超过大小限制")
        dst.write(chunk)
    return total


@contextmanager
def open_pack(path):
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        names = [f.filename for f in entries]
        if not 2 <= len(entries) <= MAX_TRACKS + 1 or len(
            set(n.casefold() for n in names)
        ) != len(names):
            raise ValueError("曲包条目数量异常或重名")
        if "pack.json" not in names or z.getinfo("pack.json").file_size > 65536:
            raise ValueError("缺失或无效的 pack.json")
        if sum(entry.file_size for entry in entries) > MAX_BYTES + 65536:
            raise ValueError("曲包超出大小限制")
        for entry in entries:
            if entry.flag_bits & 1 or entry.compress_type not in (
                zipfile.ZIP_STORED,
                zipfile.ZIP_DEFLATED,
            ):
                raise ValueError("不支持此曲包的压缩或加密方式")
            if entry.filename == "pack.json":
                continue
            if (
                not entry.filename.endswith(".mdm")
                or portable_stem(entry.filename[:-4]) + ".mdm" != entry.filename
                or entry.file_size > MAX_ALBUM
            ):
                raise ValueError("曲包仅支持根目录下的独立 .mdm")
        info = read_json(z, "pack.json")
        clean = metadata(
            info.get("title"),
            info.get("titleColorHex", DEFAULT_COLOR),
            info.get("longTextScroll", False),
        )
        files = [name for name in names if name != "pack.json"]
        yield z, clean, files


def members(path):
    try:
        with open_pack(path) as (_, info, names):
            return info, names
    except zipfile.BadZipFile as exc:
        raise ValueError("MDP 曲包损坏，无法打开") from exc


def extract_member(path, member, output):
    """Extract only to a caller-owned fresh path, never directly to a user folder."""
    with open_pack(path) as (z, _, names):
        if member not in names:
            raise ValueError("所选曲目已不存在")
        with z.open(member) as src, output.open("xb") as dst:
            transfer(src, dst, MAX_ALBUM)


def unpack(path, destination):
    """Expand a collection into a new directory. Never merge into existing files."""
    destination = Path(destination)
    if os.path.lexists(destination):
        raise FileExistsError("输出目录已存在，请选择新的目录")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "songs"
        stage.mkdir()
        with open_pack(path) as (z, _, names):
            for name in names:
                file = stage / name
                if file.parent != stage:
                    raise ValueError("不支持嵌套路径")
                with z.open(name) as src, file.open("xb") as dst:
                    transfer(src, dst, MAX_ALBUM)
                inspect_album(file)
        if os.path.lexists(destination):
            raise FileExistsError("输出目录已存在")
        stage.rename(destination)
        return names


def inspect_pack(path, deep=False):
    with open_pack(path) as (z, clean, files):
        reports = []
        # Never use member names as filesystem paths. Only one inner archive
        # is staged at a time, and the same reader is used for individual MDM.
        with tempfile.TemporaryDirectory() as tmp:
            album = Path(tmp) / "album.mdm"
            for i, name in enumerate(files, 1):
                checkpoint(f"正在校验第 {i}/{len(files)} 首 · {name}")
                try:
                    with z.open(name) as src, album.open("wb") as dst:
                        transfer(src, dst, MAX_ALBUM)
                    report = inspect_album(album, deep)
                except Cancelled:
                    raise
                except (OSError, ValueError, zipfile.BadZipFile) as exc:
                    raise ValueError(f"第 {i} 首 {name} 无效 · {exc}") from exc
                reports.append(dict(file=name, **report))
        return dict(ok=True, pack=clean, albums=reports)


def create_pack(
    inputs,
    target,
    title,
    *,
    color=DEFAULT_COLOR,
    scroll=False,
    overwrite=False,
    expected=AUTO,
    deep=False,
):
    target = Path(target)
    if target.suffix.lower() != ".mdp":
        raise ValueError("目标文件需要 .mdp 扩展名")
    if expected is AUTO:
        expected = fingerprint(target)
    unchanged(target, expected)
    if expected is not None and not overwrite:
        raise FileExistsError("曲包已存在，请选择其他名称")
    info = metadata(title, color, scroll)
    files = collect_albums(inputs)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "collection.mdp"
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_STORED) as z:
            z.writestr("pack.json", json.dumps(info, ensure_ascii=False, indent=2))
            for i, (source, name) in enumerate(files, 1):
                checkpoint(f"正在收录第 {i}/{len(files)} 首 · {name}")
                before = source.stat()
                with source.open("rb") as src, z.open(name, "w") as dst:
                    size = transfer(src, dst, MAX_ALBUM)
                after = source.stat()
                if size != before.st_size or (before.st_ino, before.st_mtime_ns) != (
                    after.st_ino,
                    after.st_mtime_ns,
                ):
                    raise ValueError(f"打包期间文件发生变化 · {name}")
        result = inspect_pack(staged, deep)
        checkpoint()
        publish(staged, target, expected)
    return result
