"""Keyboard navigation and A/B practice controls for the Qt editor."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QWidget,
)

from .markers import Markers
from .phrases import copy_phrase, paste, transformed


def clock(ms):
    if ms is None:
        return "—"
    return f"{ms // 60000:02d}:{ms % 60000 / 1000:06.3f}"


class Navigation:
    def __init__(self, e, form):
        self.e = e
        self.state = Markers()
        self.shortcuts = []
        self.phrase = None
        self.region = QLabel()
        self.region.setWordWrap(True)
        form.addRow(self.region)

        def buttons(*options):
            widget = QWidget()
            line = QHBoxLayout(widget)
            line.setContentsMargins(0, 0, 0, 0)
            for text, fn, key in options:
                button = QPushButton(text)
                button.clicked.connect(fn)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                if key:
                    button.setToolTip(key)
                    shortcut = QShortcut(key, e.body)
                    shortcut.activated.connect(fn)
                    self.shortcuts.append(shortcut)
                line.addWidget(button)
            form.addRow(widget)

        buttons(
            ("设 A", lambda: self.endpoint("a"), "Ctrl+["),
            ("设 B", lambda: self.endpoint("b"), "Ctrl+]"),
            ("清除", self.clear, None),
        )
        buttons(
            ("复制区间", self.copy, "Ctrl+Shift+C"),
            ("粘贴到白线", self.insert, "Ctrl+Shift+V"),
        )
        buttons(
            ("上下镜像", lambda: self.transform("mirror"), None),
            ("删除区间", lambda: self.transform("remove"), None),
        )
        self.clip_info = QLabel("可跨难度粘贴，不覆盖已有音符")
        self.clip_info.setWordWrap(True)
        form.addRow(self.clip_info)
        self.label = QLineEdit()
        self.label.setMaxLength(48)
        self.label.setPlaceholderText("段落名称，例如「副歌入口」")
        self.label.returnPressed.connect(self.add)
        form.addRow(self.label)
        buttons(("添加书签", self.add, "Ctrl+B"), ("删除所选", self.remove, None))
        self.list = QListWidget()
        self.list.setMinimumHeight(105)
        self.list.setAccessibleName("段落书签，按回车跳转")
        self.list.itemClicked.connect(self.jump)
        self.list.itemActivated.connect(self.jump)
        form.addRow(self.list)
        buttons(
            ("上一处", lambda: self.step(-1), "Ctrl+PgUp"),
            ("下一处", lambda: self.step(1), "Ctrl+PgDown"),
        )
        help_text = QLabel(
            "在波形上定位后设 A、B 点。两点都设置后将启用区间循环，不改变导出裁剪。"
        )
        help_text.setWordWrap(True)
        form.addRow(help_text)
        self.render()

    def copy(self):
        try:
            self.phrase = copy_phrase(self.e.notes(), self.state.span)
        except ValueError as exc:
            self.e.status.setText(str(exc))
            return
        self.clip_info.setText(
            f"已复制 {self.phrase.length:.3f} 秒 · {len(self.phrase.events)} 个事件"
        )
        self.e.status.setText("可切换难度，在白线处粘贴 · Ctrl+Shift+V")

    def insert(self):
        try:
            at = self.e.snap_time(self.e.seek.value() / 1000)
            result = paste(self.e.notes(), self.phrase, at, self.e.project.duration)
        except ValueError as exc:
            self.e.status.setText(str(exc))
            return
        self.e.commit_notes(result)
        self.e.status.setText(f"已粘贴至 {at:.3f} 秒 · Ctrl+Z 可撤销")

    def transform(self, operation):
        try:
            result = transformed(self.e.notes(), self.state.span, operation)
        except ValueError as exc:
            self.e.status.setText(str(exc))
            return
        if operation == "remove":
            button = QMessageBox.StandardButton
            count = len(self.e.notes()) - len(result)
            if (
                QMessageBox.question(
                    self.e,
                    "删除当前难度的区间",
                    "删除 A/B 范围中的 " + str(count) + " 个事件？",
                    button.Yes | button.No,
                    button.No,
                )
                != button.Yes
            ):
                return
        self.e.commit_notes(result)
        self.e.status.setText("区间编辑完成 · Ctrl+Z 可撤销")

    def render(self):
        self.region.setText(f"A   {clock(self.state.a)}     B   {clock(self.state.b)}")
        self.list.clear()
        for pos, title in self.state.bookmarks:
            self.list.addItem(f"{clock(pos)}    {title}")
        if hasattr(self.e, "overview"):
            self.e.overview.update()
            self.e.track.update()

    def restore(self, marks):
        self.label.clear()
        self.phrase = None
        self.clip_info.setText("可跨难度粘贴，不覆盖已有音符")
        self.state = marks
        self.e.loop.setChecked(False)
        self.e.update_loop()
        self.render()

    def change(self, new):
        if not self.e.project or self.e.worker:
            return False
        try:
            new.checked(self.e.seek.maximum())
        except ValueError as exc:
            self.e.status.setText(str(exc))
            return False
        if new != self.state:
            self.state = new
            self.e.project.markers = new
            self.e.mark()
            self.render()
        return True

    def endpoint(self, side):
        new = replace(self.state, **{side: self.e.seek.value()})
        if self.change(new):
            if new.span:
                self.e.loop.setChecked(True)
                self.e.seek.setValue(new.a)
            self.e.update_loop()
            self.e.status.setText(
                f"已设置 {side.upper()} 点 · {clock(getattr(new, side))}"
            )

    def clear(self):
        if self.change(replace(self.state, a=None, b=None)):
            self.e.loop.setChecked(False)
            self.e.update_loop()

    def add(self):
        ms = self.e.seek.value()
        if self.change(self.state.put(ms, self.label.text())):
            self.label.clear()
            self.list.setCurrentRow(
                next(
                    i for i, entry in enumerate(self.state.bookmarks) if entry[0] == ms
                )
            )
            self.e.status.setText("已记录书签 · " + clock(ms))

    def remove(self):
        i = self.list.currentRow()
        if i >= 0:
            self.change(self.state.without(self.state.bookmarks[i][0]))

    def jump(self, item):
        self.e.seek.setValue(self.state.bookmarks[self.list.row(item)][0])

    def step(self, direction):
        ms = self.state.next(self.e.seek.value(), direction)
        if ms is not None:
            self.e.seek.setValue(ms)
            self.list.setCurrentRow(
                next(i for i, m in enumerate(self.state.bookmarks) if m[0] == ms)
            )
