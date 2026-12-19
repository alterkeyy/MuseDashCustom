import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from examples.demo import synthesize
from musedashcustom.album import validate
from musedashcustom.gui import Editor, QApplication, QFileDialog


def test_editor(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    source = tmp_path / "Orbit.wav"
    synthesize(source)
    editor.load(str(source))
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.project, editor.status.text()
    editor.level.setCurrentIndex(2)
    editor.seek.setValue(3000)
    before = editor.notes().copy()
    editor.edit(*before[0][:2], True)
    assert len(editor.notes()) == len(before) - 1
    editor.undo()
    assert editor.notes() == before
    editor.offset.setValue(10)
    assert editor.notes()[0][0] == pytest.approx(before[0][0] + 0.01)
    editor.special.click()
    app.processEvents()
    target = tmp_path / "result.mdm"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), "")
    )
    editor.export()
    assert target.exists(), editor.status.text()
    assert len(validate(target)) == 3
    assert editor.close()
