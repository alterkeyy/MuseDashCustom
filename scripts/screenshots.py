"""Capture the demo in Qt without requiring a display server."""

import argparse
import tempfile
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))


def main():
    from PySide6.QtWidgets import QTabWidget
    from PySide6.QtCore import QTimer

    from musedashcustom.gui import Editor, QApplication

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collection",
        type=Path,
        help="Optional Studio demo MDP for the collection screenshot",
    )
    args = parser.parse_args()
    app = QApplication([])
    editor = Editor()
    editor.show()

    def shot(name):
        for _ in range(4):
            app.processEvents()
        if not editor.grab().save(str(root / "docs/images" / (name + ".png"))):
            raise OSError(name)

    shot("home")
    if args.collection:
        from musedashcustom.collection import Collection
        from musedashcustom.packs import unpack, members

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "tracks"
            files = unpack(args.collection, dest)
            metadata, _ = members(args.collection)
            collection = Collection(editor, [dest / name for name in files])
            collection.title.setText(metadata["title"])
            collection.color.setText(metadata["titleColorHex"])
            collection.list.setCurrentRow(1)
            collection.show()
            app.processEvents()
            if not collection.grab().save(str(root / "docs/images/collection.png")):
                raise OSError("collection")
            collection.reject()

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
    captured = []

    def grab_report():
        review = app.activeModalWidget()
        captured.append(review.grab().save(str(root / "docs/images/review.png")))
        review.accept()

    QTimer.singleShot(50, grab_report)
    editor.preflight()
    if not captured or not captured[0]:
        raise OSError("review")

    editor.findChild(QTabWidget).setCurrentIndex(1)
    shot("audio")
    editor.findChild(QTabWidget).setCurrentIndex(2)
    shot("chart")
    editor.findChild(QTabWidget).setCurrentIndex(3)
    for ms, name in [
        (4000, "长按入口"),
        (10000, "跨轨练习"),
        (18000, "第二段"),
        (26000, "尾奏"),
    ]:
        editor.seek.setValue(ms)
        editor.navigation.label.setText(name)
        editor.navigation.add()
    editor.seek.setValue(10000)
    editor.navigation.endpoint("a")
    editor.seek.setValue(13000)
    editor.navigation.endpoint("b")
    shot("navigation")
    editor.resize(800, 520)
    shot("compact")
    from musedashcustom.tempo_editor import TempoEditor
    from musedashcustom.studio import current

    editor.variable.setChecked(True)
    tempo = TempoEditor(editor, current(editor), 3)
    tempo.set_grid([(4, 142), (6, 91)])
    tempo.show()
    app.processEvents()
    if not tempo.grab().save(str(root / "docs/images/tempo.png")):
        raise OSError("tempo")
    tempo.reject()
    editor.dirty = False
    editor.close()


if __name__ == "__main__":
    main()
