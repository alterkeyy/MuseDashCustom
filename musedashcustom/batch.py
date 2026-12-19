"""Sequential job queue allows cancellation between songs."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .album import Project


class Queue(QThread):
    progress = Signal(int, str)

    def __init__(self, files, folder, cfg, stem="mix", device="auto"):
        super().__init__()
        self.files = list(map(Path, files))
        self.folder = Path(folder)
        self.cfg = cfg
        self.stem, self.device = stem, device

    def run(self):
        stems = Counter(f.stem.casefold() for f in self.files)
        for index, source in enumerate(self.files):
            if self.isInterruptionRequested():
                self.progress.emit(index, "已停止队列")
                return
            name = source.name if stems[source.stem.casefold()] > 1 else source.stem
            try:
                target = self.folder / (name + ".mdm")
                if target.exists():
                    raise FileExistsError("已存在，跳过")
                with TemporaryDirectory() as tmp:
                    project = Project(source, tmp, stem=self.stem, device=self.device)
                    cfg = replace(
                        self.cfg,
                        title=project.title,
                        author=project.author,
                        bpm=project.bpm,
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
                result = "完成"
            except Exception as exc:
                result = str(exc)
            self.progress.emit(index + 1, f"{source.name}  ·  {result}")


class BatchDialog(QDialog):
    def __init__(self, parent, files, folder, cfg):
        super().__init__(parent)
        self.setWindowTitle("批量制谱")
        self.resize(560, 340)
        v = QVBoxLayout(self)
        bar = QProgressBar()
        bar.setRange(0, len(files))
        log = QPlainTextEdit()
        log.setReadOnly(True)
        log.appendPlainText(
            "使用当前风格、密度、场景、谱师及难度。保留每首歌的原始音频与标签。"
        )
        stop = QPushButton("完成当前歌曲后停止")
        for item in (bar, log, stop):
            v.addWidget(item)
        self.job = Queue(files, folder, cfg, parent.stem, parent.device)
        self.job.progress.connect(
            lambda i, t: (bar.setValue(i), log.appendPlainText(t))
        )
        self.job.finished.connect(lambda: stop.setText("关闭"))
        stop.clicked.connect(self.reject)
        self.job.start()

    def reject(self):
        if self.job.isRunning():
            self.job.requestInterruption()
        else:
            super().reject()

    def closeEvent(self, event):
        if self.job.isRunning():
            self.job.requestInterruption()
            event.ignore()
