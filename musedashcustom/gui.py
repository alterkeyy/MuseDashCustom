"""Desktop editor. The worker owns conversion, the main thread owns all Qt views."""

import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QSoundEffect
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMessageBox,
    QWidget,
)

from .album import Project, artwork
from .analysis import sections, tempo_map
from .audio import render_song
from .batch import BatchDialog
from .chart import LEVELS
from .demo import synthesize
from .doctor import audio_status
from .gameplay import BRUSHES, RANGES, change, objects_at, summary
from .recovery import Recovery
from .session import FEATURES, save_session
from .studio import build, current, restore
from .tasks import checkpoint, controlled
from .timeline import Timeline
from .timing import BeatGrid, TapTempo


class MediaWorker(QThread):
    progress = Signal(str)

    def __init__(self):
        super().__init__()
        self.error = ""

    def run(self):
        try:
            with controlled(self.isInterruptionRequested, self.progress.emit):
                self.process()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__

    def process(self):
        raise NotImplementedError


class Loader(MediaWorker):
    def __init__(self, file, stem, device, manual_bpm):
        super().__init__()
        self.file = file
        self.manual_bpm = manual_bpm
        self.stem, self.device = stem, device
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = None

    def process(self):
        self.project = Project(
            self.file,
            self.tmp.name,
            stem=self.stem,
            device=self.device,
            manual_bpm=self.manual_bpm,
        )
        checkpoint()


class Exporter(MediaWorker):
    def __init__(self, project, path, settings, charts, replace):
        super().__init__()
        self.project = project
        self.path = path
        self.settings = settings
        self.charts = charts
        self.replace = replace

    def process(self):
        self.project.export(
            self.path,
            settings=self.settings,
            charts=self.charts,
            overwrite=self.replace,
        )


class AudioProbe(MediaWorker):
    def __init__(self, preview=None):
        super().__init__()
        self.preview = preview

    def process(self):
        available, detail = audio_status()
        if not available:
            raise RuntimeError(detail)
        checkpoint()


class Preview(MediaWorker):
    def __init__(self, project, settings):
        super().__init__()
        self.project = project
        self.settings = settings
        self.file = project.folder / "listen.ogg"

    def process(self):
        with tempfile.TemporaryDirectory(dir=self.project.folder) as tmp:
            _, demo = render_song(
                self.project.folder, Path(tmp), self.settings, self.project.duration
            )
            checkpoint()
            demo.replace(self.file)


