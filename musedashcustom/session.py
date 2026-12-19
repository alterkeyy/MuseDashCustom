"""Portable editor projects. Read named members only, never extract arbitrary paths."""

import json
import math
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .archive import copy_assets, opened, read_json
from .chart import LEVELS
from .gameplay import FEATURES, check
from .markers import parse_markers
from .outputs import AUTO, fingerprint, publish, unchanged
from .timing import read_grids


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
    pulse: int = 0
    first: float = 0
    style: str = "balanced"
    features: tuple = ()
    special: bool = False
    variable: bool = False
    unapplied: bool = False
    start: float = 0
    end: float = 0
    gain: float = 0
    fade: float = 0
    preview: float = -1
    length: float = 20
    stars: tuple = (3, 6, 9)
    levels: tuple = (1, 2, 3)

    def check(self, duration, *, draft=False):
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
            type(self.unapplied) is not bool
            or type(self.variable) is not bool
            or type(self.special) is not bool
            or type(self.offset) is not int
            or type(self.density) is not int
        ):
            raise ValueError("设置类型错误")
        if (
            type(self.pulse) is not int
            or self.pulse not in (0, 1, 2, 4)
            or not 0 <= self.first <= 1200
        ):
            raise ValueError("人工节拍参数无效")
        if self.style not in (
            "phrases",
            "balanced",
            "alternate",
            "mirror",
            "bass",
            "treble",
        ) or self.scene not in [f"scene_0{i}" for i in range(1, 6)]:
            raise ValueError("未知风格或场景")
        if not isinstance(self.stars, (tuple, list)) or not isinstance(
            self.levels, (tuple, list)
        ):
            raise ValueError("难度设置必须为列表")
        if len(self.stars) != 3 or any(
            type(s) is not int or not 1 <= s <= 12 for s in self.stars
        ):
            raise ValueError("星级应在 1–12 之间")
        if (
            (not draft and not self.levels)
            or not all(type(x) is int for x in self.levels)
            or not set(self.levels) <= set(LEVELS)
            or len(set(self.levels)) != len(self.levels)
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
            or not all(isinstance(x, str) for x in self.features)
            or not set(self.features) <= FEATURES.keys()
        ):
            raise ValueError("未知玩法")
        if draft:
            if not (
                0 <= self.start <= 1200
                and 0 <= self.end <= 1200
                and -24 <= self.gain <= 12
                and 0 <= self.fade <= 10
                and -1 <= self.preview <= 1200
                and 1 <= self.length <= 60
            ):
                raise ValueError("工程音频参数超过编辑范围")
            return
        return self.audio_duration(duration)

    def audio_duration(self, duration):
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


def save_session(
    path, project, settings, charts, *, cover=None, before_publish=None, expected=AUTO
):
    path = Path(path)
    if path.suffix.lower() != ".mdc":
        raise ValueError("请选择 .mdc 工程")
    if expected is AUTO:
        expected = fingerprint(path)
    unchanged(path, expected)
    settings.check(project.duration, draft=True)
    for notes in charts.values():
        check(notes)
    data = dict(
        version=1,
        settings=asdict(settings),
        charts=charts,
        events=project.events,
        markers=asdict(project.markers),
        grids={
            level: dict(bpm=grid.bpm, changes=grid.changes, origin=grid.origin)
            for level, grid in project.grids.items()
        },
    )
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        file = Path(tmp) / "save.mdc"
        with zipfile.ZipFile(file, "w") as z:
            z.write(project.folder / "music.ogg", "music.ogg")
            if cover is None:
                z.write(project.folder / "cover.png", "cover.png")
            else:
                z.writestr("cover.png", cover)
            z.writestr(
                "project.json",
                json.dumps(data, ensure_ascii=False, allow_nan=False),
                zipfile.ZIP_DEFLATED,
            )
        # Re-read the staged file using the same limits as the next launch.
        with opened(file, session=True) as z:
            parse_session(z)
            if z.testzip():
                raise ValueError("工程文件完整性检查失败")
        if before_publish:
            before_publish()
        publish(file, path, expected)


def _triples(rows, *, chart):
    if not isinstance(rows, list) or len(rows) > (32766 if chart else 125000):
        raise ValueError("工程记录数量异常")
    result = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("工程事件结构错误")
        t, x, y = row
        if type(t) not in (int, float) or not -10 <= t <= 1210:
            raise ValueError("工程时间超出范围")
        if chart:
            if type(x) is not int or not isinstance(y, str):
                raise ValueError("工程音符类型错误")
        elif not (
            0 <= t <= 1201
            and type(x) in (int, float)
            and 0 <= x < 1e6
            and type(y) is int
            and y in (11, 12)
        ):
            raise ValueError("工程分析数据无效")
        if result and t < result[-1][0]:
            raise ValueError("工程事件时间倒序")
        result.append((t, x, y))
    return result


def parse_session(z, grids=None):
    data = read_json(z, "project.json")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("工程版本不受支持")
    if not isinstance(data.get("charts"), dict) or set(data["charts"]) != {
        "1",
        "2",
        "3",
    }:
        raise ValueError("工程必须包含三档谱面")
    try:
        settings = Settings(**data["settings"])
        if not isinstance(settings.features, (tuple, list)):
            raise TypeError
        settings.features = tuple(settings.features)
    except (TypeError, KeyError) as exc:
        raise ValueError("工程设置不完整或不兼容") from exc
    charts = {i: _triples(data["charts"][str(i)], chart=True) for i in LEVELS}
    for notes in charts.values():
        check(notes)
    events = _triples(data.get("events"), chart=False)
    if not events:
        raise ValueError("工程缺少分析数据")
    saved = read_grids(data.get("grids", {}))
    if grids is not None:
        grids.update(saved)
    return settings, charts, events, parse_markers(data.get("markers", {}))


def read_session(path, folder, grids=None):
    with opened(path, session=True) as z:
        result = parse_session(z, grids)
        copy_assets(z, folder)
        return result
