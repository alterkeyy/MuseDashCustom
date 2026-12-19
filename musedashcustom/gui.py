"""Desktop editor. The worker owns conversion, the main thread owns all Qt views."""

import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QSoundEffect
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QWidget,
)

from .album import Project
from .analysis import sections, tempo_map
from .artwork import attachment, picture, replace_cover
from .audio import render_preview
from .batch import BatchDialog
from .chart import LEVELS
from .demo import synthesize
from .doctor import audio_status
from .feedback import CheckBox
from .gameplay import BRUSHES, change, summary
from .guide import export_guide
from .imports import collect, excerpt
from .outputs import fingerprint, portable_stem
from .recovery import Recovery
from .review import Review
from .session import FEATURES, save_session
from .studio import build, current, resize_layout, restore
from .tasks import checkpoint, controlled
from .timeline import Timeline
from .timing import BeatGrid, TapTempo
from .track import Track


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
    def __init__(self, file, stem, device, manual_bpm, track=1, window=None):
        super().__init__()
        self.file = file
        self.input_track = track
        self.window = window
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
            track=self.input_track,
            window=self.window,
        )
        checkpoint()


class Exporter(MediaWorker):
    def __init__(self, project, path, settings, charts, expected, guide_level=None):
        super().__init__()
        self.project = project
        self.path = path
        self.settings = settings
        self.charts = charts
        self.expected = expected
        self.guide_level = guide_level

    def process(self):
        if self.guide_level is not None:
            export_guide(
                self.project,
                self.path,
                self.settings,
                self.charts,
                self.guide_level,
                overwrite=self.expected is not None,
                expected=self.expected,
            )
            return
        self.project.export(
            self.path,
            settings=self.settings,
            charts=self.charts,
            overwrite=self.expected is not None,
            expected=self.expected,
        )


class CoverChange(MediaWorker):
    def __init__(self, project, path):
        super().__init__()
        self.project = project
        self.path = path

    def process(self):
        checkpoint("正在处理封面…")
        if self.path == "embedded":
            data = attachment(self.project.source, self.project.cover_index)
        elif self.path == "wave":
            data = self.project.wave_cover
        else:
            data = picture(self.path)
        replace_cover(self.project.folder, data)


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
            demo = render_preview(
                self.project.folder, Path(tmp), self.settings, self.project.duration
            )
            checkpoint()
            demo.replace(self.file)


