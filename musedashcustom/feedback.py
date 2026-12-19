"""Keyboard-readable task feedback and wheel handling for scrollable settings."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
)


class CheckBox(QCheckBox):
    """Add a shape cue to the colored indicator without changing Qt semantics."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, option, self
        )
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(rect.center())
        p.setPen(
            QPen(QColor("#142335"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        p.drawLine(-4, 0, -1, 3)
        p.drawLine(-1, 3, 4, -3)
        p.end()


class SettingsWheel(QObject):
    """Only a deliberately focused value field should consume wheel input."""

    def __init__(self, panel):
        super().__init__(panel)
        for control_type in (QComboBox, QAbstractSpinBox):
            for field in panel.findChildren(control_type):
                field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                field.installEventFilter(self)

    def eventFilter(self, field, event):
        if event.type() != QEvent.Type.Wheel or field.hasFocus():
            return False
        if isinstance(field, QComboBox) and field.view().isVisible():
            return False
        parent = field.parentWidget()
        while parent and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent:
            QApplication.sendEvent(parent.viewport(), event)
            return True
        return False


class Status(QLabel):
    def __init__(self, text, details):
        super().__init__(text)
        self.details = details
        self.setObjectName("muted")
        self.setWordWrap(True)
        self.setMaximumHeight(42)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.details.clicked.connect(self.show_text)
        self.details.setAccessibleName("查看完整状态消息")
        self.details.setToolTip("Ctrl+I")
        self.details.setShortcut("Ctrl+I")
        self.details.hide()

    def setText(self, text):
        super().setText(text)
        self.setAccessibleDescription(text)
        self.details.setVisible(
            "\n" in text
            or self.fontMetrics().horizontalAdvance(text)
            > max(340, self.window().width() - 240)
        )

    def show_text(self):
        dialog = QDialog(self.window())
        dialog.setWindowTitle("完整状态消息")
        dialog.resize(570, 300)
        layout = QVBoxLayout(dialog)
        info = QPlainTextEdit(dialog)
        info.setPlainText(self.text())
        info.setReadOnly(True)
        layout.addWidget(info)
        close = QPushButton("关闭")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()