class Track(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.drag = None
        self.timeline = Timeline(())
        self.setMouseTracking(True)
        self.setMinimumHeight(148)

    @property
    def span(self):
        return (3, 6, 12)[self.editor.zoom.currentIndex()]

    def time(self, x):
        return self.editor.seek.value() / 1000 + (x / self.width() - 0.25) * self.span

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#101425"))
        start = self.time(0)
        if self.editor.project:
            for t, name in self.editor.parts:
                if start < t < start + self.span:
                    x = round((t - start) * self.width() / self.span)
                    p.setPen(QColor("#a89bea"))
                    p.drawText(x + 6, self.height() - 11, name)
        w = self.width() / self.span

        def pos(t):
            return round((t - start) * w)

        if self.editor.snap.currentIndex():
            grid, origin, step = self.editor.snap_grid()
            p.setPen(QColor("#21263f"))
            for tick in grid.ticks(start - origin, start + self.span - origin, step):
                x = pos(tick + origin)
                p.drawLine(x, 28, x, self.height())
        p.setPen(QColor("#343b55"))
        for i in range(int(start) - 1, int(start) + self.span + 2):
            x = pos(i)
            p.drawLine(x, 28, x, self.height())
            if i >= 0:
                p.drawText(x + 5, 20, f"{i}s")
        for lane, color, name in [(11, "#62e8cc", "空"), (12, "#ff8978", "地")]:
            y = round(self.height() * (0.37 if lane == 11 else 0.76))
            p.setPen(QColor(color))
            p.drawLine(0, y, self.width(), y)
            p.drawText(8, y - 14, name)
            held = None
            for t, _, kind in self.timeline.visible(lane, start, start + self.span):
                if kind in RANGES:
                    if held is None:
                        held = t
                    else:
                        p.fillRect(
                            pos(held),
                            y - 5,
                            pos(t) - pos(held),
                            10,
                            QColor("#ffbc52" if kind == "0G" else color),
                        )
                        held = None
                if not start <= t <= start + self.span:
                    continue
                if kind == "0E" and lane == 11:
                    p.setPen(QColor("#bb93ff"))
                    p.drawLine(pos(t), y, pos(t), round(self.height() * 0.76))
                    p.setPen(QColor(color))
                r = {"0A": 13, "04": 10, "0E": 11}.get(kind, 8)
                p.setBrush(QColor(color))
                if kind == "0H":
                    p.fillRect(pos(t) - 9, y - 9, 18, 18, QColor("#ffe565"))
                else:
                    glyph = {
                        "0E": "双",
                        "0G": "连",
                        "21": "幽",
                        "22": "♥",
                        "23": "♪",
                        "02": "↑",
                        "03": "↓",
                        "0A": "大",
                    }.get(kind)
                    if glyph:
                        r = 12
                        p.setBrush(
                            QColor(
                                {
                                    "0E": "#cba7ff",
                                    "0G": "#ffc565",
                                    "22": "#ff9fc4",
                                    "23": "#ffe695",
                                    "21": "#d4defc",
                                }.get(kind, color)
                            )
                        )
                    p.drawEllipse(pos(t) - r, y - r, 2 * r, 2 * r)
                    if glyph:
                        p.setPen(QColor("#141829"))
                        p.drawText(
                            pos(t) - r,
                            y - r,
                            2 * r,
                            2 * r,
                            Qt.AlignmentFlag.AlignCenter,
                            glyph,
                        )
                        p.setPen(QColor(color))
        if self.drag:
            a, lane, _, b, _ = self.drag
            y = round(self.height() * (0.37 if lane == 11 else 0.76))
            p.fillRect(
                min(pos(a), pos(b)),
                y - 8,
                abs(pos(a) - pos(b)) + 2,
                16,
                QColor(238, 231, 255, 166),
            )
            p.setPen(QColor("#dcceff"))
            p.drawText(pos(b) + 3, y - 17, f"{abs(a - b):.2f} s")
        p.setPen(QColor("#ffffff"))
        p.drawLine(self.width() // 4, 0, self.width() // 4, self.height())
        p.end()

    def mousePressEvent(self, event):
        t = self.time(event.position().x())
        lane = 11 if event.position().y() < self.height() * 0.56 else 12
        e = self.editor
        if event.button() == Qt.MouseButton.RightButton:
            e.edit(t, lane, True)
            return
        if e.player and e.player.isPlaying():
            e.player.pause()
        if event.button() != Qt.MouseButton.LeftButton:
            return
        target = objects_at(e.notes(), t, lane, 0.075)
        if (
            target
            and target[0][2] in RANGES
            and min(abs(t - n[0]) for n in target) < 0.075
        ):
            index = 0 if abs(target[0][0] - t) < abs(target[-1][0] - t) else 1
            self.drag = (
                target[1 - index][0],
                lane,
                target[0][2],
                target[index][0],
                target,
            )
        else:
            code = tuple(BRUSHES)[e.tool.currentIndex()]
            if code in RANGES:
                self.drag = (e.snap_time(t), lane, code, e.snap_time(t), ())
            else:
                e.edit(e.snap_time(t), lane, False)
        self.update()

    def mouseMoveEvent(self, event):
        if self.drag:
            a, lane, code, _, obj = self.drag
            self.drag = (
                a,
                lane,
                code,
                self.editor.snap_time(self.time(event.position().x())),
                obj,
            )
            self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        a, lane, code, _, obj = self.drag
        self.drag = None
        b = self.editor.snap_time(self.time(event.position().x()))
        if not obj and abs(b - a) < 0.06:
            b = a + self.editor.hold_time.value()
        self.editor.draw_range(min(a, b), max(a, b), lane, code, obj)
        self.update()


class Editor(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MuseDashCustom   /   制谱工作室[*]")
        self.document_path = None
        self.applied = None
        self.resize(940, 610)
        self.setAcceptDrops(True)
        self.project = self.worker = self.session = None
        self.charts = {}
        self.history = []
        self.dirty = False
        self.player = None
        self.audio_verified = False
        self.last_offset = 0
        self.future = []
        self.demo_tmp = None
        self.tick = None
        self.last_ms = 0
        self.manual_bpm = 120
        self.tapper = TapTempo()
        self.stem = "mix"
        self.device = "auto"
        build(self, Track)
        self.recovery = Recovery(self)
        self.loop.toggled.connect(self.update_loop)

    def update_loop(self):
        segment = self.navigation.state.span
        self.loop.setText("循环 A/B" if segment else "循环")
        if self.player:
            self.player.setLoops(-1 if self.loop.isChecked() and not segment else 1)

    def analysis_options(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("分析选项")
        form = QFormLayout(dialog)
        stems = QComboBox()
        devices = QComboBox()
        keys = ("mix", "drums", "bass", "vocals", "other", "manual")
        backends = ("auto", "cpu", "cuda")
        stems.addItems(
            [
                "原曲 · 本地频谱分析",
                "Demucs · 鼓组",
                "Demucs · 贝斯",
                "Demucs · 人声",
                "Demucs · 其他乐器",
                "手动 BPM · 弱节拍歌曲",
            ]
        )
        devices.addItems(["自动", "CPU", "CUDA"])
        stems.setCurrentIndex(keys.index(self.stem))
        devices.setCurrentIndex(backends.index(self.device))
        form.addRow("分析音轨", stems)
        form.addRow("Demucs 设备", devices)
        from .studio import box

        manual = box(40, 300, self.manual_bpm, " BPM", True)

        def mode():
            manual.setEnabled(keys[stems.currentIndex()] == "manual")
            devices.setEnabled(keys[stems.currentIndex()] not in ("mix", "manual"))

        stems.currentIndexChanged.connect(mode)
        mode()
        form.addRow("手动速度", manual)
        form.addRow(
            QLabel(
                "对下一次导入和批处理生效，谱包保留完整原曲。\nDemucs 需要独立安装，首次运行可能联网下载模型。"
            )
        )
        if self.project:
            cfg = current(self)
            parts = sections(self.project.events, self.project.duration)
            changes = tempo_map(self.project.events, self.project.duration, cfg.bpm)
            form.addRow(
                "原曲段落",
                QLabel("   ".join(f"{t}s {name}" for t, name in parts[:5]) or "—"),
            )
            form.addRow(
                "候选变速",
                QLabel(
                    "   ".join(f"第 {bar} 小节 {bpm}" for bar, bpm in changes[:4])
                    or "速度稳定"
                ),
            )
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(dialog.accept)
        controls.rejected.connect(dialog.reject)
        form.addRow(controls)
        if dialog.exec():
            self.stem = keys[stems.currentIndex()]
            self.device = backends[devices.currentIndex()]
            self.manual_bpm = manual.value()
            self.status.setText("下次导入使用 " + stems.currentText())

    def batch(self):
        files = QFileDialog.getOpenFileNames(self, "批量选择媒体")[0]
        if not files:
            return
        folder = QFileDialog.getExistingDirectory(self, "选择输出目录")
        if folder:
            BatchDialog(self, files, folder, current(self)).exec()

    def try_demo(self):
        if not self.demo_tmp:
            self.demo_tmp = tempfile.TemporaryDirectory()
        path = Path(self.demo_tmp.name) / "Orbit.wav"
        synthesize(path)
        self.load(str(path))

    def base(self):
        source = self.project.source
        if self.demo_tmp and source.parent == Path(self.demo_tmp.name):
            return Path.home() / source.name
        if source.suffix.lower() == ".mdm":
            return source.with_name(source.stem + "-edit.mdm")
        return source

    @property
    def dirty(self):
        return self.isWindowModified()

    @dirty.setter
    def dirty(self, modified):
        self.setWindowModified(modified)
        if hasattr(self, "save_file"):
            self.save_file.setText("保存工程 •" if modified else "保存工程")

    def draft_settings(self):
        cfg = current(self)
        cfg.unapplied = self.pending()
        return cfg

    def save_project(self):
        """Return success so a cancelled or failed save always aborts navigation."""
        if self.worker or self.project is None:
            return False
        name = QFileDialog.getSaveFileName(
            self,
            "保存便携工程",
            str(self.document_path or self.base().with_suffix(".mdc")),
            "MuseDashCustom (*.mdc)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )[0]
        if not name:
            return False
        try:
            path = Path(name)
            if path.suffix.lower() != ".mdc":
                path = Path(name + ".mdc")
            if (
                path.exists()
                and QMessageBox.question(
                    self,
                    "确认覆盖工程",
                    f"替换 {path}？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return False
            if self.recovery.path and path.resolve() == self.recovery.path.resolve():
                raise ValueError("请选择独立于恢复副本的工程路径")
            save_session(path, self.project, self.draft_settings(), self.charts)
        except Exception as exc:
            self.status.setText(f"工程未保存 · {exc}")
            return False
        self.document_path = path
        self.status.setText(f"工程已保存   ·   {path}")
        self.dirty = False
        return True

    def listen_demo(self):
        if self.worker or self.project is None:
            return
        if getattr(self, "demo_player", None):
            if self.demo_player.isPlaying():
                self.demo_player.stop()
                self.status.setText("试听已停止")
                return
            self.demo_player.setSource(QUrl())
        if self.player:
            self.player.pause()
        self.begin(
            Preview(self.project, current(self)),
            self.preview_ready,
            "正在准备选曲片段…",
        )

    def preview_ready(self):
        job = self.finish()
        if job.error:
            self.status.setText(job.error)
            return
        self.play_demo(job.file)

    def audio_ready(self):
        job = self.finish()
        if job.error:
            self.status.setText(job.error + " · 仍可编辑和导出")
            return
        self.audio_verified = True
        if job.preview:
            self.play_demo(job.preview)
        else:
            self.toggle()

    def play_demo(self, file):
        if not self.audio_verified:
            self.begin(AudioProbe(file), self.audio_ready, "正在探测默认音频输出…")
            return
        if not getattr(self, "demo_player", None):
            self.demo_player = QMediaPlayer(self)
            self.demo_audio = QAudioOutput(self)
            self.demo_player.setAudioOutput(self.demo_audio)
            self.demo_player.errorOccurred.connect(
                lambda *_: self.status.setText(self.demo_player.errorString())
            )
            self.demo_player.playbackStateChanged.connect(self.demo_state)
        self.demo_audio.setVolume(self.volume.value() / 100)
        self.demo_player.setSource(QUrl.fromLocalFile(str(file)))
        self.demo_player.play()

    def demo_state(self):
        playing = self.demo_player.isPlaying()
        self.preview_button.setText("停止试听" if playing else "试听选曲片段")
        if playing:
            self.status.setText("正在试听导出片段")
        elif self.status.text() == "正在试听导出片段":
            self.status.setText("试听结束")

    def playback_options(self, *args):
        if getattr(self, "demo_audio", None):
            self.demo_audio.setVolume(self.volume.value() / 100)
        if self.player:
            self.player.setPlaybackRate(0.5 + self.rate.currentIndex() * 0.25)
            self.output.setVolume(self.volume.value() / 100)
            self.tick.setVolume(self.volume.value() / 150)

    def begin(self, worker, done, message):
        self.worker = worker
        self.set_busy(True)
        self.status.setText(message)
        worker.progress.connect(self.show_progress)
        worker.finished.connect(done)
        worker.start()

    def show_progress(self, message):
        if self.worker and not self.worker.isInterruptionRequested():
            self.status.setText(message)

    def finish(self):
        worker = self.worker
        self.worker = None
        self.set_busy(False)
        return worker

    def cancel_task(self):
        if self.worker:
            self.worker.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.status.setText("正在取消并清理临时文件…")

    def set_busy(self, busy):
        self.body.setEnabled(not busy and self.project is not None)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)

        for widget in (
            self.open,
            self.analysis_button,
            self.batch_button,
            self.new_button,
            self.try_button,
        ):
            widget.setEnabled(not busy)
        self.save_file.setEnabled(not busy and self.project is not None)

    def signature(self):
        cfg = current(self)
        return (
            cfg.style,
            cfg.density,
            cfg.features,
            cfg.pulse,
            (cfg.first, cfg.bpm) if cfg.pulse else None,
        )

    def pending(self):
        return self.applied is not None and self.applied != self.signature()

    def show_pending(self):
        pending = self.pending()
        self.apply_button.setText(
            "应用待生效设置并重新生成" if pending else "应用风格并重新生成"
        )
        self.apply_hint.setVisible(pending)

    def mark(self, *args):
        self.dirty = True
        self.recovery.modified()
        self.show_pending()

    def confirm(self):
        if not self.dirty:
            return True
        button = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "工程有未保存的改动",
            "是否保存当前工程？导出的 .mdm 不包含完整编辑状态。",
            button.Save | button.Discard | button.Cancel,
            button.Cancel,
        )
        if answer == button.Save:
            return self.save_project()
        return answer == button.Discard

    def choose(self):
        file = QFileDialog.getOpenFileName(
            self, "打开媒体、.mdc 工程或本工具生成的 .mdm"
        )[0]
        if file:
            self.load(file)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.load(event.mimeData().urls()[0].toLocalFile())

    def load(self, file):
        if self.recovery.worker:
            self.status.setText("恢复副本正在写入，请稍后再打开文件")
            return
        if self.worker or not self.confirm():
            return
        if self.player:
            self.player.stop()
        if getattr(self, "demo_player", None):
            self.demo_player.setSource(QUrl())
        self.begin(
            Loader(file, self.stem, self.device, self.manual_bpm),
            self.ready,
            "正在读取媒体…",
        )

    def ready(self):
        job = self.finish()
        if job.error:
            self.status.setText(job.error)
            self.body.setEnabled(bool(self.project))
            job.tmp.cleanup()
            return
        if self.player:
            self.player.setSource(QUrl())
        if self.session:
            self.session.cleanup()
        self.recovery.reset()
        self.session = job.tmp
        self.project = job.project
        self.document_path = (
            self.project.source
            if self.project.source.suffix.lower() == ".mdc"
            else None
        )
        self.tapper = TapTempo()
        self.parts = sections(self.project.events, self.project.duration)
        if self.project.saved is None:
            self.project.settings.features = tuple(FEATURES)
            self.project.settings.style = "phrases"
        restore(self, self.project.settings)
        self.future.clear()
        self.history.clear()
        self.pages.setCurrentWidget(self.body)
        self.save_file.setEnabled(True)
        self.last_ms = 0
        self.seek.setRange(0, int(self.project.duration * 1000))
        self.seek.setValue(0)
        self.navigation.restore(self.project.markers)
        self.show_cover()
        self.body.setEnabled(True)
        if self.project.saved is None:
            self.generate()
        else:
            self.charts = self.project.saved.copy()
            self.applied = () if self.project.settings.unapplied else self.signature()
            self.refresh()
            self.status.setText(
                "已读入谱包，未包含的难度将自动生成并默认排除"
                if self.project.source.suffix.lower() == ".mdm"
                else "已恢复工程及手动编辑"
            )
        self.overview.update()
        self.dirty = False

    def show_cover(self):
        self.cover.setPixmap(
            QPixmap(str(self.project.folder / "cover.png")).scaled(
                88,
                88,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def pick_cover(self):
        path = QFileDialog.getOpenFileName(
            self, "封面", "", "图片 (*.png *.jpg *.jpeg *.webp)"
        )[0]
        if path:
            try:
                artwork(self.project.folder, None, path)
                self.show_cover()
                self.mark()
            except Exception as e:
                self.status.setText(str(e))

    def tap_bpm(self):
        bpm = self.tapper.tap(time.monotonic())
        if bpm is not None:
            self.bpm.setValue(bpm)
            self.status.setText(f"敲击估算 {bpm:g} BPM · 手动铺拍需在制谱页应用")
        else:
            self.status.setText(
                f"跟随音乐匀速敲击至少四次 · 已记录 {len(self.tapper.taps)} 次"
            )

    def generate(self):
        cfg = current(self)
        self.charts = {i: self.project.compose(cfg, i) for i in LEVELS}
        self.applied = self.signature()
        self.history.clear()
        self.future.clear()
        self.status.setText(
            f"已生成三档 · 检出 {len(self.project.spans)} 段延音候选 · 用长按或连打笔刷拖出持续时间"
        )
        self.refresh()

    def reset(self):
        if (self.history or self.project.saved is not None) and QMessageBox.question(
            self, "重新生成", "清除三档手动编辑？"
        ) != QMessageBox.StandardButton.Yes:
            if self.sender() is self.special:
                self.special.toggle()
            return
        try:
            self.generate()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.project.saved = None
        self.mark()

    def shift(self, value):
        delta = (value - self.last_offset) / 1000

        def moved(notes):
            return [(t + delta, track_lane, c) for t, track_lane, c in notes]

        self.charts = {i: moved(v) for i, v in self.charts.items()}
        self.history = [(i, moved(v)) for i, v in self.history]
        self.future = [(i, moved(v)) for i, v in self.future]
        self.last_offset = value
        self.mark()
        self.refresh()

    def notes(self):
        return self.charts.get(self.level.currentIndex() + 1, [])

    def refresh(self):
        self.show_pending()
        self.track.timeline = Timeline(self.notes())
        self.count.setText(summary(self.notes()))
        self.count.setToolTip("双押、长按与连打均按一组统计")
        self.track.drag = None
        self.track.update()

    def snap_grid(self):
        cfg = current(self)
        grid = (
            self.project.grid(cfg, self.level.currentIndex() + 1)
            if cfg.variable and self.project
            else BeatGrid(cfg.bpm)
        )
        return (
            grid,
            (cfg.first if cfg.pulse else cfg.start) + cfg.offset / 1000,
            (0, 12, 24, 48)[self.snap.currentIndex()],
        )

    def snap_time(self, t):
        if not self.snap.currentIndex():
            return t
        grid, origin, step = self.snap_grid()
        return grid.snap(t - origin, step) + origin

    def draw_range(self, a, b, lane, code, obj):
        try:
            notes = [n for n in self.notes() if n not in obj]
            self.commit_notes(change(notes, a, lane, code, self.project.duration, b))
        except ValueError as exc:
            self.status.setText(str(exc))

    def edit(self, t, lane, remove):
        code = None if remove else tuple(BRUSHES)[self.tool.currentIndex()]
        try:
            self.commit_notes(
                change(
                    self.notes(),
                    t,
                    lane,
                    code,
                    self.project.duration,
                    t + self.hold_time.value(),
                )
            )
        except ValueError as exc:
            self.status.setText(str(exc))

    def commit_notes(self, new):
        notes = self.notes()
        if notes == new:
            return
        level = self.level.currentIndex() + 1
        self.status.setText("已编辑 · 拖动长按或连打的端点可调整时长")
        self.future.clear()
        self.history.append((level, notes))
        self.history = self.history[-64:]
        self.charts[level] = new
        self.mark()
        self.refresh()

    def undo(self):
        if self.history:
            level, notes = self.history.pop()
            self.future.append((level, self.charts[level]))
            self.charts[level] = notes
            self.level.setCurrentIndex(level - 1)
            self.mark()
            self.refresh()

    def redo(self):
        if self.future:
            level, notes = self.future.pop()
            self.history.append((level, self.charts[level]))
            self.charts[level] = notes
            self.level.setCurrentIndex(level - 1)
            self.mark()
            self.refresh()

    def toggle(self):
        if not self.project or self.worker:
            return
        if not self.audio_verified:
            self.begin(AudioProbe(), self.audio_ready, "正在探测默认音频输出…")
            return
        if getattr(self, "demo_player", None):
            self.demo_player.stop()
        if self.player is None:
            self.player = QMediaPlayer(self)
            self.output = QAudioOutput(self)
            self.player.setAudioOutput(self.output)
            self.tick = QSoundEffect(self)
            self.sound_tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            click = Path(self.sound_tmp.name) / "hit.wav"
            t = np.arange(1800) / 44100
            with wave.open(str(click), "wb") as f:
                f.setparams((1, 2, 44100, 0, "NONE", ""))
                f.writeframes(
                    (26000 * np.sin(2 * np.pi * 1200 * t) * np.exp(-95 * t))
                    .astype("<i2")
                    .tobytes()
                )
            self.tick.setSource(QUrl.fromLocalFile(str(click)))
            self.playback_options()
            self.player.playbackStateChanged.connect(
                lambda *_: self.play.setText(
                    "Ⅱ  暂停" if self.player.isPlaying() else "▶  播放"
                )
            )
            self.player.positionChanged.connect(self.position)
            self.player.errorOccurred.connect(
                lambda *_: self.status.setText(self.player.errorString())
            )
        if self.player.source().isEmpty():
            start = self.seek.value()
            self.player.setSource(
                QUrl.fromLocalFile(str(self.project.folder / "music.ogg"))
            )
            self.player.setPosition(start)
        self.update_loop()
        if self.player.isPlaying():
            self.player.pause()
        else:
            span = self.navigation.state.span
            if (
                self.loop.isChecked()
                and span
                and not span[0] <= self.seek.value() < span[1]
            ):
                self.player.setPosition(span[0])
            self.player.play()

    def position(self, ms):
        span = self.navigation.state.span
        if (
            span
            and self.loop.isChecked()
            and self.player
            and self.player.isPlaying()
            and ms >= span[1]
            and not self.seek.isSliderDown()
        ):
            self.last_ms = span[0]
            self.player.setPosition(span[0])
            return
        if (
            self.hit.isChecked()
            and self.player
            and self.player.isPlaying()
            and 0 < ms - self.last_ms < 200
            and self.track.timeline.hit(self.last_ms, ms)
        ):
            self.tick.play()
        self.last_ms = ms
        self.overview.update()
        if not self.seek.isSliderDown():
            self.seek.blockSignals(True)
            self.seek.setValue(ms)
            self.seek.blockSignals(False)
            self.clock.setText(f"{ms / 1000:.2f} s")
            self.track.update()

    def scrub(self, ms):
        self.last_ms = ms
        if self.player:
            self.player.setPosition(ms)
        self.track.update()
        self.clock.setText(f"{ms / 1000:.2f} s")

    def preflight(self):
        cfg = current(self)
        try:
            _, _, report = self.project.prepare(cfg, self.charts)
        except ValueError as exc:
            self.status.setText(f"无法导出 · {exc}")
            return
        text = f"导出时长 {cfg.check(self.project.duration):.2f} 秒   ·   {cfg.bpm:g} BPM   ·   {cfg.scene}"
        if self.pending():
            report.append("有未应用的制谱设置。导出将使用时间轴上的谱面。")
        QMessageBox.information(self, "导出预检", text + "\n\n" + "\n".join(report))

    def export(self):
        if self.worker or not self.project:
            return
        try:
            current(self).check(self.project.duration)
        except ValueError as exc:
            self.status.setText(f"无法导出 · {exc}")
            return
        if self.pending():
            button = QMessageBox.StandardButton
            if (
                QMessageBox.question(
                    self,
                    "制谱设置尚未应用",
                    "继续导出当前手动谱面？选择取消后可在制谱页应用新设置。",
                    button.Yes | button.Cancel,
                    button.Cancel,
                )
                != button.Yes
            ):
                return
        path = self.base().with_suffix(".mdm")
        if self.destination.currentIndex():
            path = Path(self.destination.currentText()) / path.name
        else:
            name = QFileDialog.getSaveFileName(
                self,
                "保存谱包",
                str(path),
                "CustomAlbums (*.mdm)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )[0]
            if not name:
                return
            path = Path(name).with_suffix(".mdm")
        replace = path.exists()
        if (
            replace
            and QMessageBox.question(self, "确认覆盖", f"覆盖 {path}？")
            != QMessageBox.StandardButton.Yes
        ):
            return
        if self.player:
            self.player.pause()
        self.begin(
            Exporter(self.project, path, current(self), self.charts, replace),
            self.exported,
            "正在准备导出…",
        )

    def exported(self):
        job = self.finish()
        if job.error:
            self.status.setText(job.error)
        else:
            hint = " · 工程有未保存的改动，按 Ctrl+S 保存" if self.dirty else ""
            self.status.setText(f"已校验并导出 {job.path}{hint}")

    def closeEvent(self, event):
        if self.worker or self.recovery.worker:
            self.status.setText("任务正在执行，完成后可关闭窗口")
            event.ignore()
            return
        if not self.confirm():
            event.ignore()
            return
        if self.player:
            self.player.setSource(QUrl())
        if getattr(self, "demo_player", None):
            self.demo_player.setSource(QUrl())
        self.recovery.reset()
        if self.session:
            self.session.cleanup()
        event.accept()


def run():
    app = QApplication(sys.argv)
    window = Editor()
    window.show()
    return app.exec()
