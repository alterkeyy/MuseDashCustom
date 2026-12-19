"""Arrange and publish existing MDM files; no changes to open chart edits."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)
from .feedback import CheckBox
from .packs import DEFAULT_COLOR, collect_albums, metadata, create_pack
from .workers import MediaWorker


class PackJob(MediaWorker):
    def __init__(self, selection, path, expected):
        super().__init__()
        self.files = selection.files()
        self.title = selection.title.text().strip()
        self.color = selection.color.text()
        self.deep = selection.deep.isChecked()
        self.path = path
        self.expected = expected

    def process(self):
        create_pack(
            self.files,
            self.path,
            self.title,
            color=self.color,
            overwrite=self.expected is not None,
            expected=self.expected,
            deep=self.deep,
        )


class Collection(QDialog):
    def __init__(self, parent, files=()):
        super().__init__(parent)
        self.setWindowTitle("组合曲包 · CustomAlbums")
        self.resize(620, 430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        header = QHBoxLayout()
        layout.addLayout(header)
        self.title = QLineEdit()
        self.title.setPlaceholderText("曲包标题")
        self.title.setAccessibleName("曲包标题")
        self.title.setMaxLength(120)
        self.color = QLineEdit(DEFAULT_COLOR)
        self.color.setAccessibleName("标题颜色")
        self.color.setMaxLength(7)
        self.color.setFixedWidth(98)
        self.swatch = QPushButton("选色")
        self.swatch.clicked.connect(self.pick_color)
        self.color.textChanged.connect(self.update_color)
        for w in (self.title, self.color, self.swatch):
            header.addWidget(w)
        self.update_color()
        self.list = QListWidget()
        self.list.setAccessibleName("曲目顺序")
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setAlternatingRowColors(False)
        self.list.setStyleSheet(
            "QListWidget{background:#191d30;border:1px solid #434b6b;border-radius:9px;padding:6px} QListWidget::item{padding:6px} QListWidget::item:selected{background:#3e3866;color:white;border-radius:4px}"
        )
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        layout.addLayout(row)
        for text, slot in [
            ("添加 .mdm", self.add_files),
            ("添加目录", self.add_folder),
            ("上移", lambda: self.move(-1)),
            ("下移", lambda: self.move(1)),
            ("移出列表", self.remove),
        ]:
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            row.addWidget(b)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.deep = CheckBox("逐首深度解码检查")
        footer.addWidget(self.deep)
        footer.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save = QPushButton("选择输出位置  ↗")
        self.save.setObjectName("primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        footer.addWidget(self.save)
        self.refresh()
        if files:
            self.append(files)

    def update_color(self):
        color = QColor(self.color.text())
        self.swatch.setStyleSheet("color:" + color.name() if color.isValid() else "")

    def pick_color(self):
        color = QColorDialog.getColor(QColor(self.color.text()), self, "标题色")
        if color.isValid():
            self.color.setText(color.name())

    def files(self):
        return [
            Path(self.list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.list.count())
        ]

    def refresh(self):
        count = self.list.count()
        self.save.setEnabled(count > 0)
        self.status.setText(
            f"{count} 首 · 拖动调整顺序。曲包标题和文件名参与成绩标识，改名可能影响历史关联。"
            if count
            else "只收录已导出的 MDM。原文件和正在编辑的内容保持不变。"
        )

    def append(self, paths):
        if not paths:
            return
        try:
            entries = collect_albums([*self.files(), *paths])
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        for file, name in entries[self.list.count() :]:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, str(file))
            self.list.addItem(item)
        self.refresh()

    def add_files(self):
        paths = QFileDialog.getOpenFileNames(
            self, "选择自制谱", "", "CustomAlbums (*.mdm *.MDM)"
        )[0]
        self.append(paths)

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "添加目录下的 MDM")
        if path:
            self.append([path])

    def remove(self):
        i = self.list.currentRow()
        if i >= 0:
            self.list.takeItem(i)
        self.refresh()

    def move(self, step):
        i = self.list.currentRow()
        if i >= 0 and 0 <= i + step < self.list.count():
            self.list.insertItem(i + step, self.list.takeItem(i))
            self.list.setCurrentRow(i + step)

    def accept(self):
        try:
            metadata(self.title.text(), self.color.text())
            collect_albums(self.files())
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        super().accept()
