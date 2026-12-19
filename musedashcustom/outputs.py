"""Plan the entire queue once. Retries must use the same destinations."""

import hashlib
import os
import re
import shutil
import stat
from collections import Counter
from pathlib import Path
from unicodedata import normalize


def portable_stem(value):
    """Sanitize only derived names, never the original filename or title."""
    name = normalize("NFC", value)
    name = "".join(
        "_" if c in '<>:"/\\|?*' or ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF else c
        for c in name
    )
    name = name.strip(" .") or "track"
    if re.fullmatch(
        r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
        name.partition(".")[0].rstrip(),
        re.I,
    ):
        name = "_" + name
    encoded = name.encode("utf-8")
    if len(encoded) > 210:
        name = (
            encoded[:198].decode("utf-8", errors="ignore").rstrip(" .")
            + "-"
            + hashlib.sha256(encoded).hexdigest()[:10]
        )
    return name


def _key(path):
    return normalize("NFC", str(path)).casefold()


def plan(files, folder=None):
    sources = [Path(f) for f in files]
    stems = Counter(_key(p.stem) for p in sources)
    occupied = {_key(p.absolute()) for p in sources}
    jobs = []
    for src in sources:
        name = src.name if stems[_key(src.stem)] > 1 else src.stem
        name = portable_stem(name)
        if src.suffix.casefold() == ".mdm":
            name += "-edit"
        dest = Path(folder) if folder else src.parent
        target = dest / (name + ".mdm")
        index = 2
        while _key(target.absolute()) in occupied:
            target = dest / f"{name}-{index}.mdm"
            index += 1
        occupied.add(_key(target.absolute()))
        jobs.append((src, target))
    return jobs


# None represents an absent target. AUTO captures its state at operation start.
AUTO = object()


def fingerprint(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"输出必须为普通文件，请更换路径 · {path.name}")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unchanged(path, expected):
    if fingerprint(path) != expected:
        raise FileExistsError(f"目标已被外部修改，未覆盖 · {path.name}")


def publish(staged, target, expected):
    """Recheck existing files; for new paths use exclusive creation, even on FAT."""
    unchanged(target, expected)
    if expected is not None:
        os.replace(staged, target)
        return
    try:
        os.link(staged, target)
    except FileExistsError:
        raise
    except OSError:
        # A new destination might have appeared since the last check.
        created = None
        try:
            with staged.open("rb") as src, target.open("xb") as dst:
                created = os.fstat(dst.fileno())
                shutil.copyfileobj(src, dst)
        except (OSError, KeyboardInterrupt):
            if created is not None:
                try:
                    if os.path.samestat(created, target.lstat()):
                        target.unlink()
                except FileNotFoundError:
                    pass
            raise
