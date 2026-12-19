"""Build and independently check the subset of MDM emitted here."""

import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .analysis import stem_events, tempo_map
from .archive import copy_assets, opened, read_json
from .audio import RATE, analyze, decode, render_song, samples_for, tags
from .chart import LEVELS, SLOTS, arrange, bms, clipped
from .gameplay import check, summary, sustains
from .markers import Markers
from .session import Settings, read_session
from .tasks import checkpoint
from .timing import BeatGrid, PlaybackClock, pulses


def waveform(samples, columns=1800):
    """Reduce positive and negative peaks without copying a full-length buffer."""
    edges = (
        np.arange(min(len(samples), columns))
        * len(samples)
        // min(len(samples), columns)
    )
    return np.maximum(
        np.maximum.reduceat(samples, edges), -np.minimum.reduceat(samples, edges)
    )


def clean(value):
    return " ".join(value.split())[:150]


def artwork(folder, samples, cover):
    if cover:
        with Image.open(cover) as src:
            image = ImageOps.fit(
                ImageOps.exif_transpose(src).convert("RGB"), (512, 512)
            )
    else:
        image = Image.new("RGB", (512, 512), "#10132c")
        draw = ImageDraw.Draw(image)
        for y in range(512):
            draw.line((0, y, 512, y), fill=(30 + y // 6, 25, 80 + y // 7))
        draw.ellipse((90, 90, 422, 422), outline="#ffb69a", width=3)
        values = np.array(
            [np.sqrt(np.mean(chunk**2)) for chunk in np.array_split(samples, 108)]
        )
        for i, value in enumerate(values):
            h = int(152 * value / max(values.max(), 0.00001)) + 2
            x = 42 + i * 4
            draw.line(
                (x, 256 - h, x, 256 + h), fill=(255, 210 - i, 150 + i // 2), width=3
            )
    image.save(folder / "cover.png")


def validate(path, *, parsed=None):
    with opened(path) as z:
        info = read_json(z, "info.json")
        if (
            not isinstance(info.get("name"), str)
            or not info["name"].strip()
            or info.get("scene") not in [f"scene_0{i}" for i in range(1, 6)]
        ):
            raise ValueError("无效元数据")
        for key in ("name", "author", "levelDesigner", "name_romanized"):
            val = info.get(key, "")
            if not isinstance(val, str) or len(val) > 500:
                raise ValueError("歌曲文字字段无效")
        keywords = info.get("searchTags", [])
        if not isinstance(keywords, list) or not all(
            isinstance(v, str) for v in keywords
        ):
            raise ValueError("搜索标签无效")
        if not isinstance(info.get("bpm"), str):
            raise ValueError("BPM 字段无效")
        if z.testzip():
            raise ValueError("CRC 校验失败")
        counts = {}
        for level in LEVELS:
            rating = info.get(f"difficulty{level}", "0")
            present = f"map{level}.bms" in z.namelist()
            if (rating != "0") != present:
                raise ValueError(f"难度 {level} 与谱面文件不匹配")
            if not present:
                continue
            if rating not in {str(i) for i in range(1, 13)}:
                raise ValueError("无效星级")
            lines = z.read(f"map{level}.bms").decode().splitlines()
            if (
                not 40 <= float(info["bpm"]) <= 300
                or not {
                    "#GENRE " + info["scene"],
                    "#BPM " + info["bpm"],
                    "#PLAYER 1",
                }.issubset(lines)
                or lines.count("#00115:10") != 1
            ):
                raise ValueError("谱面头或音乐事件错误")
            timeline = []
            changes = []
            last_change = 1
            for line in lines:
                if not re.match(r"^#\d", line) or line == "#00115:10":
                    continue
                change = re.fullmatch(r"#(\d{3})03:([0-9A-F]{2})", line)
                if change:
                    if int(change[1]) <= last_change or int(change[2], 16) < 40:
                        raise ValueError("变速事件无效")
                    last_change = int(change[1])
                    changes.append((last_change, int(change[2], 16)))
                    continue
                match = re.fullmatch(r"#(\d{3})(11|12):([0-9A-Z]{384})", line)
                if not match:
                    raise ValueError("谱面行格式错误")
                bar, lane, row = match.groups()
                for i in range(0, len(row), 2):
                    code = row[i : i + 2]
                    if code == "00":
                        continue
                    slot = (int(bar) - 1) * SLOTS + i // 2
                    if len(timeline) >= 32766:
                        raise ValueError("事件过多，请降低密度或分段导出")
                    timeline.append((slot, int(lane), code))
            timeline.sort()
            count = len(timeline)
            if not count or timeline[0][0] < 0:
                raise ValueError("谱面为空或事件早于音乐")
            check(timeline)
            if parsed is not None:
                grid = BeatGrid(float(info["bpm"]), changes)
                times = PlaybackClock(grid).times([n[0] for n in timeline])
                notes = [
                    (float(t), lane, code)
                    for t, (_, lane, code) in zip(times, timeline)
                ]
                parsed[level] = (notes, changes)
            counts[level] = count
        if not counts:
            raise ValueError("没有难度")
        return counts


class Project:
    def __init__(
        self, source, folder, cover=None, stem="mix", device="auto", manual_bpm=120
    ):
        self.source = Path(source)
        self.folder = Path(folder)
        self.saved = None
        self.grids = {}
        self.markers = Markers()
        self._estimated = None
        if any((self.folder / name).exists() for name in ("music.ogg", "cover.png")):
            raise FileExistsError("工作目录已包含媒体，请使用新的临时目录")
        kind = self.source.suffix.lower()
        if kind in (".mdc", ".mdm"):
            if kind == ".mdc":
                settings, self.saved, self.events, self.markers = read_session(
                    self.source, self.folder, self.grids
                )
                samples = samples_for(self.folder / "music.ogg")
            else:
                decoded = {}
                validate(self.source, parsed=decoded)
                with opened(self.source) as z:
                    info = read_json(z, "info.json")
                    copy_assets(z, self.folder)
                samples = samples_for(self.folder / "music.ogg")
                self.grids = {
                    key: BeatGrid(float(info["bpm"]), value[1])
                    for key, value in decoded.items()
                }
                self.saved = {key: value[0] for key, value in decoded.items()}
                try:
                    _, self.events = analyze(samples)
                except ValueError:
                    self.events = [
                        (t, 1.0, lane) for t, lane, _ in self.saved[max(decoded)]
                    ]
                for level in LEVELS:
                    if level not in self.saved:
                        self.saved[level] = arrange(
                            self.events, len(samples) / RATE, level
                        )
                settings = Settings(
                    title=info["name"],
                    author=info.get("author", ""),
                    designer=info.get("levelDesigner", ""),
                    romanized=info.get("name_romanized", ""),
                    keywords=", ".join(info.get("searchTags", [])),
                    scene=info["scene"],
                    bpm=float(info["bpm"]),
                    levels=tuple(decoded),
                    stars=tuple(
                        int(info[f"difficulty{i}"]) if i in decoded else LEVELS[i][1]
                        for i in LEVELS
                    ),
                    variable=any(pair[1] for pair in decoded.values()),
                    special=any(
                        code in ("0F", "0H")
                        for notes in self.saved.values()
                        for _, _, code in notes
                    ),
                )
            self.duration = len(samples) / RATE
            settings.check(self.duration, draft=kind == ".mdc")
            self.markers.checked(int(self.duration * 1000))
            self.settings = settings
            self.title, self.author, self.bpm = (
                settings.title,
                settings.author,
                settings.bpm,
            )
        else:
            samples = decode(source, self.folder)
            metadata = tags(self.source.resolve())
            self.title = clean(metadata.get("title", "")) or clean(self.source.stem)
            self.author = clean(metadata.get("artist", ""))
            self.duration = len(samples) / RATE
            if stem == "manual":
                if np.max(samples) <= 1e-7 and np.min(samples) >= -1e-7:
                    raise ValueError("音轨静音，无法制谱")
                self.bpm = manual_bpm
                self.events = pulses(self.duration, self.bpm)
            elif stem == "mix":
                self.bpm, self.events = analyze(samples)
            else:
                self.bpm, self.events = stem_events(self.folder, stem, device)
            artwork(self.folder, samples, cover)
            self.settings = Settings(
                title=self.title,
                author=self.author,
                bpm=self.bpm,
                pulse=1 if stem == "manual" else 0,
            )
        checkpoint("正在检测持续音…")
        self.spans = sustains(samples, RATE)
        self.wave = waveform(samples)

    def grid(self, cfg, level):
        if not cfg.variable or cfg.pulse:
            return BeatGrid(cfg.bpm)
        end = cfg.end or self.duration
        source = self.grids.get(level)
        if source is not None and cfg.bpm == source.bpm and not cfg.start:
            if not cfg.end:
                return source
            return BeatGrid(
                cfg.bpm,
                [
                    pair
                    for pair, t in zip(source.changes, source.seconds[1:])
                    if t < end
                ],
            )
        key = (cfg.bpm, cfg.start, end)
        cached = self._estimated
        if cached and cached[0] == key:
            return cached[1]
        length = end - cfg.start
        if length <= 0:
            return BeatGrid(cfg.bpm)
        events = [
            (t - cfg.start, p, lane)
            for t, p, lane in self.events
            if cfg.start <= t < end
        ]
        grid = BeatGrid(cfg.bpm, tempo_map(events, length, cfg.bpm))
        self._estimated = key, grid
        return grid

    def compose(self, cfg, level):
        events = (
            pulses(self.duration, cfg.bpm, cfg.pulse, cfg.first)
            if cfg.pulse
            else self.events
        )
        return arrange(
            events,
            self.duration,
            level,
            cfg.offset,
            cfg.special,
            cfg.density,
            cfg.style,
            features=cfg.features,
            spans=() if cfg.pulse else self.spans,
            bpm=cfg.bpm,
        )

    def prepare(self, cfg, charts=None):
        """Compile and check selected levels before starting audio conversion."""
        cfg.check(self.duration)
        info = dict(
            name=clean(cfg.title) or self.title,
            author=clean(cfg.author) or self.author or "Unknown",
            levelDesigner=clean(cfg.designer) or "MuseDashCustom",
            name_romanized=clean(cfg.romanized),
            searchTags=[
                clean(k) for k in cfg.keywords.replace("，", ",").split(",") if clean(k)
            ],
            scene=cfg.scene,
            bpm=str(cfg.bpm),
        )
        sheets = {}
        report = []
        for level in cfg.levels:
            name = LEVELS[level][0]
            checkpoint(f"正在检查{name}谱面…")
            info[f"difficulty{level}"] = str(cfg.stars[level - 1])
            original = (
                charts.get(level, [])
                if charts is not None
                else self.compose(cfg, level)
            )
            try:
                notes = clipped(original, cfg.start, cfg.end or self.duration)
                if not notes:
                    raise ValueError("选中范围内没有音符，请调整裁剪或取消此难度")
                if len(notes) > 32766:
                    raise ValueError("事件过多，请降低密度或缩短歌曲")
                grid = self.grid(cfg, level)
                sheets[level] = bms(info, notes, level, grid.changes)
                trimmed = len(original) - len(notes)
                line = f"{name}   ★{cfg.stars[level - 1]}   {summary(notes)}"
                if trimmed:
                    line += f"   ·   范围外 {trimmed} 个事件"
                if grid.changes:
                    line += f"   ·   变速 {len(grid.changes)} 次"
                report.append(line)
            except ValueError as exc:
                raise ValueError(f"{name} · {exc}") from exc
        return info, sheets, report

    def export(
        self,
        target,
        *,
        title="",
        author="",
        scene="scene_01",
        bpm=None,
        offset=0,
        special=False,
        levels=(1, 2, 3),
        overwrite=False,
        charts=None,
        settings=None,
    ):
        target = Path(target)
        if target.suffix.lower() != ".mdm" or target.resolve() == self.source.resolve():
            raise ValueError("输出须为独立 .mdm 文件")
        if target.exists() and not overwrite:
            raise FileExistsError(f"文件已存在 {target}")
        cfg = settings or Settings(
            title=title,
            author=author,
            scene=scene,
            bpm=self.bpm if bpm is None else bpm,
            levels=levels,
            special=special,
            offset=offset,
        )
        info, sheets, _ = self.prepare(cfg, charts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            archive = Path(tmp) / "album.mdm"
            with zipfile.ZipFile(archive, "w") as z:
                music, demo = render_song(self.folder, Path(tmp), cfg, self.duration)
                z.write(music, "music.ogg")
                z.write(demo, "demo.ogg")
                z.write(self.folder / "cover.png", "cover.png")
                for level, text in sheets.items():
                    z.writestr(f"map{level}.bms", text, zipfile.ZIP_DEFLATED)
                z.writestr("info.json", json.dumps(info, ensure_ascii=False, indent=2))
            checkpoint("正在校验谱包…")
            counts = validate(archive)
            checkpoint()
            if overwrite:
                os.replace(archive, target)
            else:
                try:
                    os.link(archive, target)
                except FileExistsError:
                    raise
                except OSError:
                    # FAT and some shared folders cannot create hard links.
                    with archive.open("rb") as src, target.open("xb") as dst:
                        try:
                            shutil.copyfileobj(src, dst)
                        except OSError:
                            dst.close()
                            target.unlink(missing_ok=True)
                            raise
            return counts
