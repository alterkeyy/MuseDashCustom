import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

pytest.importorskip("PySide6")
from examples.demo import synthesize
from musedashcustom.album import validate
from musedashcustom.gui import Editor, QApplication, QFileDialog, QMessageBox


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
    editor.save.click()
    assert not editor.body.isEnabled()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.body.isEnabled()
    assert target.exists(), editor.status.text()
    assert len(validate(target)) == 3
    assert editor.dirty and editor.isWindowModified()
    button = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *args: button.Cancel)
    assert not editor.close()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: button.Save)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: ("", ""))
    assert not editor.close() and editor.dirty
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *a, **kw: (str(tmp_path / "song.mix"), ""),
    )
    assert editor.close()
    assert (tmp_path / "song.mix.mdc").is_file() and not editor.dirty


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


def test_drag_brush_and_pair_deletion():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from types import SimpleNamespace
    import numpy as np

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.project = SimpleNamespace(duration=20, wave=np.zeros(100))
    editor.parts = []
    editor.pages.setCurrentWidget(editor.body)
    editor.charts = {1: [], 2: [], 3: []}
    editor.body.setEnabled(True)
    editor.show()
    editor.tool.setCurrentIndex(2)
    editor.snap.setCurrentIndex(1)
    app.processEvents()
    track = editor.track

    def point(t):
        return QPoint(
            round((t / 6 + 0.25) * track.width()), round(track.height() * 0.37)
        )

    def drag(start, end):
        QTest.mousePress(track, Qt.MouseButton.LeftButton, pos=point(start))
        QTest.mouseMove(track, point(end))
        QTest.mouseRelease(track, Qt.MouseButton.LeftButton, pos=point(end))

    drag(0.5, 2)
    assert editor.notes() == [(0.5, 11, "0F"), (2.0, 11, "0F")]
    drag(2.0, 2.75)
    assert editor.notes()[-1][0] == 2.75
    editor.tool.setCurrentIndex(0)
    editor.edit(1.5, 12, False)
    assert len(editor.notes()) == 3
    QTest.mouseClick(track, Qt.MouseButton.RightButton, pos=point(1))
    assert editor.notes() == [(1.5, 12, "01")]
    editor.undo()
    assert len(editor.notes()) == 3
    editor.tool.setCurrentIndex(4)
    editor.edit(3, 11, False)
    assert len(editor.notes()) == 5
    editor.edit(3, 12, True)
    assert len(editor.notes()) == 3
    editor.dirty = False
    editor.close()


def test_failed_save_aborts_switch_and_keeps_source(tmp_path, monkeypatch):
    from types import SimpleNamespace

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    project = SimpleNamespace(source=tmp_path / "a.wav", duration=30)
    editor.project = project
    editor.dirty = True
    old = tmp_path / "existing.mdc"
    old.write_bytes(b"old")
    button = QMessageBox.StandardButton
    answers = iter((button.Save, button.No, button.Save, button.Yes))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: next(answers))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(old), ""))

    def full(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr("musedashcustom.gui.save_session", full)
    for _ in range(2):
        editor.load(tmp_path / "other.wav")
        assert not editor.worker and editor.dirty and editor.project is project
        assert old.read_bytes() == b"old"
    assert "disk full" in editor.status.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: button.Discard)
    assert editor.close()
    app.processEvents()


def test_preview_and_cancel(tmp_path, monkeypatch):
    from musedashcustom.tasks import checkpoint
    import threading

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()

    def wait():
        deadline = time.monotonic() + 30
        while editor.worker and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not editor.worker

    editor.try_demo()
    wait()
    project = editor.project
    assert project
    files = []
    monkeypatch.setattr(editor, "play_demo", files.append)
    editor.listen_demo()
    assert editor.worker and not editor.body.isEnabled()
    wait()
    assert files[0].read_bytes().startswith(b"OggS")
    gate = threading.Event()

    def delayed(*args, **kwargs):
        gate.wait(5)
        checkpoint()
        raise AssertionError("cancelled load continued")

    monkeypatch.setattr("musedashcustom.workers.Project", delayed)
    editor.load(tmp_path / "slow.wav")
    editor.cancel_button.click()
    gate.set()
    wait()
    assert editor.project is project and editor.body.isEnabled()
    assert "取消" in editor.status.text()
    assert editor.cancel_button.isHidden()
    assert editor.close()


