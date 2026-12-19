"""Desktop editor. The worker owns conversion, the main thread owns all Qt views."""

import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QUrl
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
from .chart import LEVELS, arrange
from .demo import synthesize
from .session import save_session
from .studio import STYLES, build, current, restore


class Loader(QThread):
    def __init__(self, file, stem, device):
        super().__init__()
        self.file = file
        self.stem, self.device = stem, device
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = None
        self.error = ""

    def run(self):
        try:
            self.project = Project(
                self.file, self.tmp.name, stem=self.stem, device=self.device
            )
        except Exception as e:
            self.error = str(e)


class Exporter(QThread):
    def __init__(self, project, path, settings, charts, replace):
        super().__init__()
        self.project = project
        self.path = path
        self.settings = settings
        self.charts = charts
        self.replace = replace
        self.error = ""

    def run(self):
        try:
            self.project.export(
                self.path,
                settings=self.settings,
                charts=self.charts,
                overwrite=self.replace,
            )
        except Exception as exc:
            self.error = str(exc)


class Track(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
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
            for t, track_lane, kind in self.editor.notes():
                if track_lane != lane:
                    continue
                if kind == "0F":
                    if held is None:
                        held = t
                    else:
                        p.fillRect(
                            pos(held), y - 4, pos(t) - pos(held), 8, QColor(color)
                        )
                        held = None
                if not start <= t <= start + self.span:
                    continue
                r = 10 if kind == "04" else 7
                p.setBrush(QColor(color))
                if kind == "0H":
                    p.fillRect(pos(t) - 9, y - 9, 18, 18, QColor("#ffe565"))
                else:
                    p.drawEllipse(pos(t) - r, y - r, 2 * r, 2 * r)
        p.setPen(QColor("#ffffff"))
        p.drawLine(self.width() // 4, 0, self.width() // 4, self.height())
        p.end()

    def mousePressEvent(self, event):
        t = self.time(event.position().x())
        lane = 11 if event.position().y() < self.height() * 0.56 else 12
        self.editor.edit(t, lane, event.button() == Qt.MouseButton.RightButton)


class Editor(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MuseDashCustom   /   制谱工作室")
        self.resize(940, 610)
        self.setAcceptDrops(True)
        self.project = self.worker = self.session = None
        self.charts = {}
        self.history = []
        self.dirty = False
        self.player = None
        self.last_offset = 0
        self.future = []
        self.demo_tmp = None
        self.tick = None
        self.last_ms = 0
        self.stem = "mix"
        self.device = "auto"
        build(self, Track)
        self.loop.toggled.connect(self.update_loop)

    def update_loop(self):
        if self.player:
            self.player.setLoops(-1 if self.loop.isChecked() else 1)

    def analysis_options(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("分析选项")
        form = QFormLayout(dialog)
        stems = QComboBox()
        devices = QComboBox()
        keys = ("mix", "drums", "bass", "vocals", "other")
        backends = ("auto", "cpu", "cuda")
        stems.addItems(
            [
                "原曲 · 本地频谱分析",
                "Demucs · 鼓组",
                "Demucs · 贝斯",
                "Demucs · 人声",
                "Demucs · 其他乐器",
            ]
        )
        devices.addItems(["自动", "CPU", "CUDA"])
        stems.setCurrentIndex(keys.index(self.stem))
        devices.setCurrentIndex(backends.index(self.device))
        form.addRow("分析音轨", stems)
        form.addRow("Demucs 设备", devices)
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

    def save_project(self):
        name = QFileDialog.getSaveFileName(
            self,
            "保存便携工程",
            str(self.base().with_suffix(".mdc")),
            "MuseDashCustom (*.mdc)",
        )[0]
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".mdc":
            path = path.with_suffix(".mdc")
            if (
                path.exists()
                and QMessageBox.question(self, "覆盖工程", str(path))
                != QMessageBox.StandardButton.Yes
            ):
                return
        try:
            save_session(path, self.project, current(self), self.charts)
            self.status.setText(f"工程已保存   ·   {path}")
            self.dirty = False
        except Exception as exc:
            self.status.setText(str(exc))

    def listen_demo(self):
        if getattr(self, "demo_player", None) and self.demo_player.isPlaying():
            self.demo_player.stop()
            self.status.setText("试听已停止")
            return
        try:
            if self.player:
                self.player.pause()
            if not getattr(self, "demo_player", None):
                self.demo_player = QMediaPlayer(self)
                self.demo_audio = QAudioOutput(self)
                self.demo_player.setAudioOutput(self.demo_audio)
            self.demo_player.setSource(QUrl())
            with tempfile.TemporaryDirectory() as tmp:
                _, demo = render_song(
                    self.project.folder, Path(tmp), current(self), self.project.duration
                )
                file = self.project.folder / "listen.ogg"
                file.write_bytes(demo.read_bytes())
            self.demo_audio.setVolume(self.volume.value() / 100)
            self.demo_player.setSource(QUrl.fromLocalFile(str(file)))
            self.demo_player.play()
            self.status.setText("正在试听导出片段，再次点击可停止")
        except Exception as exc:
            self.status.setText(str(exc))

    def playback_options(self, *args):
        if self.player:
            self.player.setPlaybackRate(0.5 + self.rate.currentIndex() * 0.25)
            self.output.setVolume(self.volume.value() / 100)
            self.tick.setVolume(self.volume.value() / 150)

    def set_busy(self, busy):
        for widget in (
            self.open,
            self.analysis_button,
            self.batch_button,
            self.new_button,
            self.try_button,
        ):
            widget.setEnabled(not busy)
        self.save_file.setEnabled(not busy and self.project is not None)

    def mark(self, *args):
        self.dirty = True

    def confirm(self):
        return (
            not self.dirty
            or QMessageBox.question(self, "尚未导出", "放弃当前未导出的改动？")
            == QMessageBox.StandardButton.Yes
        )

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
        if self.worker or not self.confirm():
            return
        if self.player:
            self.player.stop()
        self.set_busy(True)
        if getattr(self, "demo_player", None):
            self.demo_player.setSource(QUrl())
        self.body.setEnabled(False)
        self.status.setText("正在转码并分析节拍…")
        self.worker = Loader(file, self.stem, self.device)
        self.worker.finished.connect(self.ready)
        self.worker.start()

    def ready(self):
        job = self.worker
        self.worker = None
        self.set_busy(False)
        if job.error:
            self.status.setText(job.error)
            self.body.setEnabled(bool(self.project))
            job.tmp.cleanup()
            return
        if self.player:
            self.player.setSource(QUrl())
        if self.session:
            self.session.cleanup()
        self.session = job.tmp
        self.project = job.project
        self.parts = sections(self.project.events, self.project.duration)
        restore(self, self.project.settings)
        self.future.clear()
        self.history.clear()
        self.pages.setCurrentWidget(self.body)
        self.save_file.setEnabled(True)
        self.last_ms = 0
        self.seek.setRange(0, int(self.project.duration * 1000))
        self.seek.setValue(0)
        self.show_cover()
        self.body.setEnabled(True)
        if self.project.saved is None:
            self.generate()
        else:
            self.charts = self.project.saved.copy()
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

    def generate(self):
        self.charts = {
            i: arrange(
                self.project.events,
                self.project.duration,
                i,
                self.offset.value(),
                self.special.isChecked(),
                self.density.value(),
                STYLES[self.style_box.currentIndex()],
            )
            for i in LEVELS
        }
        self.history.clear()
        self.future.clear()
        self.status.setText("三档已生成。正偏移延后音符，BPM 仅调整小节网格。")
        self.refresh()

    def reset(self):
        if (self.history or self.project.saved is not None) and QMessageBox.question(
            self, "重新生成", "清除三档手动编辑？"
        ) != QMessageBox.StandardButton.Yes:
            if self.sender() is self.special:
                self.special.toggle()
            return
        self.generate()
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
        self.count.setText(f"{len(self.notes())} 个事件")
        self.track.update()

    def edit(self, t, lane, remove):
        if not 0 <= t < self.project.duration:
            return
        notes = self.notes()
        level = self.level.currentIndex() + 1
        new = notes.copy()
        if remove:
            near = [n for n in notes if n[1] == lane and abs(n[0] - t) < 0.1]
            if not near:
                return
            note = min(near, key=lambda n: abs(n[0] - t))
            if note[2] == "0F":
                holds = [n for n in notes if n[2] == "0F"]
                new.remove(holds[holds.index(note) ^ 1])
            new.remove(note)
        else:
            if any(abs(n[0] - t) < 0.1 for n in notes):
                return
            if sum(1 for n in notes if n[2] == "0F" and n[0] < t) % 2:
                return
            code = ("01", "04", "0F", "0H")[self.tool.currentIndex()]
            if code == "0H":
                lane = 12
            if code == "0F":
                if t + 0.5 >= self.project.duration or any(
                    t < n[0] < t + 0.6 for n in notes
                ):
                    return
                new.append((t + 0.5, lane, code))
            new.append((t, lane, code))
            new.sort()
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
        self.player.setLoops(-1 if self.loop.isChecked() else 1)
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def position(self, ms):
        if (
            self.hit.isChecked()
            and self.player
            and self.player.isPlaying()
            and 0 < ms - self.last_ms < 200
            and any(self.last_ms < t * 1000 <= ms for t, _, _ in self.notes())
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
        if self.player:
            self.player.setPosition(ms)
        self.track.update()
        self.clock.setText(f"{ms / 1000:.2f} s")

    def export(self):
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
        self.set_busy(True)
        self.body.setEnabled(False)
        self.status.setText("正在处理音频并校验谱包…")
        self.worker = Exporter(self.project, path, current(self), self.charts, replace)
        self.worker.finished.connect(self.exported)
        self.worker.start()

    def exported(self):
        job = self.worker
        self.worker = None
        self.set_busy(False)
        self.body.setEnabled(True)
        if job.error:
            self.status.setText(job.error)
        else:
            self.status.setText(f"已校验并导出 {job.path}")
            self.dirty = False

    def closeEvent(self, event):
        if self.worker or not self.confirm():
            event.ignore()
            return
        if self.player:
            self.player.setSource(QUrl())
        if getattr(self, "demo_player", None):
            self.demo_player.setSource(QUrl())
        if self.session:
            self.session.cleanup()
        event.accept()


def run():
    app = QApplication(sys.argv)
    window = Editor()
    window.show()
    return app.exec()
