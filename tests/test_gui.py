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
    assert not editor.body.isEnabled()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.body.isEnabled()
    assert target.exists(), editor.status.text()
    assert len(validate(target)) == 3
    assert editor.close()


def test_reopen_and_failure(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()

    def wait():
        limit = time.monotonic() + 30
        while editor.worker and time.monotonic() < limit:
            app.processEvents()
            time.sleep(0.01)
        assert not editor.worker

    editor.try_demo()
    wait()
    assert editor.project
    editor.designer.setText("测试")
    editor.stars[0].setValue(4)
    editor.level_checks[1].setChecked(False)
    editor.variable.setChecked(True)
    editor.zoom.setCurrentIndex(0)
    old = editor.notes().copy()
    editor.edit(*old[0][:2], True)
    editor.undo()
    editor.redo()
    assert len(editor.notes()) == len(old) - 1
    target = tmp_path / "demo.mdc"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), "")
    )
    editor.save_project()
    assert target.exists(), editor.status.text()
    editor.load(target)
    wait()
    assert editor.notes() == old[1:] and editor.designer.text() == "测试"
    assert editor.variable.isChecked() and not editor.level_checks[1].isChecked()
    assert editor.stars[0].value() == 4
    editor.load(tmp_path / "missing.mp3")
    wait()
    assert editor.body.isEnabled() and editor.notes() == old[1:]
    assert editor.close()


def test_queue_existing_and_invalid(tmp_path):
    from musedashcustom.batch import Queue
    from musedashcustom.session import Settings

    app = QApplication.instance() or QApplication([])
    source = tmp_path / "ok.wav"
    synthesize(source)
    keep = tmp_path / "existing.mdm"
    keep.write_bytes(b"keep")
    queue = Queue(
        [tmp_path / "missing.wav", tmp_path / "existing.wav", source],
        tmp_path,
        Settings(levels=(2,)),
    )
    reports = []
    queue.progress.connect(lambda n, msg: reports.append((n, msg)))
    queue.start()
    assert queue.wait(30000)
    app.processEvents()
    assert reports[-1][0] == 3
    assert keep.read_bytes() == b"keep"
    assert list(validate(tmp_path / "ok.mdm")) == [2]