def test_pending_chart_edits_and_preflight(monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    editor.try_demo()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.project and not editor.pending()
    editor.density.setValue(70)
    assert editor.pending() and not editor.apply_hint.isHidden()
    from musedashcustom.review import Review
    from PySide6.QtWidgets import QLabel

    report = []

    def inspect(dialog):
        report.append(" ".join(w.text() for w in dialog.findChildren(QLabel)))
        dialog.targets[-2].click()

    monkeypatch.setattr(Review, "exec", inspect)
    editor.start.setValue(0.5)
    editor.preflight()
    assert "未应用" in report[0] and "大师" in report[0]
    assert editor.level.currentIndex() == 2 and editor.seek.value() >= 500
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel
    )
    editor.export()
    assert not editor.worker and editor.dirty
    editor.reset()
    assert not editor.pending()
    editor.end.setValue(1)
    editor.export()
    assert "裁剪" in editor.status.text()
    editor.dirty = False
    editor.close()


def test_bookmarks_loop_and_save(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from musedashcustom.album import Project

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    editor.try_demo()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    nav = editor.navigation
    editor.seek.setValue(1000)
    nav.endpoint("a")
    nav.label.setText("段落")
    nav.add()
    editor.seek.setValue(1100)
    nav.endpoint("b")
    assert not nav.state.span and "0.25" in editor.status.text()
    editor.seek.setValue(3000)
    nav.endpoint("b")
    assert editor.loop.isChecked() and editor.seek.value() == 1000
    jumps = []
    editor.player = SimpleNamespace(
        isPlaying=lambda: True, setPosition=jumps.append, setLoops=lambda _: None
    )
    editor.position(3001)
    assert jumps == [1000]
    editor.loop.setChecked(False)
    editor.position(3100)
    assert jumps == [1000]
    editor.player = None
    nav.step(1)
    assert editor.seek.value() == 1000
    assert editor.dirty
    target = tmp_path / "with-markers.mdc"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **kw: (str(target), "")
    )
    assert editor.save_project()
    loaded = Project(target, tmp_path)
    assert loaded.markers == nav.state
    nav.clear()
    assert not nav.state.span and nav.state.bookmarks == ((1000, "段落"),)
    editor.dirty = False
    assert editor.close()


def test_retry_keeps_names_and_skips_success(tmp_path):
    from musedashcustom.batch import Queue
    from musedashcustom.session import Settings

    app = QApplication.instance() or QApplication([])
    source = tmp_path / "track.wav"
    missing = tmp_path / "track.flac"
    synthesize(source)
    queue = Queue([source, missing], tmp_path, Settings())
    queue.start()
    assert queue.wait(30000)
    assert queue.results == {"完成": 1, "失败": 1}
    assert queue.remaining == [(missing, tmp_path / "track.flac.mdm")]
    existing = (tmp_path / "track.wav.mdm").read_bytes()
    from musedashcustom.audio import ffmpeg

    ffmpeg("-i", source, missing)
    retry = Queue([], tmp_path, Settings(), jobs=queue.remaining)
    retry.start()
    assert retry.wait(30000)
    assert retry.results == {"完成": 1} and not retry.remaining
    assert (tmp_path / "track.wav.mdm").read_bytes() == existing
    assert validate(tmp_path / "track.flac.mdm")
    app.processEvents()


