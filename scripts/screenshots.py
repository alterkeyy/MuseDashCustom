"""Capture the demo in Qt without requiring a display server."""

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def main():
    from PySide6.QtWidgets import QTabWidget

    from musedashcustom.gui import Editor, QApplication

    app = QApplication([])
    editor = Editor()
    editor.show()

    def shot(name):
        for _ in range(4):
            app.processEvents()
        if not editor.grab().save(str(root / "docs/images" / (name + ".png"))):
            raise OSError(name)

    shot("home")
    editor.try_demo()
    limit = time.monotonic() + 40
    while editor.worker and time.monotonic() < limit:
        app.processEvents()
        time.sleep(0.01)
    if not editor.project:
        raise RuntimeError(editor.status.text())
    editor.seek.setValue(10000)
    editor.snap.setCurrentIndex(1)
    editor.tool.setCurrentIndex(2)
    editor.level.setCurrentIndex(2)
    editor.author.setText("MuseDashCustom")
    shot("editor")
    editor.findChild(QTabWidget).setCurrentIndex(1)
    shot("audio")
    editor.findChild(QTabWidget).setCurrentIndex(2)
    shot("chart")
    editor.dirty = False
    editor.close()


if __name__ == "__main__":
    main()
