"""Portable editor projects. Read named members only, never extract arbitrary paths."""

import json
import math
import os
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .chart import LEVELS
from .gameplay import check

FEATURES = {
    "holds": "延音长按",
    "cross": "长按跨轨",
    "doubles": "双押",
    "mash": "密集连打",
    "gears": "齿轮",
    "items": "爱心与音符",
    "variants": "幽灵与变体",
}


@dataclass
class Settings:
    title: str = ""
    author: str = ""
    designer: str = "MuseDashCustom"
    romanized: str = ""
    keywords: str = ""
    scene: str = "scene_01"
    bpm: float = 120
    offset: int = 0
    density: int = 100
    style: str = "balanced"
    features: tuple = ()
    special: bool = False
    variable: bool = False
    start: float = 0
    end: float = 0
    gain: float = 0
    fade: float = 0
    preview: float = -1
    length: float = 20
    stars: tuple = (3, 6, 9)
    levels: tuple = (1, 2, 3)

    def check(self, duration):
        for key, default in asdict(Settings()).items():
            val = getattr(self, key)
            if isinstance(default, str) and (
                not isinstance(val, str) or len(val) > 500
            ):
                raise ValueError("文本字段过长或无效")
            if type(default) in (int, float) and (
                type(val) not in (float, int) or not math.isfinite(val)
            ):
                raise ValueError("数值无效")
        if (
            type(self.variable) is not bool
            or type(self.special) is not bool
            or type(self.offset) is not int
            or type(self.density) is not int
        ):
            raise ValueError("设置类型错误")
        if self.style not in (
            "phrases",
            "balanced",
            "alternate",
            "mirror",
            "bass",
            "treble",
        ) or self.scene not in [f"scene_0{i}" for i in range(1, 6)]:
            raise ValueError("未知风格或场景")
        if len(self.stars) != 3 or any(
            type(s) is not int or not 1 <= s <= 12 for s in self.stars
        ):
            raise ValueError("星级应在 1–12 之间")
        if (
            not self.levels
            or not set(self.levels) <= set(LEVELS)
            or len(set(self.levels)) != len(self.levels)
            or not all(type(x) is int for x in self.levels)
        ):
            raise ValueError("请选择导出难度")
        if not (
            40 <= self.bpm <= 300
            and 40 <= self.density <= 180
            and -5000 <= self.offset <= 5000
        ):
            raise ValueError("BPM、密度或偏移超出范围")
        if (
            not isinstance(self.features, (tuple, list))
            or not set(self.features) <= FEATURES.keys()
        ):
            raise ValueError("未知玩法")
        stop = self.end or duration
        if not 0 <= self.start <= stop - 3 or stop > duration + 0.001:
            raise ValueError("裁剪范围必须在歌曲内且至少 3 秒")
        if not -24 <= self.gain <= 12 or not 0 <= self.fade <= min(
            10, (stop - self.start) / 2
        ):
            raise ValueError("增益或淡入淡出时长无效")
        if not 1 <= self.length <= 60 or not (
            self.preview == -1 or 0 <= self.preview < stop - self.start - 0.1
        ):
            raise ValueError("试听起点应在裁剪后的歌曲内")
        return stop - self.start


def save_session(path, project, settings, charts):
    path = Path(path)
    if path.suffix.lower() != ".mdc":
        raise ValueError("请选择 .mdc 工程")
    settings.check(project.duration)
    for notes in charts.values():
        check(notes)
    data = dict(
        version=1, settings=asdict(settings), charts=charts, events=project.events
    )
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        file = Path(tmp) / "save.mdc"
        with zipfile.ZipFile(file, "w") as z:
            for name in ("music.ogg", "cover.png"):
                z.write(project.folder / name, name)
            z.writestr(
                "project.json",
                json.dumps(data, ensure_ascii=False, allow_nan=False),
                zipfile.ZIP_DEFLATED,
            )
        os.replace(file, path)


def read_session(path, folder):
    with zipfile.ZipFile(path) as z:
        for name, limit in [("music.ogg", 160), ("cover.png", 5), ("project.json", 20)]:
            if z.getinfo(name).file_size > limit * 1024**2:
                raise ValueError("工程超限")
        data = json.loads(z.read("project.json"))
        if data["version"] != 1:
            raise ValueError("工程版本不受支持")
        for name in ("music.ogg", "cover.png"):
            (folder / name).write_bytes(z.read(name))
    settings = Settings(**data["settings"])
    settings.features = tuple(settings.features)
    charts = {i: [tuple(n) for n in data["charts"][str(i)]] for i in LEVELS}
    for notes in charts.values():
        check(notes)
        if any(t < -10 or t > 1210 for t, _, _ in notes):
            raise ValueError("工程音符越界")
    events = [tuple(n) for n in data["events"]]
    if not events or any(
        not (0 <= t <= 1201 and 0 <= strength < 1e6 and lane in (11, 12))
        for t, strength, lane in events
    ):
        raise ValueError("工程分析数据无效")
    return settings, charts, events
