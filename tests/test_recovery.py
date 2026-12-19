import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from musedashcustom.gui import QApplication, Editor, QFileDialog
from musedashcustom.album import Project


def drain(app, editor):
    until = time.monotonic() + 30
    while (editor.worker or editor.recovery.worker) and time.monotonic() < until:
        app.processEvents()
        time.sleep(0.01)
    assert not editor.worker and not editor.recovery.worker


def test_recovery_is_opt_in_and_edits_remain_dirty(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    w = Editor()
    w.show()
    w.try_demo()
    drain(app, w)
    assert not w.recovery.timer.isActive() and not w.recovery.path
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: "")
    w.recover.click()
    assert not w.recover.isChecked() and not w.recovery.path
    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path)
    )
    w.recover.click()
    drain(app, w)
    copy = w.recovery.path
    assert copy.exists()
    w.title.setText("恢复测试")
    w.mark()
    assert w.recovery.timer.isActive()
    w.recovery.capture()
    assert w.recovery.worker
    assert not w.close()
    drain(app, w)
    assert w.dirty
    work = tmp_path / "reload"
    work.mkdir()
    loaded = Project(copy, work)
    assert loaded.title == "恢复测试" and loaded.saved == w.charts
    copy.write_bytes(b"externally changed")
    w.recovery.capture()
    drain(app, w)
    assert copy.read_bytes() == b"externally changed"
    assert not w.recover.isChecked() and "外部修改" in w.status.text()
    w.dirty = False
    assert w.close()


def test_failed_publish_leaves_previous_snapshot_intact(tmp_path):
    from musedashcustom.demo import synthesize
    from musedashcustom.session import save_session

    audio = tmp_path / "short.wav"
    synthesize(audio)
    project = Project(audio, tmp_path)
    charts = {i: project.compose(project.settings, i) for i in (1, 2, 3)}
    old = tmp_path / "safe.mdc"
    save_session(old, project, project.settings, charts)
    content = old.read_bytes()

    def interrupt():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        save_session(old, project, project.settings, charts, before_publish=interrupt)
    assert old.read_bytes() == content


def test_race_at_last_checkpoint(tmp_path):
    from musedashcustom.demo import synthesize
    from musedashcustom.session import save_session

    source = tmp_path / "song.wav"
    synthesize(source)
    p = Project(source, tmp_path)
    charts = {i: p.compose(p.settings, i) for i in (1, 2, 3)}
    path = tmp_path / "race.mdc"
    path.write_bytes(b"original")
    with pytest.raises(FileExistsError, match="外部修改"):
        save_session(
            path,
            p,
            p.settings,
            charts,
            before_publish=lambda: path.write_bytes(b"other editor"),
        )
    assert path.read_bytes() == b"other editor"
