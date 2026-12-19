"""Offline editor lifecycle exercise on synthetic projects; no sound or network."""

import argparse
import gc
import json
import os
import sys
import tempfile
import weakref
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QDialog
from musedashcustom.gui import Editor
from musedashcustom.album import validate
from musedashcustom.demo import synthesize
from musedashcustom.session import save_session
from scripts.media_matrix import descriptor_count


def settle(editor, app):
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    deadline.start(60_000)
    if editor.worker:
        editor.worker.finished.connect(loop.quit)
        loop.exec()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if editor.worker:
        raise TimeoutError("editor task did not finish")


def rss():
    info = Path("/proc/self/status")
    if info.is_file():
        return next(
            int(line.split()[1])
            for line in info.read_text().splitlines()
            if line.startswith("VmRSS:")
        )
    return None


def check(work, iterations):
    app = QApplication([])
    editor = Editor()
    editor.show()
    source = work / "test.wav"
    synthesize(source)
    editor.load(source)
    settle(editor, app)
    if not editor.project:
        raise ValueError(editor.status.text())
    saved = work / "fixed.mdc"
    save_session(saved, editor.project, editor.draft_settings(), editor.charts)
    records = []
    for i in range(iterations):
        previous = weakref.ref(editor.project)
        old_path = editor.project.folder
        editor.load(saved if i % 4 else source)
        settle(editor, app)
        if old_path.exists():
            raise RuntimeError("Previous project directory still exists")
        if editor.dirty or editor.history or editor.future:
            raise RuntimeError("Uncleared history or dirty state")
        editor.resize(*((960, 590), (1200, 790), (1480, 950))[i % 3])
        editor.level.setCurrentIndex(i % 3)
        editor.seek.setValue(500 + i * 137 % 30000)
        before = editor.notes().copy()
        for _ in range(min(12, len(before) // 2)):
            editor.edit(*editor.notes()[0][:2], True)
        while editor.history:
            editor.undo()
        if editor.notes() != before:
            raise RuntimeError("Undo did not restore complete objects")
        editor.offset.setValue(25)
        editor.offset.setValue(0)
        editor.dirty = False
        QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
        editor.analysis_options()
        editor.load(work / "absent.wav")
        settle(editor, app)
        if not editor.body.isEnabled():
            raise RuntimeError("Bad input disabled the editor")
        if i % 4 == 0:
            output = work / f"stage-{i}"
            output.mkdir()
            editor.destination.addItem(str(output))
            editor.destination.setCurrentIndex(editor.destination.count() - 1)
            editor.export()
            settle(editor, app)
            if not validate(next(output.glob("*.mdm"))):
                raise RuntimeError("Export not readable")
            editor.destination.removeItem(editor.destination.currentIndex())
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        editor.grab()
        gc.collect()
        row = dict(
            iteration=i + 1,
            rss_kib=rss(),
            fds=descriptor_count(),
            old_project_retained=previous() is not None,
            dialogs=len(editor.findChildren(QDialog)),
        )
        print(json.dumps(row), flush=True)
        records.append(row)
    active = editor.project.folder
    editor.dirty = False
    if not editor.close() or active.exists():
        raise RuntimeError("Closing did not release temporary media")
    if any(row["old_project_retained"] or row["dialogs"] for row in records):
        raise RuntimeError("Check retained objects")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 256:
        parser.error("iterations: 1–256")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.iterations)