class Editor(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MuseDashCustom   /   制谱工作室[*]")
        self.document_path = None
        self.document_token = None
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
        self.input_track = 1
        self.source_window = None
        self.manual_bpm = 120
        self.tapper = TapTempo()
        self.stem = "mix"
        self.device = "auto"
        build(self, Track)
        self.recovery = Recovery(self)
        self.save_copy = QShortcut("Ctrl+Shift+S", self.body)
        self.save_copy.activated.connect(lambda: self.save_project(save_as=True))
        self.save_file.setToolTip("Ctrl+S 保存 · Ctrl+Shift+S 另存为")
        self.loop.toggled.connect(self.update_loop)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "volume_caption"):
            resize_layout(self)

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
        from .studio import box

        number = box(1, 99, self.input_track)
        form.addRow("输入音轨序号", number)
        form.addRow("分析声部", stems)
        form.addRow("Demucs 设备", devices)
        manual = box(40, 300, self.manual_bpm, " BPM", True)

        def mode():
            manual.setEnabled(keys[stems.currentIndex()] == "manual")
            devices.setEnabled(keys[stems.currentIndex()] not in ("mix", "manual"))

        stems.currentIndexChanged.connect(mode)
        mode()
        form.addRow("手动速度", manual)
        clip = CheckBox("仅导入指定片段")
        clip.setChecked(self.source_window is not None)
        form.addRow(clip)
        start, length = self.source_window or (0, 180)
        clip_start = QLineEdit(str(start))
        clip_length = QLineEdit(str(length))
        row = QHBoxLayout()
        for field, name in ((clip_start, "起点"), (clip_length, "时长")):
            field.setAccessibleName(name)
            field.setPlaceholderText("分:秒")
            field.setMaxLength(32)
            field.setEnabled(clip.isChecked())
            clip.toggled.connect(field.setEnabled)
            row.addWidget(field)
        form.addRow("起点 / 时长", row)
        warning = QLabel("可填秒数或时:分:秒。导入最长 20 分钟。")
        warning.setWordWrap(True)
        form.addRow(warning)
        form.addRow(
            QLabel(
                "对之后的媒体和批处理生效，只打包已导入的音频。\nDemucs 需要独立安装，首次运行可能联网下载模型。"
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

        def apply():
            try:
                self.source_window = (
                    excerpt(clip_start.text(), clip_length.text())
                    if clip.isChecked()
                    else None
                )
            except ValueError as error:
                warning.setText(str(error))
                return
            dialog.accept()

        controls.accepted.connect(apply)
        controls.rejected.connect(dialog.reject)
        form.addRow(controls)
        if dialog.exec():
            self.stem = keys[stems.currentIndex()]
            self.device = backends[devices.currentIndex()]
            self.manual_bpm = manual.value()
            self.input_track = number.value()
            self.analysis_button.setText(
                "分析 · 片段" if self.source_window else "分析选项"
            )
            hint = (
                f" · 起点 {self.source_window[0]:g} 秒，时长 {self.source_window[1]:g} 秒"
                if self.source_window
                else ""
            )
            self.status.setText("下次导入使用 " + stems.currentText() + hint)

    def batch(self):
        files = QFileDialog.getOpenFileNames(self, "批量选择媒体")[0]
        if files:
            self.open_inputs(files, force_batch=True)

    def open_inputs(self, paths, *, force_batch=False):
        if self.worker or not paths:
            return
        if len(paths) == 1 and not force_batch and not Path(paths[0]).is_dir():
            self.load(paths[0])
            return
        try:
            files = collect(paths)
        except (OSError, RuntimeError) as exc:
            self.status.setText(f"无法读取目录 · {exc}")
            return
        if not files:
            self.status.setText("当前目录没有支持的媒体文件，仅扫描第一层")
            return
        if self.player:
            self.player.pause()
        if getattr(self, "demo_player", None):
            self.demo_player.stop()
        folder = QFileDialog.getExistingDirectory(
            self, f"为 {len(files)} 首歌曲选择输出目录"
        )
        if folder:
            BatchDialog(self, files, folder, current(self)).exec()

    def try_demo(self):
        if not self.demo_tmp:
            self.demo_tmp = tempfile.TemporaryDirectory()
        path = Path(self.demo_tmp.name) / "Orbit.wav"
        if not path.exists():
            try:
                synthesize(path)
            except OSError as exc:
                self.status.setText("示例创建失败 · " + str(exc))
                self.demo_tmp.cleanup()
                self.demo_tmp = None
                return
        self.load(str(path), track=1, window=None)

    def base(self):
        source = self.document_path or self.project.source
        directory = source.parent
        if self.demo_tmp and directory == Path(self.demo_tmp.name):
            directory = Path.home()
        name = portable_stem(source.stem)
        if source.suffix.lower() == ".mdm":
            name += "-edit"
        return directory / (name + ".mdm")

    @property
    def dirty(self):
        return self.isWindowModified()

    @dirty.setter
    def dirty(self, modified):
        self.setWindowModified(modified)
        if hasattr(self, "save_file"):
            caption = "保存工程 •" if modified else "保存工程"
            if self.save_file.text() != caption:
                self.save_file.setText(caption)
                self.save_file.setShortcut("Ctrl+S")

    def draft_settings(self):
        cfg = current(self)
        cfg.unapplied = self.pending()
        return cfg

    def save_project(self, *, save_as=False):
        """Save to a confirmed path or ask once. Never navigate after a failed save."""
        if self.worker or self.project is None:
            return False
        try:
            if self.document_token is not None and self.document_path and not save_as:
                path = self.document_path
                expected = self.document_token
                if fingerprint(path) != expected:
                    self.status.setText("工程已被外部修改，请按 Ctrl+Shift+S 另存为")
                    return False
            else:
                suggestion = self.document_path or self.base().with_suffix(".mdc")
                if save_as and self.document_path:
                    suggestion = suggestion.with_name(
                        portable_stem(suggestion.stem) + "-copy.mdc"
                    )
                name = QFileDialog.getSaveFileName(
                    self,
                    "保存便携工程",
                    str(suggestion),
                    "MuseDashCustom (*.mdc)",
                    options=QFileDialog.Option.DontConfirmOverwrite,
                )[0]
                if not name:
                    return False
                path = Path(name)
                if path.suffix.lower() != ".mdc":
                    path = Path(name + ".mdc")
                expected = fingerprint(path)
                if (
                    expected is not None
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
            save_session(
                path,
                self.project,
                self.draft_settings(),
                self.charts,
                expected=expected,
            )
            self.document_token = fingerprint(path)
        except Exception as exc:
            self.status.setText(f"工程未保存 · {exc}")
            return False
        self.document_path = path
        self.setWindowTitle(f"{path.name}[*]   ·   MuseDashCustom")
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
        self.progress.setVisible(busy)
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
            cfg.first if cfg.pulse else None,
            cfg.bpm,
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

    @staticmethod
    def local_paths(event):
        urls = event.mimeData().urls()
        if not urls or not all(url.isLocalFile() and url.toLocalFile() for url in urls):
            return []
        return [Path(url.toLocalFile()) for url in urls]

    def dragEnterEvent(self, event):
        if not self.worker and self.local_paths(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = self.local_paths(event)
        if not paths or self.worker:
            event.ignore()
            return
        event.acceptProposedAction()
        self.open_inputs(paths)

    def switch_input(self, index):
        project = self.project
        self.input_selector.setCurrentIndex(project.input_track - 1)
        if index + 1 != project.input_track:
            self.load(project.source, track=index + 1, window=project.window)

    def load(self, file, *, track=None, window=...):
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
            Loader(
                file,
                self.stem,
                self.device,
                self.manual_bpm,
                track=track or self.input_track,
                window=self.source_window if window is ... else window,
            ),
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
        self.document_token = None
        self.setWindowTitle(f"{self.project.source.name}[*]   ·   MuseDashCustom")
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
        self.input_selector.clear()
        for item in self.project.tracks:
            self.input_selector.addItem(
                "{number} · {language} {title} ({codec})".format(**item)
            )
        self.input_selector.setCurrentIndex(self.project.input_track - 1)
        self.audio_form.setRowVisible(self.input_selector, len(self.project.tracks) > 1)
        self.input_selector.setToolTip(
            "切换将重新分析原文件。已保存的工程只含选定音轨。"
        )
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
        self.embedded_action.setEnabled(self.project.cover_index is not None)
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
            self, "封面", "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"
        )[0]
        if path:
            self.change_cover(Path(path))

    def change_cover(self, source):
        if self.worker or not self.project:
            return
        self.begin(CoverChange(self.project, source), self.cover_ready, "正在准备封面…")

    def cover_ready(self):
        job = self.finish()
        if job.error:
            self.status.setText("封面未更换 · " + job.error)
            return
        self.show_cover()
        self.mark()
        self.status.setText("已更新封面 · 512 × 512 PNG")

    def edit_tempo_map(self):
        from .tempo_editor import TempoEditor

        if not self.project or self.worker:
            return
        try:
            dialog = TempoEditor(self, current(self), self.level.currentIndex() + 1)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if dialog.exec():
            self.mark()
            self.track.update()
            self.status.setText(
                f"已采用 {len(dialog.grid.changes)} 个变速点，请保存工程"
            )

    def change_tempo(self, factor=None):
        if not self.project:
            return
        target = self.project.bpm if factor is None else self.bpm.value() * factor
        if not self.bpm.minimum() <= target <= self.bpm.maximum():
            self.status.setText("调整后超出 40–300 BPM，已保留原速度")
            return
        self.bpm.setValue(target)
        self.tapper = TapTempo()
        self.status.setText(
            f"当前 {self.bpm.value():g} BPM · 已保留原音符时间，重制可重新分组"
        )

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

    @staticmethod
    def at_offset(notes, source_ms, target_ms):
        if source_ms == target_ms:
            return notes
        delta = (target_ms - source_ms) / 1000
        # Suppress sub-nanosecond drift at zero after repeated offset edits.
        return [(round(t + delta, 10), lane, kind) for t, lane, kind in notes]

    def shift(self, value):
        self.charts = {
            i: self.at_offset(notes, self.last_offset, value)
            for i, notes in self.charts.items()
        }
        self.last_offset = value
        self.mark()
        self.refresh()

    def notes(self):
        return self.charts.get(self.level.currentIndex() + 1, [])

    def refresh_counter(self):
        text = summary(self.notes())
        self.count.setText(
            text.split("  ·  ")[0] if getattr(self, "compact", False) else text
        )
        self.count.setToolTip(text + "\n双押、长按与连打均按一组统计")

    def refresh(self):
        self.show_pending()
        self.track.timeline = Timeline(self.notes())
        self.refresh_counter()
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
        self.history.append((level, notes, self.last_offset))
        self.history = self.history[-64:]
        self.charts[level] = new
        self.mark()
        self.refresh()

    def restore_edit(self, source, destination):
        if not source:
            return
        level, notes, original_offset = source.pop()
        destination.append((level, self.charts[level], self.last_offset))
        self.charts[level] = self.at_offset(notes, original_offset, self.last_offset)
        self.level.setCurrentIndex(level - 1)
        self.mark()
        self.refresh()

    def undo(self):
        self.restore_edit(self.history, self.future)

    def redo(self):
        self.restore_edit(self.future, self.history)

    def playback_state(self, *_):
        self.play.setText("Ⅱ  暂停" if self.player.isPlaying() else "▶  播放")
        self.play.setShortcut("Space")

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
            self.player.playbackStateChanged.connect(self.playback_state)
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
            profiles = {}
            _, _, report = self.project.prepare(cfg, self.charts, profiles=profiles)
        except ValueError as exc:
            self.status.setText(f"无法导出 · {exc}")
            return
        text = f"导出时长 {cfg.check(self.project.duration):.2f} 秒   ·   {cfg.bpm:g} BPM   ·   {cfg.scene}"
        if self.pending():
            report.append("有未应用的制谱设置。导出将使用时间轴上的谱面。")
        Review(self, text, report, profiles, cfg.start).exec()

    def export(self, *, guide=False):
        if self.worker or not self.project:
            return
        try:
            if guide:
                current(self).audio_duration(self.project.duration)
            else:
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
        level = self.level.currentIndex() + 1 if guide else None
        suffix = ".ogg" if guide else ".mdm"
        source = self.base()
        path = (
            source.with_name(f"{source.stem}-guide-{level}.ogg")
            if guide
            else source.with_suffix(suffix)
        )
        if not guide and self.destination.currentIndex():
            path = Path(self.destination.currentText()) / path.name
        else:
            name = QFileDialog.getSaveFileName(
                self,
                "导出当前难度打击音试听" if guide else "保存谱包",
                str(path),
                "OGG Vorbis (*.ogg)" if guide else "CustomAlbums (*.mdm)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )[0]
            if not name:
                return
            path = Path(name)
            if path.suffix.lower() != suffix:
                path = Path(name + suffix)
        try:
            expected = fingerprint(path)
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        if (
            expected is not None
            and QMessageBox.question(
                self,
                "确认覆盖",
                f"覆盖 {path}？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        if self.player:
            self.player.pause()
        self.begin(
            Exporter(self.project, path, current(self), self.charts, expected, level),
            self.exported,
            "正在准备导出…",
        )

    def exported(self):
        job = self.finish()
        if job.error:
            self.status.setText(job.error)
        else:
            hint = " · 工程有未保存的改动，按 Ctrl+S 保存" if self.dirty else ""
            prefix = "已导出打击音试听" if job.guide_level else "已校验并导出"
            self.status.setText(f"{prefix} {job.path}{hint}")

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


def run(files=()):
    from PySide6.QtCore import QLibraryInfo, QLocale, QTimer, QTranslator

    app = QApplication([sys.argv[0]])
    app.setApplicationName("MuseDashCustom")
    translations = QTranslator(app)
    if translations.load(
        QLocale("zh_CN"),
        "qtbase",
        "_",
        QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
    ):
        app.installTranslator(translations)
    window = Editor()
    if screen := app.primaryScreen():
        area = screen.availableGeometry()
        window.resize(min(1200, area.width() - 24), min(790, area.height() - 56))
    window.show()
    if files:
        QTimer.singleShot(0, lambda: window.open_inputs(files))
    return app.exec()
