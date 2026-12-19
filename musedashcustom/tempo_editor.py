"""Edit the active difficulty's measure-aligned tempo changes transactionally."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .chart import LEVELS
from .feedback import CheckBox
from .navigation import clock
from .timing import SLOTS, BeatGrid


class TempoEditor(QDialog):
    def __init__(self, parent, cfg, level):
        super().__init__(parent)
        self.project = parent.project
        self.cfg = cfg
        self.level = level
        self.full = cfg.audio_duration(self.project.duration)
        self.setWindowTitle(f"变速小节 · {LEVELS[level][0]}")
        self.resize(580, 430)
        layout = QVBoxLayout(self)
        intro = QLabel(
            f"第 1 小节    {cfg.bpm:g} BPM      ·      原曲起点 {clock(round(cfg.start * 1000))}"
        )
        intro.setObjectName("accent")
        layout.addWidget(intro)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["小节", "BPM", "原曲位置"])
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAccessibleName("变速事件列表")
        self.table.currentCellChanged.connect(self.select)
        layout.addWidget(self.table)
        self.bar = QSpinBox()
        self.bar.setRange(2, 999)
        self.bar.setSuffix(" 小节")
        self.bar.setAccessibleName("变速起始小节")
        self.tempo = QSpinBox()
        self.tempo.setRange(40, 255)
        self.tempo.setSuffix(" BPM")
        self.tempo.setAccessibleName("新速度")
        row = QHBoxLayout()
        row.addWidget(self.bar)
        row.addWidget(self.tempo)
        for name, slot in [("添加或修改", self.put), ("删除所选", self.remove)]:
            button = QPushButton(name)
            button.clicked.connect(slot)
            row.addWidget(button)
        layout.addLayout(row)
        tools = QHBoxLayout()
        self.all = CheckBox("应用到三档")
        tools.addWidget(self.all)
        tools.addStretch()
        for name, slot in [
            ("自动估计", self.estimate),
            ("清空", lambda: self.set_grid([])),
            ("还原", self.restore),
        ]:
            button = QPushButton(name)
            button.clicked.connect(slot)
            tools.addWidget(button)
        layout.addLayout(tools)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(38)
        layout.addWidget(self.message)
        actions = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        actions.button(QDialogButtonBox.StandardButton.Save).setText("应用变速")
        actions.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)
        self.initial = self.project.grid(cfg, level)
        self.restore()
        near = (parent.seek.value() / 1000) - cfg.start
        self.bar.setValue(round(self.grid.position(near) / SLOTS) + 1)
        self.tempo.setValue(round(cfg.bpm))

    def restore(self):
        self.set_grid(self.initial.changes)

    def estimate(self):
        self.set_grid(self.project.estimate_grid(self.cfg).changes)

    def set_grid(self, changes):
        grid = BeatGrid(self.cfg.bpm, changes, origin=self.cfg.start)
        if grid.changes and grid.seconds[-1] >= self.full:
            self.message.setText(
                "变速点超出歌曲范围。修改没有生效，请降低小节编号或检查前面的速度。"
            )
            return False
        self.grid = grid
        self.table.setRowCount(len(grid.changes))
        for i, (measure, bpm) in enumerate(grid.changes):
            location = clock(round(1000 * (self.cfg.start + grid.seconds[i + 1])))
            for j, value in enumerate((str(measure), str(bpm), location)):
                self.table.setItem(i, j, QTableWidgetItem(value))
        self.message.setText(
            "修改网格不会移动手动音符。改变主 BPM 或裁剪起点后会暂用自动估计。"
        )
        return True

    def select(self, row, *_):
        if not 0 <= row < len(self.grid.changes):
            return
        measure, bpm = self.grid.changes[row]
        self.bar.setValue(measure)
        self.tempo.setValue(bpm)

    def put(self):
        updates = dict(self.grid.changes)
        updates[self.bar.value()] = self.tempo.value()
        if self.set_grid(sorted(updates.items())):
            self.table.selectRow(sorted(updates).index(self.bar.value()))

    def remove(self):
        i = self.table.currentRow()
        if i < 0:
            self.message.setText("请先选择要删除的变速小节")
            return
        self.set_grid(self.grid.changes[:i] + self.grid.changes[i + 1 :])

    def accept(self):
        levels = LEVELS if self.all.isChecked() else (self.level,)
        self.project.grids = {
            **self.project.grids,
            **{level: self.grid for level in levels},
        }
        super().accept()
