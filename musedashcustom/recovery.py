"""One user-selected, project-scoped recovery file. No global music cache."""

import copy
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QThread, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from .session import save_session


def fingerprint(path):
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


class Snapshot(QThread):
    def __init__(self, path, expected, editor):
        super().__init__()
        self.path = path
        self.expected = expected
        self.error = ""
        self.saved = None
        # Charts are replaced on every edit. Keep the lists for this revision.
        self.charts = editor.charts.copy()
        self.project = copy.copy(editor.project)
        self.settings = editor.draft_settings()
        self.cover = (editor.project.folder / "cover.png").read_bytes()

    def unchanged(self):
        if fingerprint(self.path) != self.expected:
            raise FileExistsError("恢复副本已被外部修改，请重新选择目录")

    def run(self):
        try:
            self.unchanged()
            save_session(
                self.path,
                self.project,
                self.settings,
                self.charts,
                cover=self.cover,
                before_publish=self.unchanged,
            )
            self.saved = fingerprint(self.path)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class Recovery(QObject):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(60_000)
        self.timer.timeout.connect(self.capture)
        self.path = None
        self.token = None
        self.worker = None
        self.pending = False
        editor.recover.toggled.connect(self.toggle)

    def toggle(self, enabled):
        if not enabled:
            self.reset()
            return
        folder = QFileDialog.getExistingDirectory(
            self.editor, "选择恢复目录 · 副本包含歌曲和封面，请使用私人目录"
        )
        if not folder:
            self.editor.recover.setChecked(False)
            return
        self.path = (
            Path(folder)
            / f"{self.editor.project.source.stem[:50]}-recovery-{uuid4().hex[:12]}.mdc"
        )
        self.editor.recovery_info.setToolTip(str(self.path))
        self.capture()

    def reset(self):
        self.timer.stop()
        self.pending = False
        self.path = None
        self.token = None
        self.editor.recover.blockSignals(True)
        self.editor.recover.setChecked(False)
        self.editor.recover.blockSignals(False)
        self.editor.recovery_info.setToolTip("")
        self.editor.recovery_info.setText("可选 · 每分钟备份改动，包含完整歌曲")

    def modified(self):
        if self.path is None:
            return
        self.pending = True
        if not self.timer.isActive():
            self.timer.start()

    def capture(self):
        if self.path is None:
            return
        if self.worker or self.editor.worker or QApplication.activeModalWidget():
            self.modified()
            return
        self.timer.stop()
        self.pending = False
        try:
            self.worker = Snapshot(self.path, self.token, self.editor)
        except Exception as exc:
            self.failed(str(exc))
            return
        self.editor.recover.setEnabled(False)
        self.editor.recovery_info.setText("正在写入恢复副本…")
        self.worker.finished.connect(self.done)
        self.worker.start()

    def failed(self, error):
        self.reset()
        self.editor.recovery_info.setText("恢复副本暂停 · " + error)
        self.editor.status.setText("恢复副本未更新 · " + error)

    def done(self):
        job = self.worker
        self.worker = None
        self.editor.recover.setEnabled(True)
        if job.error:
            self.failed(job.error)
            return
        self.token = job.saved
        stamp = datetime.now().strftime("%H:%M:%S")
        self.editor.recovery_info.setText(f"{stamp} 已备份 · 悬停查看位置")
        if self.pending and not self.timer.isActive():
            self.timer.start()
