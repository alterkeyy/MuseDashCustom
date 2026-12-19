"""Non-destructive chart inspection with navigation back to the editor."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .navigation import clock


class Review(QDialog):
    def __init__(self, editor, heading, lines, profiles, origin):
        super().__init__(editor)
        self.setWindowTitle("导出预检")
        self.editor = editor
        self.origin = origin
        self.setMinimumWidth(570)
        frame = QVBoxLayout(self)
        if editor.height() < 620:
            scroll = QScrollArea()
            content = QWidget()
            scroll.setWidgetResizable(True)
            scroll.setWidget(content)
            frame.addWidget(scroll, 1)
            self.resize(600, max(420, editor.height() - 40))
            layout = QVBoxLayout(content)
        else:
            layout = frame
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel("导出预检")
        title.setObjectName("logo")
        layout.addWidget(title)
        layout.addWidget(QLabel(heading))
        self.targets = []
        for i, (level, profile) in enumerate(profiles.items()):
            box = QWidget()
            box.setObjectName("panel")
            panel = QVBoxLayout(box)
            panel.setContentsMargins(14, 12, 14, 12)
            summary = QLabel(lines[i])
            summary.setWordWrap(True)
            summary.setObjectName("accent")
            panel.addWidget(summary)
            lanes = profile["lanes"]
            desc = QLabel(
                f"空中 {lanes['air']}    地面 {lanes['ground']}    双押 {lanes['both']}"
            )
            desc.setObjectName("muted")
            panel.addWidget(desc)
            row = QHBoxLayout()
            for key, caption in (("peak", "密集段"), ("gap", "空档")):
                at = profile[key + "_at"]
                ms = round((origin + at) * 1000)
                value = (
                    f"{profile['peak_groups']} 组 / 2 秒"
                    if key == "peak"
                    else f"{profile['gap_seconds']:.2f} 秒"
                )
                button = QPushButton(f"{caption}  {value}   ·   {clock(ms)}")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(f"跳到原曲 {clock(ms)}")
                button.clicked.connect(
                    lambda checked=False, lvl=level, t=ms: self.jump(lvl, t)
                )
                if key == "gap":
                    button.setEnabled(profile["gap_seconds"] > 0)
                row.addWidget(button)
                self.targets.append(button)
            panel.addLayout(row)
            layout.addWidget(box)
        for line in lines[len(profiles) :]:
            warning = QLabel(line)
            warning.setStyleSheet("color:#ffbf86")
            layout.addWidget(warning)
        help_text = QLabel(
            "点击时间返回原曲位置。空档不含首尾静音，长按和连打按持续区间计算。"
        )
        help_text.setObjectName("muted")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        close = QPushButton("返回编辑")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        frame.addWidget(close)

    def jump(self, level, ms):
        e = self.editor
        if e.player:
            e.player.pause()
        if e.navigation.state.span:
            e.loop.setChecked(False)
        e.level.setCurrentIndex(level - 1)
        e.seek.setValue(ms)
        self.accept()
        e.track.setFocus()
