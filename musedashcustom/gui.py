"""Desktop editor. The worker owns conversion, the main thread owns all Qt views."""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .album import Project, artwork
from .chart import LEVELS, arrange
from .steam import locations


class Loader(QThread):
    def __init__(self, file):
        super().__init__()
        self.file = file
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = None
        self.error = ""

    def run(self):
        try:
            self.project = Project(self.file, self.tmp.name)
        except Exception as e:
            self.error = str(e)


def row(layout, *items):
    line = QHBoxLayout()
    for item in items:
        line.addWidget(QLabel(item) if isinstance(item, str) else item)
    layout.addLayout(line)


def button(label, slot):
    b = QPushButton(label)
    b.clicked.connect(slot)
    return b


class Track(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumHeight(172)

    def time(self, x):
        return self.editor.seek.value() / 1000 + (x / self.width() - 0.25) * 6

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#101425"))
        start = self.time(0)
        w = self.width() / 6

        def pos(t):
            return round((t - start) * w)

        p.setPen(QColor("#343b55"))
        for i in range(int(start) - 1, int(start) + 8):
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
                if not start <= t <= start + 6:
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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 22, 25, 22)
        layout.setSpacing(14)
        heading = QLabel("MuseDashCustom")
        heading.setStyleSheet("font-size:26px;font-weight:bold;color:#68ebcf")
        self.open = button("选择音频或视频", self.choose)
        row(layout, heading, "本地制谱   /   CustomAlbums", self.open)
        self.body = QWidget()
        layout.addWidget(self.body)
        fields = QVBoxLayout(self.body)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(14)
        self.cover = QLabel()
        self.cover.setFixedSize(68, 68)
        self.title = QLineEdit()
        self.author = QLineEdit()
        self.author.setPlaceholderText("Unknown")
        self.scene = QComboBox()
        self.scene.addItems([f"scene_0{i}" for i in range(1, 6)])
        row(
            fields,
            self.cover,
            button("换封面", self.pick_cover),
            "曲名",
            self.title,
            "作者",
            self.author,
            self.scene,
        )
        self.level = QComboBox()
        self.level.addItems([f"{v[0]}  ★{v[1]}" for v in LEVELS.values()])
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(40, 300)
        self.offset = QSpinBox()
        self.offset.setRange(-5000, 5000)
        self.offset.setSuffix(" ms")
        self.special = QCheckBox("实验性长按与齿轮")
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.track = Track(self)
        self.level.currentIndexChanged.connect(self.refresh)
        self.offset.valueChanged.connect(self.shift)
        self.special.clicked.connect(self.reset)
        row(
            fields,
            "预览",
            self.level,
            "BPM",
            self.bpm,
            "音符偏移",
            self.offset,
            self.special,
        )
        fields.addWidget(self.track, 1)
        self.clock = QLabel("0.00 s")
        self.play = button("播放 / 暂停", self.toggle)
        self.play.setShortcut("Space")
        row(fields, self.play, self.seek, self.clock)
        self.seek.valueChanged.connect(self.scrub)
        self.count = QLabel()
        row(
            fields,
            "左键添加 · 右键删除 · 白线为当前时间",
            self.count,
            button("撤销", self.undo),
            button("重新生成", self.reset),
        )
        self.destination = QComboBox()
        self.destination.addItem("另存为…")
        self.destination.addItems(list(map(str, locations())))
        self.save = button("导出三档 .mdm", self.export)
        self.save.setObjectName("save")
        row(fields, "输出位置", self.destination, self.save)
        self.status = QLabel("拖入一首歌开始。音频仅在本机处理。")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.body.setEnabled(False)
        self.setStyleSheet("""
        QWidget{background:#191e33;color:#edf0ff;font-size:14px}
        QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton{background:#2a324d;border:1px solid #404b69;border-radius:7px;padding:8px}
        QPushButton:hover{background:#435074}
        QPushButton#save{background:#65e7c9;color:#122336;font-weight:bold}
        QWidget:disabled{color:#8991a8}
        QSlider::groove:horizontal{height:5px;background:#424e6f}
        QSlider::handle:horizontal{width:14px;margin:-5px 0;border-radius:7px;background:#63e8cd}
        """)
        for signal in (
            self.title.textEdited,
            self.author.textEdited,
            self.scene.activated,
            self.bpm.valueChanged,
        ):
            signal.connect(self.mark)

    def mark(self, *args):
        self.dirty = True

    def confirm(self):
        return (
            not self.dirty
            or QMessageBox.question(self, "尚未导出", "放弃当前未导出的改动？")
            == QMessageBox.StandardButton.Yes
        )

    def choose(self):
        file = QFileDialog.getOpenFileName(self, "选择音乐或视频")[0]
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
        self.open.setEnabled(False)
        self.body.setEnabled(False)
        self.status.setText("正在转码并分析节拍…")
        self.worker = Loader(file)
        self.worker.finished.connect(self.ready)
        self.worker.start()

    def ready(self):
        job = self.worker
        self.worker = None
        self.open.setEnabled(True)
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
        self.title.setText(self.project.title)
        self.author.setText(self.project.author)
        self.bpm.setValue(self.project.bpm)
        self.history.clear()
        self.offset.blockSignals(True)
        self.offset.setValue(0)
        self.offset.blockSignals(False)
        self.last_offset = 0
        self.seek.setRange(0, int(self.project.duration * 1000))
        self.seek.setValue(0)
        self.show_cover()
        self.body.setEnabled(True)
        self.generate()
        self.dirty = False

    def show_cover(self):
        self.cover.setPixmap(
            QPixmap(str(self.project.folder / "cover.png")).scaled(68, 68)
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
            )
            for i in LEVELS
        }
        self.history.clear()
        self.status.setText("三档已生成。正偏移延后音符，BPM 仅调整小节网格。")
        self.refresh()

    def reset(self):
        if (
            self.history
            and QMessageBox.question(self, "重新生成", "清除三档手动编辑？")
            != QMessageBox.StandardButton.Yes
        ):
            if self.sender() is self.special:
                self.special.toggle()
            return
        self.generate()
        self.mark()

    def shift(self, value):
        delta = (value - self.last_offset) / 1000

        def moved(notes):
            return [(t + delta, track_lane, c) for t, track_lane, c in notes]

        self.charts = {i: moved(v) for i, v in self.charts.items()}
        self.history = [(i, moved(v)) for i, v in self.history]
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
            new.append((t, lane, "01"))
            new.sort()
        self.history.append((level, notes))
        self.history = self.history[-64:]
        self.charts[level] = new
        self.mark()
        self.refresh()

    def undo(self):
        if self.history:
            level, notes = self.history.pop()
            self.charts[level] = notes
            self.level.setCurrentIndex(level - 1)
            self.mark()
            self.refresh()

    def toggle(self):
        if self.player is None:
            self.player = QMediaPlayer(self)
            self.output = QAudioOutput(self)
            self.player.setAudioOutput(self.output)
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
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def position(self, ms):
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
        path = self.project.source.with_suffix(".mdm")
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
        try:
            self.project.export(
                path,
                title=self.title.text(),
                author=self.author.text(),
                scene=self.scene.currentText(),
                bpm=self.bpm.value(),
                charts=self.charts,
                overwrite=replace,
            )
            self.status.setText(f"已校验并导出 {path}")
            self.dirty = False
        except Exception as e:
            self.status.setText(str(e))

    def closeEvent(self, event):
        if self.worker or not self.confirm():
            event.ignore()
            return
        if self.player:
            self.player.setSource(QUrl())
        if self.session:
            self.session.cleanup()
        event.accept()


def run():
    app = QApplication(sys.argv)
    window = Editor()
    window.show()
    return app.exec()