def test_audio_backend_failure_does_not_block_editing(monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    editor.try_demo()

    def wait():
        limit = time.monotonic() + 30
        while editor.worker and time.monotonic() < limit:
            app.processEvents()
            time.sleep(0.01)
        assert not editor.worker

    wait()
    monkeypatch.setattr(
        "musedashcustom.workers.audio_status", lambda: (False, "无法初始化音频")
    )
    editor.toggle()
    wait()
    assert not editor.player and editor.body.isEnabled()
    assert "仍可编辑和导出" in editor.status.text()
    editor.seek.setValue(1000)
    assert editor.seek.value() == 1000 and editor.close()


def test_manual_beat_alignment():
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.stem = "manual"
    editor.manual_bpm = 96
    editor.show()
    editor.try_demo()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.project and editor.bpm.value() == 96
    assert editor.pulse.currentIndex() == 1 and not editor.variable.isEnabled()
    editor.seek.setValue(375)
    editor.first_here.click()
    editor.snap.setCurrentIndex(3)
    assert editor.snap_time(0.45) == 0.375
    editor.pulse.setCurrentIndex(2)
    editor.reset()
    assert editor.notes()[0][0] == 0.375
    assert editor.draft_settings().pulse == 2
    editor.dirty = False
    editor.close()


def test_keyboard_only_chart_edits_and_focus():
    import numpy as np
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.project = SimpleNamespace(duration=10, wave=np.zeros(200))
    editor.parts = []
    editor.charts = {1: [], 2: [], 3: []}
    editor.pages.setCurrentWidget(editor.body)
    editor.seek.setRange(0, 10000)
    editor.body.setEnabled(True)
    editor.show()
    editor.activateWindow()
    app.processEvents()
    editor.title.setFocus()
    QTest.keyClicks(editor.title, "song 1")
    assert editor.title.text() == "song 1" and not editor.worker
    QTest.keyClick(editor.title, Qt.Key.Key_E, Qt.KeyboardModifier.AltModifier)
    app.processEvents()
    track = editor.track
    assert track.hasFocus()
    editor.snap.setCurrentIndex(3)
    QTest.keyClick(track, Qt.Key.Key_Right)
    assert editor.seek.value() == 500
    QTest.keyClick(track, Qt.Key.Key_Down)
    QTest.keyClick(track, Qt.Key.Key_Return)
    assert editor.notes() == [(0.5, 12, "01")]
    QTest.keyClick(track, Qt.Key.Key_Home)
    QTest.keyClick(track, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert editor.seek.value() == 500
    QTest.keyClick(track, Qt.Key.Key_Delete)
    assert editor.notes() == []
    editor.undo()
    assert len(editor.notes()) == 1
    editor.dirty = False
    editor.close()


def test_phrase_cross_difficulty_undo_and_reset(monkeypatch):
    from types import SimpleNamespace
    import numpy as np

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.project = SimpleNamespace(duration=10, wave=np.zeros(200))
    editor.parts = []
    editor.charts = {
        1: [(0.5, 11, "0F"), (1.0, 12, "01"), (1.5, 11, "0F")],
        2: [],
        3: [],
    }
    editor.pages.setCurrentWidget(editor.body)
    editor.seek.setRange(0, 10000)
    editor.body.setEnabled(True)
    editor.show()
    app.processEvents()
    nav = editor.navigation
    for edge, ms in [("a", 500), ("b", 2000)]:
        editor.seek.setValue(ms)
        nav.endpoint(edge)
    nav.copy()
    editor.level.setCurrentIndex(1)
    editor.seek.setValue(3000)
    nav.insert()
    inserted = editor.notes().copy()
    assert inserted == [(3.0, 11, "0F"), (3.5, 12, "01"), (4.0, 11, "0F")]
    nav.insert()
    assert editor.notes() == inserted
    assert "冲突" in editor.status.text()
    editor.undo()
    assert editor.notes() == []
    editor.redo()
    assert editor.notes() == inserted
    editor.level.setCurrentIndex(0)
    nav.transform("mirror")
    assert editor.notes()[1] == (1.0, 11, "01")
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No
    )
    nav.transform("remove")
    assert len(editor.notes()) == 3
    nav.restore(nav.state)
    assert not nav.phrase
    editor.dirty = False
    editor.close()


def test_history_offsets_are_lazy_and_apply_once_after_redo():
    app = QApplication.instance() or QApplication([])
    w = Editor()
    w.charts = {1: [(0.0, 11, "01")], 2: [], 3: []}
    w.commit_notes([(0.0, 11, "01"), (1.0, 12, "04")])
    snapshot = w.history[0][1]
    w.offset.setValue(150)
    w.offset.setValue(320)
    assert w.history[0][1] is snapshot
    w.undo()
    assert w.notes() == [(0.32, 11, "01")]
    w.offset.setValue(-13)
    w.redo()
    assert w.notes() == [(-0.013, 11, "01"), (0.987, 12, "04")]
    w.offset.setValue(0)
    assert w.notes() == [(0.0, 11, "01"), (1.0, 12, "04")]
    w.dirty = False
    w.close()
    app.processEvents()


def test_bpm_shortcuts_do_not_destroy_manual_edits():
    from types import SimpleNamespace

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.project = SimpleNamespace(bpm=185.0)
    editor.charts = {1: [(0.12, 11, "01")], 2: [], 3: []}
    editor.body.setEnabled(True)
    editor.bpm.setValue(185.0)
    editor.applied = editor.signature()
    editor.half.click()
    assert editor.bpm.value() == 92.5 and editor.pending()
    editor.twice.click()
    assert editor.bpm.value() == 185.0 and not editor.pending()
    editor.twice.click()
    assert editor.bpm.value() == 185.0
    assert "超出" in editor.status.text()
    editor.bpm.setValue(40)
    editor.original_tempo.click()
    assert editor.bpm.value() == 185.0
    assert editor.notes() == [(0.12, 11, "01")]
    editor.dirty = False
    editor.close()
    app.processEvents()


def test_multi_drop_routes_to_batch_without_switching_dirty_song(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtCore import QMimeData, QUrl

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.dirty = True
    submitted = []

    class Batch:
        def __init__(self, parent, files, folder, cfg):
            submitted.append(files)

        def exec(self):
            return 0

    monkeypatch.setattr("musedashcustom.gui.BatchDialog", Batch)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    first = tmp_path / "a.Flac"
    second = tmp_path / "song.wav"
    first.touch()
    second.touch()
    mime = QMimeData()
    accepted = []
    event = SimpleNamespace(
        mimeData=lambda: mime,
        ignore=lambda: accepted.append(False),
        acceptProposedAction=lambda: accepted.append(True),
    )
    mime.setUrls([QUrl.fromLocalFile(str(first)), QUrl.fromLocalFile(str(tmp_path))])
    editor.dropEvent(event)
    assert submitted == [[first, second]] and editor.dirty
    mime.setUrls([QUrl("https://example.org/media")])
    editor.dropEvent(event)
    assert accepted == [True, False] and len(submitted) == 1
    editor.dirty = False
    editor.close()
    app.processEvents()


def test_compact_editor_keeps_actions_visible_at_800x520():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QTabWidget
    import numpy as np

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.project = SimpleNamespace(duration=1184, wave=np.ones(1800))
    editor.parts = []
    editor.charts = {
        i: [(0.5, 11, "0F"), (0.7, 12, "04"), (4, 11, "0F")] for i in (1, 2, 3)
    }
    editor.pages.setCurrentWidget(editor.body)
    editor.body.setEnabled(True)
    editor.tool.setCurrentIndex(2)
    editor.level.setCurrentIndex(2)
    editor.loop.setText("循环 A/B")
    # Native styles can request wider buttons than the Linux offscreen theme.
    for button in (editor.half, editor.twice, editor.original_tempo):
        button.setMinimumWidth(80)
    editor.first.setMinimumWidth(100)
    editor.first_here.setMinimumWidth(120)
    editor.resize(800, 520)
    editor.show()
    for _ in range(3):
        app.processEvents()
    assert editor.compact and editor.size().width() == 800
    for control in (
        editor.save,
        editor.inspect_button,
        editor.play,
        editor.tool,
        editor.track,
        editor.hold_time,
    ):
        assert control.isVisible() and editor.rect().contains(
            control.mapTo(editor, control.rect().bottomRight())
        )
    tabs = editor.findChild(QTabWidget)
    for i in range(tabs.count()):
        tabs.setCurrentIndex(i)
        app.processEvents()
        assert tabs.currentWidget().horizontalScrollBar().maximum() == 0, tabs.tabText(
            i
        )
    editor.resize(1200, 790)
    app.processEvents()
    assert not editor.compact and editor.brush_help.isVisible()
    editor.dirty = False
    editor.close()


def test_export_cues_without_audio_backend(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    editor.try_demo()

    def wait():
        deadline = time.monotonic() + 30
        while editor.worker and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert not editor.worker

    wait()
    editor.level.setCurrentIndex(2)
    editor.mark()
    out = tmp_path / "practice.ogg"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    editor.guide_button.click()
    wait()
    assert out.read_bytes()[:4] == b"OggS"
    assert not editor.player and editor.dirty
    editor.dirty = False
    editor.close()


def test_settings_wheel_and_plain_feedback():
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QTabWidget

    app = QApplication.instance() or QApplication([])
    w = Editor()
    w.pages.setCurrentWidget(w.body)
    w.body.setEnabled(True)
    w.resize(800, 520)
    w.show()
    w.activateWindow()
    app.processEvents()
    w.title.setFocus()
    tabs = w.findChild(QTabWidget)
    scroll = tabs.currentWidget().verticalScrollBar()
    scroll.setValue(scroll.maximum())

    def wheel():
        event = QWheelEvent(
            QPointF(5, 5),
            QPointF(5, 5),
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        app.sendEvent(w.bpm, event)

    original = w.bpm.value()
    wheel()
    assert w.bpm.value() == original and scroll.value() < scroll.maximum()
    w.bpm.setFocus()
    app.processEvents()
    wheel()
    assert w.bpm.value() > original
    w.status.setText("<b>untrusted filename</b>\n" + "long text " * 60)
    assert w.details.isVisible() and w.status.textFormat() == Qt.TextFormat.PlainText
    w.status.setText("OK")
    assert not w.details.isVisible()
    w.dirty = False
    w.close()


def test_measure_editor_scope_and_cancel():
    from types import SimpleNamespace
    from musedashcustom.tempo_editor import TempoEditor
    from musedashcustom.album import Project
    from musedashcustom.session import Settings

    app = QApplication.instance() or QApplication([])
    w = Editor()
    p = SimpleNamespace(duration=32.0, events=[], grids={}, _estimated=None)
    p.grid = Project.grid.__get__(p)
    p.estimate_grid = Project.estimate_grid.__get__(p)
    w.project = p
    cfg = Settings(bpm=120, start=2, variable=True)
    panel = TempoEditor(w, cfg, 2)
    panel.bar.setValue(5)
    panel.tempo.setValue(160)
    panel.put()
    assert panel.grid.seconds[-1] == 8
    assert panel.table.item(0, 2).text() == "00:10.000"
    panel.bar.setValue(990)
    panel.put()
    assert len(panel.grid.changes) == 1
    panel.reject()
    assert not p.grids
    panel = TempoEditor(w, cfg, 2)
    panel.bar.setValue(4)
    panel.tempo.setValue(90)
    panel.put()
    panel.accept()
    assert list(p.grids) == [2]
    assert p.grid(cfg, 2).changes == [(4, 90)]
    panel = TempoEditor(w, cfg, 2)
    panel.all.setChecked(True)
    panel.accept()
    assert set(p.grids) == {1, 2, 3}
    panel = TempoEditor(w, cfg, 1)
    panel.table.selectRow(0)
    panel.remove()
    assert panel.grid.changes == []
    panel.restore()
    assert panel.grid.changes == [(4, 90)]
    panel.reject()
    w.close()
    app.processEvents()


def test_save_shortcut_survives_caption_change_and_protects_external_edits(
    tmp_path, monkeypatch
):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from types import SimpleNamespace
    from musedashcustom.album import Project

    app = QApplication.instance() or QApplication([])
    w = Editor()
    w.show()
    w.activateWindow()
    w.try_demo()
    deadline = time.monotonic() + 30
    while w.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    first = tmp_path / "save.mdc"
    second = tmp_path / "new.mdc"
    calls = []

    def save(*a, **kw):
        calls.append(a[2])
        return str(first if len(calls) == 1 else second), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save)
    for title in ("第一次", "第二次"):
        w.title.setText(title)
        w.mark()
        w.title.setFocus()
        app.processEvents()
        assert not w.save_file.shortcut().isEmpty()
        QTest.keyClick(w.title, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        deadline = time.monotonic() + 2
        while w.dirty and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        assert not w.dirty and w.document_path == first, (calls, w.status.text())
    assert len(calls) == 1
    work = tmp_path / "load"
    work.mkdir()
    assert Project(first, work).title == "第二次"
    first.write_bytes(b"some other app")
    w.mark()
    assert not w.save_project() and w.dirty
    assert first.read_bytes() == b"some other app"
    QTest.keyClick(
        w.title,
        Qt.Key.Key_S,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    app.processEvents()
    assert second.exists() and len(calls) == 2
    assert not w.dirty
    for state in [True, False]:
        w.player = SimpleNamespace(isPlaying=lambda: state)
        w.playback_state()
        assert not w.play.shortcut().isEmpty()
    w.player = None
    w.close()


def test_dependent_controls_keep_choices_without_enabling_impossible_combinations():
    app = QApplication.instance() or QApplication([])
    e = Editor()
    e.pages.setCurrentWidget(e.body)
    e.body.setEnabled(True)
    e.show()
    app.processEvents()
    e.features["holds"].setChecked(False)
    assert not e.features["cross"].isEnabled()
    e.features["holds"].setChecked(True)
    assert e.features["cross"].isEnabled()
    e.pulse.setCurrentIndex(1)
    assert not e.features["holds"].isEnabled() and not e.features["cross"].isEnabled()
    assert not e.variable.isEnabled()
    e.pulse.setCurrentIndex(0)
    e.special.setChecked(False)
    assert not any(w.isEnabled() for w in e.features.values())
    e.special.setChecked(True)
    assert e.features["holds"].isEnabled() and e.features["cross"].isChecked()
    e.level_checks[1].setChecked(False)
    assert not e.stars[1].isEnabled() and e.stars[1].value() == 6
    e.close()


def test_temp_creation_failure_recovers_without_losing_edits(monkeypatch):
    import errno

    app = QApplication.instance() or QApplication([])
    e = Editor()
    e.show()
    e.try_demo()

    def settle():
        end = time.monotonic() + 30
        while e.worker and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        assert not e.worker

    settle()
    source = e.project
    assert source

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr("musedashcustom.workers.workspace", full)
    e.load(source.source)
    settle()
    assert e.project is source and e.body.isEnabled()
    assert "空间不足" in e.status.text()
    assert e.details.isVisible()
    monkeypatch.setattr("musedashcustom.gui.tempfile.TemporaryDirectory", full)
    e.setup_click()
    assert not e.hit.isEnabled()
    temp = source.folder
    demo = source.source
    e.close()
    assert not temp.exists() and not demo.exists()
