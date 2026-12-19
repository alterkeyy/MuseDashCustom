"""Background conversion queue. Failed jobs retain their original output names."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .album import Project
from .outputs import plan
from .tasks import Cancelled, controlled, explain


class Queue(QThread):
    progress = Signal(int, str)
    phase = Signal(str)

    def __init__(
        self,
        files,
        folder,
        cfg,
        stem="mix",
        device="auto",
        *,
        jobs=None,
        manual_bpm=120,
        track=1,
        window=None,
    ):
        super().__init__()
        self.track = track
        self.source_window = window
        self.manual_bpm = manual_bpm
        self.jobs = plan(files, folder) if jobs is None else list(jobs)
        self.cfg = cfg
        self.stem, self.device = stem, device
        self.results = Counter()
        self.remaining = []
        self.completed = []
        self.stop_after_current = False

    def convert(self, source, target):
        if target.exists():
            return "跳过", "目标已存在"
        with (
            TemporaryDirectory() as tmp,
            controlled(self.isInterruptionRequested, self.phase.emit),
        ):
            project = Project(
                source,
                tmp,
                stem=self.stem,
                device=self.device,
                manual_bpm=self.manual_bpm,
                track=self.track,
                window=self.source_window,
            )
            cfg = replace(
                self.cfg,
                title=project.title,
                author=project.author,
                bpm=project.bpm,
                pulse=project.settings.pulse,
                first=0,
                start=0,
                end=0,
                preview=-1,
                romanized="",
                keywords="",
                offset=0,
                fade=0,
                gain=0,
            )
            project.export(
                target,
                settings=project.settings if project.saved else cfg,
                charts=project.saved,
            )
        return "完成", target.name

    def run(self):
        for index, (source, target) in enumerate(self.jobs):
            if self.isInterruptionRequested() or self.stop_after_current:
                self.remaining.extend(self.jobs[index:])
                self.results["未处理"] += len(self.jobs) - index
                self.progress.emit(index, "已停止队列")
                return
            self.phase.emit(f"读取 {source.name}")
            try:
                state, detail = self.convert(source, target)
            except Cancelled:
                state, detail = "取消", "已停止当前转换"
            except Exception as exc:
                if isinstance(exc, FileExistsError) and target.exists():
                    state, detail = "跳过", "目标已存在"
                else:
                    state, detail = "失败", explain(exc)
            if state in ("失败", "取消"):
                self.remaining.append((source, target))
            if state == "完成":
                self.completed.append(target)
            self.results[state] += 1
            self.progress.emit(index + 1, f"{state}  ·  {source.name}  →  {detail}")


class BatchDialog(QDialog):
    def __init__(self, parent, files, folder, cfg):
        super().__init__(parent)
        self.setWindowTitle("批量制谱")
        self.resize(660, 420)
        self.track = parent.input_track
        self.source_window = parent.source_window
        self.manual_bpm = parent.manual_bpm
        self.folder = Path(folder)
        self.cfg = cfg
        self.stem, self.device = parent.stem, parent.device
        layout = QVBoxLayout(self)
        self.phase = QLabel()
        self.phase.setTextFormat(Qt.TextFormat.PlainText)
        self.phase.setWordWrap(True)
        self.bar = QProgressBar()
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.appendPlainText(
            "套用风格、密度、场景、谱师和难度。保留每首歌的原始音频与标签。"
        )
        for item in (self.phase, self.bar, self.log):
            layout.addWidget(item)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.completed = set()
        self.pack_files = []
        self.pack = QPushButton("收录成功项")
        self.pack.clicked.connect(self.pack_finished)
        controls.addWidget(self.pack)
        self.retry = QPushButton("重试失败项 / 继续")
        self.after = QPushButton("当前曲完成后停止")
        if self.source_window:
            self.log.appendPlainText(
                f"仅导入每首歌曲第 {self.source_window[0]:g} 秒起的 {self.source_window[1]:g} 秒"
            )
        self.stop = QPushButton("立即取消")
        for button in (self.retry, self.after, self.stop):
            controls.addWidget(button)
        self.stop.clicked.connect(self.reject)
        self.after.clicked.connect(self.stop_after)
        self.retry.clicked.connect(self.retry_pending)
        self.original = plan(files, self.folder)
        self.start(self.original)

    def start(self, jobs):
        self.bar.setRange(0, len(jobs))
        self.bar.setValue(0)
        self.retry.setEnabled(False)
        self.pack.setEnabled(False)
        self.after.setEnabled(True)
        self.stop.setEnabled(True)
        self.stop.setText("立即取消")
        self.job = Queue(
            [],
            self.folder,
            self.cfg,
            self.stem,
            self.device,
            jobs=jobs,
            manual_bpm=self.manual_bpm,
            track=self.track,
            window=self.source_window,
        )
        self.job.progress.connect(self.update_result)
        self.job.phase.connect(self.phase.setText)
        self.job.finished.connect(self.finished_queue)
        self.job.start()

    def update_result(self, index, text):
        self.bar.setValue(index)
        self.log.appendPlainText(text)

    def pack_finished(self):
        if not self.job.isRunning():
            self.pack_files = [
                target for _, target in self.original if target in self.completed
            ]
            self.accept()

    def finished_queue(self):
        self.completed.update(self.job.completed)
        self.pack.setEnabled(bool(self.completed))
        self.after.setEnabled(False)
        self.stop.setEnabled(True)
        self.stop.setText("关闭")
        self.retry.setEnabled(bool(self.job.remaining))
        text = "   ·   ".join(
            f"{state} {self.job.results[state]}"
            for state in ("完成", "跳过", "失败", "取消", "未处理")
        )
        self.phase.setText(text)
        self.log.appendPlainText(text)

    def retry_pending(self):
        if not self.job.isRunning() and self.job.remaining:
            self.start(self.job.remaining)

    def stop_after(self):
        self.job.stop_after_current = True
        self.after.setEnabled(False)
        self.log.appendPlainText("等待当前歌曲完成…")

    def reject(self):
        if self.job.isRunning():
            self.job.requestInterruption()
            self.stop.setEnabled(False)
            self.after.setEnabled(False)
            self.log.appendPlainText("正在取消…")
        else:
            super().reject()

    def closeEvent(self, event):
        if self.job.isRunning():
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
