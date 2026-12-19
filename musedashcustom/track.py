"""Two-lane viewport. All edits use the editor transaction and undo path."""

from math import ceil, floor

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QShortcut
from PySide6.QtWidgets import QWidget

from .gameplay import BRUSHES, RANGES, objects_at
from .timeline import Timeline


class Track(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.drag = None
        self.timeline = Timeline(())
        self.setMouseTracking(True)
        self.setMinimumHeight(148)
        self.lane = 11
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("双轨编辑器")
        self.setAccessibleDescription(
            "上下选轨，左右移动。Shift 加左右跳至相邻音符，回车添加，Delete 删除。"
        )
        self.setToolTip("Alt+E 聚焦时间轴。" + self.accessibleDescription())
        self.focus_key = QShortcut("Alt+E", editor.body)
        self.focus_key.activated.connect(self.setFocus)

    def keyboard_status(self):
        e = self.editor
        lane = "空中" if self.lane == 11 else "地面"
        ms = e.seek.value()
        found = objects_at(e.notes(), ms / 1000, self.lane, 0.015)
        obj = BRUSHES[found[0][2]] if found else "空位"
        text = f"{lane} · {ms / 1000:.3f} s · {obj} · 回车添加 / Delete 删除"
        self.setAccessibleName("双轨编辑器 · " + text)
        e.status.setText(text)
        self.update()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.editor.project:
            self.keyboard_status()

    def step(self, direction, by_event):
        e = self.editor
        ms = e.seek.value()
        if by_event:
            point = self.timeline.adjacent(ms, direction)
            if point is None:
                return
            ms, lane = point
            self.lane = lane
        elif e.snap.currentIndex():
            grid, origin, step = e.snap_grid()
            tick = grid.position(ms / 1000 - origin + direction * 0.00051) / step
            next_tick = floor(tick) + 1 if direction > 0 else ceil(tick) - 1
            ms = round(1000 * (grid.at(step * next_tick) + origin))
        else:
            ms += direction * 10
        e.seek.setValue(ms)

    def keyPressEvent(self, event):
        key = event.key()
        e = self.editor
        if not e.project or e.worker:
            return super().keyPressEvent(event)
        if key not in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Delete,
            Qt.Key.Key_Backspace,
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
            Qt.Key.Key_Escape,
        ):
            return super().keyPressEvent(event)
        if e.player and e.player.isPlaying():
            e.player.pause()
        if key == Qt.Key.Key_Escape:
            self.drag = None
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.lane = 11 if key == Qt.Key.Key_Up else 12
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.step(
                1 if key == Qt.Key.Key_Right else -1,
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier,
            )
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            e.seek.setValue(0 if key == Qt.Key.Key_Home else e.seek.maximum())
        else:
            if event.isAutoRepeat():
                return
            remove = key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
            at = e.seek.value() / 1000
            e.edit(at if remove else e.snap_time(at), self.lane, remove)
            return
        self.keyboard_status()

    @property
    def span(self):
        return (3, 6, 12)[self.editor.zoom.currentIndex()]

    def time(self, x):
        return self.editor.seek.value() / 1000 + (x / self.width() - 0.25) * self.span

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#101425"))
        start = self.time(0)
        if self.editor.project:
            for t, name in self.editor.parts:
                if start < t < start + self.span:
                    x = round((t - start) * self.width() / self.span)
                    p.setPen(QColor("#a89bea"))
                    p.drawText(x + 6, self.height() - 11, name)
        w = self.width() / self.span

        def pos(t):
            return round((t - start) * w)

        region = self.editor.navigation.state.span
        if region:
            left, right = (pos(ms / 1000) for ms in region)
            p.fillRect(
                max(0, left),
                25,
                max(0, min(self.width(), right) - max(0, left)),
                self.height() - 25,
                QColor(171, 148, 250, 24),
            )
            p.setPen(QColor("#ffbf86"))
            for x, name in ((left, "A"), (right, "B")):
                if 0 <= x <= self.width():
                    p.drawLine(x, 25, x, self.height())
                    p.drawText(x + 5, 42, name)
        if self.editor.snap.currentIndex():
            grid, origin, step = self.editor.snap_grid()
            p.setPen(QColor("#21263f"))
            for tick in grid.ticks(start - origin, start + self.span - origin, step):
                x = pos(tick + origin)
                p.drawLine(x, 28, x, self.height())
        p.setPen(QColor("#343b55"))
        for i in range(int(start) - 1, int(start) + self.span + 2):
            x = pos(i)
            p.drawLine(x, 28, x, self.height())
            if i >= 0:
                p.drawText(x + 5, 20, f"{i}s")
        for lane, color, name in [(11, "#62e8cc", "空"), (12, "#ff8978", "地")]:
            y = round(self.height() * (0.37 if lane == 11 else 0.76))
            p.setPen(QColor(color))
            p.drawLine(0, y, self.width(), y)
            p.drawText(8, y - 14, name)
            held = None
            for t, _, kind in self.timeline.visible(lane, start, start + self.span):
                if kind in RANGES:
                    if held is None:
                        held = t
                    else:
                        p.fillRect(
                            pos(held),
                            y - 5,
                            pos(t) - pos(held),
                            10,
                            QColor("#ffbc52" if kind == "0G" else color),
                        )
                        held = None
                if not start <= t <= start + self.span:
                    continue
                if kind == "0E" and lane == 11:
                    p.setPen(QColor("#bb93ff"))
                    p.drawLine(pos(t), y, pos(t), round(self.height() * 0.76))
                    p.setPen(QColor(color))
                r = {"0A": 13, "04": 10, "0E": 11}.get(kind, 8)
                p.setBrush(QColor(color))
                if kind == "0H":
                    p.fillRect(pos(t) - 9, y - 9, 18, 18, QColor("#ffe565"))
                else:
                    glyph = {
                        "0E": "双",
                        "0G": "连",
                        "21": "幽",
                        "22": "♥",
                        "23": "♪",
                        "02": "↑",
                        "03": "↓",
                        "0A": "大",
                    }.get(kind)
                    if glyph:
                        r = 12
                        p.setBrush(
                            QColor(
                                {
                                    "0E": "#cba7ff",
                                    "0G": "#ffc565",
                                    "22": "#ff9fc4",
                                    "23": "#ffe695",
                                    "21": "#d4defc",
                                }.get(kind, color)
                            )
                        )
                    p.drawEllipse(pos(t) - r, y - r, 2 * r, 2 * r)
                    if glyph:
                        p.setPen(QColor("#141829"))
                        p.drawText(
                            pos(t) - r,
                            y - r,
                            2 * r,
                            2 * r,
                            Qt.AlignmentFlag.AlignCenter,
                            glyph,
                        )
                        p.setPen(QColor(color))
        if self.drag:
            a, lane, _, b, _ = self.drag
            y = round(self.height() * (0.37 if lane == 11 else 0.76))
            p.fillRect(
                min(pos(a), pos(b)),
                y - 8,
                abs(pos(a) - pos(b)) + 2,
                16,
                QColor(238, 231, 255, 166),
            )
            p.setPen(QColor("#dcceff"))
            p.drawText(pos(b) + 3, y - 17, f"{abs(a - b):.2f} s")
        if self.hasFocus():
            y = round(self.height() * (0.37 if self.lane == 11 else 0.76))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor("#ffdb98"))
            p.drawRoundedRect(self.width() // 4 - 16, y - 16, 32, 32, 6, 6)
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.setPen(QColor("#ffffff"))
        p.drawLine(self.width() // 4, 0, self.width() // 4, self.height())
        p.end()

    def mousePressEvent(self, event):
        t = self.time(event.position().x())
        lane = 11 if event.position().y() < self.height() * 0.56 else 12
        e = self.editor
        self.lane = lane
        if event.button() == Qt.MouseButton.RightButton:
            e.edit(t, lane, True)
            return
        if e.player and e.player.isPlaying():
            e.player.pause()
        if event.button() != Qt.MouseButton.LeftButton:
            return
        target = objects_at(e.notes(), t, lane, 0.075)
        if (
            target
            and target[0][2] in RANGES
            and min(abs(t - n[0]) for n in target) < 0.075
        ):
            index = 0 if abs(target[0][0] - t) < abs(target[-1][0] - t) else 1
            self.drag = (
                target[1 - index][0],
                lane,
                target[0][2],
                target[index][0],
                target,
            )
        else:
            code = tuple(BRUSHES)[e.tool.currentIndex()]
            if code in RANGES:
                self.drag = (e.snap_time(t), lane, code, e.snap_time(t), ())
            else:
                e.edit(e.snap_time(t), lane, False)
        self.update()

    def mouseMoveEvent(self, event):
        if self.drag:
            a, lane, code, _, obj = self.drag
            self.drag = (
                a,
                lane,
                code,
                self.editor.snap_time(self.time(event.position().x())),
                obj,
            )
            self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        a, lane, code, _, obj = self.drag
        self.drag = None
        b = self.editor.snap_time(self.time(event.position().x()))
        if not obj and abs(b - a) < 0.06:
            b = a + self.editor.hold_time.value()
        self.editor.draw_range(min(a, b), max(a, b), lane, code, obj)
        self.update()
