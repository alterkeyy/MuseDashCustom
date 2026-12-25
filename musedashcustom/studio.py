"""Studio layout and read/write bindings for per-song settings."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedLayout,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .chart import LEVELS
from .feedback import CheckBox, SettingsWheel, Status
from .gameplay import BRUSHES
from .navigation import Navigation
from .session import FEATURES, Settings

THEME = """
QWidget { background:#0e101b; color:#eff0fa; font-size:14px; }
QLabel,QCheckBox {background:transparent}
QWidget#panel,QWidget#panel QWidget {background:#181b2b}
QWidget#panel QLabel,QWidget#panel QCheckBox {background:transparent}
QWidget#panel {border-radius:16px}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPushButton,QWidget#panel QLineEdit,QWidget#panel QSpinBox,QWidget#panel QDoubleSpinBox,QWidget#panel QComboBox,QWidget#panel QPushButton {
 background:#262b41;selection-background-color:#6353bb;border:1px solid #353b54;border-radius:8px;padding:7px 10px}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus{border-color:#9684ff}
QPushButton:hover,QWidget#panel QPushButton:hover{background:#383f5f}
QPushButton:pressed{background:#525e85}
QPushButton#primary,QWidget#panel QPushButton#primary{background:#b9a7ff;color:#171431;border:0;font-weight:700;padding:10px 18px}
QPushButton#primary:hover{background:#d2c6ff}
QPushButton#mint{color:#0c2928;background:#65e8ce;font-weight:700;border:none;padding:9px 17px}
QPushButton:focus,QCheckBox:focus,QComboBox:focus,QLineEdit:focus,QListWidget:focus,QWidget#panel QPushButton:focus{border:1px solid #d9ceff}
QLabel#logo{font-size:21px;font-weight:800}
QLabel#muted{color:#9da7c4;font-size:13px}
QLabel#accent{color:#75e9d0;font-size:12px;font-weight:700}
QTabWidget::pane{border:0}
QTabBar::tab{color:#a8acc4;padding:10px 12px;background:#181b2b;border-bottom:2px solid #2a3047}
QTabBar::tab:selected{color:#c5b7ff;border-color:#b9a7ff}
QSlider::groove:horizontal{height:5px;background:#333953;border-radius:2px}
QSlider::sub-page:horizontal{background:#a994ff;border-radius:2px}
QSlider::handle:horizontal{width:14px;margin:-5px 0;border-radius:7px;background:#eae6ff}
QScrollArea{border:none}
QScrollBar:vertical{width:7px;background:#181b2b}
QScrollBar::handle:vertical{background:#464d6b;border-radius:3px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QCheckBox::indicator{width:15px;height:15px;border:1px solid #68708e;border-radius:5px}
QCheckBox::indicator:checked{background:#72e6cb;border:1px solid #72e6cb}
QCheckBox:disabled,QWidget#panel QCheckBox:disabled,QWidget#panel QSpinBox:disabled,QWidget#panel QDoubleSpinBox:disabled{color:#8d95b0}
QCheckBox::indicator:checked:disabled{background:#8894af;border:1px solid #8894af}
"""


COMPACT = """
QWidget {font-size:13px}
QLabel#logo{font-size:17px}
QPushButton,QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QWidget#panel QPushButton,QWidget#panel QLineEdit,QWidget#panel QComboBox,QWidget#panel QSpinBox,QWidget#panel QDoubleSpinBox{padding:5px 6px}
QPushButton#primary,QPushButton#mint {padding:7px 10px}
QTabBar::tab{padding:7px 9px}
"""


def resize_layout(e):
    compact = e.width() < 1050 or e.height() < 625
    if getattr(e, "compact", None) == compact:
        return
    e.compact = compact
    e.setStyleSheet(THEME + (COMPACT if compact else ""))
    e.version_label.setVisible(not compact)
    e.brush_help.setVisible(not compact)
    e.volume_caption.setVisible(not compact)
    e.volume.setFixedWidth(56 if compact else 80)
    e.track.setMinimumHeight(118 if compact else 148)
    e.side_panel.setFixedWidth(304 if compact else 334)
    e.side_panel.layout().setContentsMargins(
        *((10, 10, 10, 10) if compact else (16, 15, 16, 16))
    )
    e.side_panel.layout().setSpacing(6 if compact else 12)
    e.body.layout().setSpacing(12 if compact else 20)
    e.layout().setContentsMargins(*((12, 9, 12, 8) if compact else (24, 16, 24, 15)))
    e.layout().setSpacing(7 if compact else 12)
    e.controls.setSpacing(6 if compact else 11)
    e.intro.setContentsMargins(*((28, 20, 16, 20) if compact else (58, 35, 20, 35)))
    e.hero.setStyleSheet(
        f"font-size:{30 if compact else 40}px;font-weight:800;color:#fff;background:transparent;padding:14px 0"
    )
    e.refresh_counter()


def label(text, kind="muted"):
    w = QLabel(text)
    w.setObjectName(kind)
    return w


def action(text, slot, kind="", key=None):
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(slot)
    if key:
        b.setShortcut(key)
        b.setToolTip(key)
    return b


def line(layout, *items):
    row = QHBoxLayout()
    row.setSpacing(9)
    for w in items:
        if w is None:
            row.addStretch()
        else:
            row.addWidget(label(w) if isinstance(w, str) else w)
    layout.addLayout(row)
    return row


def box(lo, hi, val, suffix="", floating=False):
    w = QDoubleSpinBox() if floating else QSpinBox()
    w.setRange(lo, hi)
    w.setValue(val)
    w.setSuffix(suffix)
    w.setKeyboardTracking(False)
    if floating:
        w.setSingleStep(0.1)
    return w


def choices(names):
    w = QComboBox()
    w.addItems(names)
    return w


class Record(QWidget):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        bg = QLinearGradient(0, h, w, 0)
        bg.setColorAt(0, QColor("#1b1b38"))
        bg.setColorAt(0.56, QColor("#483780"))
        bg.setColorAt(1, QColor("#a474bd"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(self.rect()), 24, 24)
        p.setClipRect(self.rect().adjusted(1, 20, -1, -20))
        scale = min(w * 0.235, h * 0.42)
        p.translate(w * 0.755, h * 0.5)
        p.scale(scale / 200, scale / 200)
        for r, c in [
            (210, "#7563b1"),
            (202, "#181529"),
            (188, "#24213c"),
            (165, "#161329"),
            (100, "#1e1833"),
            (78, "#77e7cf"),
            (62, "#5ecdbd"),
            (17, "#161329"),
        ]:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c))
            p.drawEllipse(-r, -r, 2 * r, 2 * r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(85, 201, 7):
            p.setPen(QPen(QColor("#544e74"), 1))
            p.drawEllipse(-i, -i, 2 * i, 2 * i)
        p.rotate(-25)
        for i in range(-24, 25):
            height = (9 + ((i * 13) % 31)) * (1.7 if abs(i) > 8 else 0.22)
            p.setPen(
                QPen(
                    QColor("#ffbd99"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
                )
            )
            p.drawLine(i * 10, -int(height), i * 10, int(height))
        p.end()


class Overview(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.e = editor
        self.setFixedHeight(68)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _layer(self, wave, color):
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setPen(QPen(QColor(color), 2))
        for x in range(0, self.width(), 3):
            amp = round(28 * float(wave[int(x / self.width() * len(wave))]) ** 0.6)
            p.drawLine(x, 33 - amp, x, 35 + amp)
        p.end()
        return pixmap

    def paintEvent(self, event):
        e = self.e
        if not e.project or self.width() < 1:
            return
        w = self.width()
        wave = e.project.wave
        key = (w, self.devicePixelRatioF())
        if getattr(self, "_wave", None) is not wave or self._key != key:
            self._layers = [
                self._layer(wave, c) for c in ("#484b61", "#a192ed", "#6de9cc")
            ]
            self._wave = wave
            self._key = key
        p = QPainter(self)
        scale = w / e.project.duration
        x = round(e.seek.value() / 1000 * scale)
        first = round(e.start.value() * scale)
        last = round((e.end.value() or e.project.duration) * scale)
        p.drawPixmap(0, 0, self._layers[0])
        for right, layer in [(last, self._layers[1]), (min(x, last), self._layers[2])]:
            if right > first:
                p.setClipRect(first, 0, right - first, self.height())
                p.drawPixmap(0, 0, layer)
        p.setClipping(False)
        marks = e.navigation.state
        p.setPen(QPen(QColor("#ffbf86"), 2))
        for ms, _ in marks.bookmarks:
            point = round(ms / 1000 * scale)
            p.drawLine(point, 0, point, 8)
        for ms in (marks.a, marks.b):
            if ms is not None:
                point = round(ms / 1000 * scale)
                p.drawLine(point, 6, point, 63)
        if marks.span:
            p.fillRect(
                round(marks.a / 1000 * scale),
                63,
                max(1, round((marks.b - marks.a) / 1000 * scale)),
                4,
                QColor("#ffbf86"),
            )
        p.setPen(QColor("white"))
        p.drawLine(x, 1, x, 67)
        p.end()

    def mousePressEvent(self, event):
        self.e.seek.setValue(
            round(event.position().x() / self.width() * self.e.seek.maximum())
        )

    mouseMoveEvent = mousePressEvent


STYLES = ("balanced", "alternate", "mirror", "bass", "treble", "phrases")


def build(e, track):
    e.setStyleSheet(THEME)
    e.resize(1200, 790)
    root = QVBoxLayout(e)
    root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
    e.setMinimumSize(760, 480)
    root.setContentsMargins(24, 16, 24, 15)
    root.setSpacing(12)
    e.open = action("打开歌曲 / 工程", e.choose, "primary", "Ctrl+O")
    e.analysis_button = action("分析选项", e.analysis_options)
    e.pack_button = action("组曲包", lambda: e.make_collection(), "", "Ctrl+M")
    e.batch_button = action("批量制谱", e.batch)
    e.save_file = action("保存工程", e.save_project, "", "Ctrl+S")
    e.save_file.setEnabled(False)
    e.version_label = label(f"   STUDIO   /   {__version__}", "accent")
    line(
        root,
        label("◉  MuseDashCustom", "logo"),
        e.version_label,
        None,
        e.analysis_button,
        e.batch_button,
        e.pack_button,
        e.save_file,
        e.open,
    )
    e.pages = QStackedLayout()
    root.addLayout(e.pages, 1)
    welcome = Record()
    intro = e.intro = QVBoxLayout(welcome)
    intro.setContentsMargins(58, 35, 20, 35)
    intro.addStretch()
    intro.addWidget(label("M U S I C    /    C H A R T    S T U D I O", "accent"))
    hero = e.hero = QLabel("把喜欢的歌\n做成双轨谱面")
    hero.setStyleSheet(
        "font-size:40px;font-weight:800;color:#fff;background:transparent;padding:14px 0"
    )
    intro.addWidget(hero)
    desc = QLabel("拖入音视频、.mdc 工程或自制谱包\n多选或拖入文件夹可批量制谱。")
    desc.setStyleSheet("color:#dbd6f6;font-size:15px;background:transparent")
    intro.addWidget(desc)
    intro.addSpacing(25)
    e.new_button = action("＋   选择本地文件", e.choose, "mint")
    e.try_button = action("体验示例曲", e.try_demo)
    line(intro, e.new_button, e.try_button, None)
    intro.addStretch()
    e.pages.addWidget(welcome)
    e.body = QWidget()
    e.pages.addWidget(e.body)
    columns = QHBoxLayout(e.body)
    columns.setContentsMargins(0, 0, 0, 0)
    columns.setSpacing(20)
    left = e.side_panel = QWidget()
    left.setObjectName("panel")
    left.setFixedWidth(334)
    columns.addWidget(left)
    side = QVBoxLayout(left)
    side.setContentsMargins(16, 15, 16, 16)
    side.setSpacing(12)
    e.cover = QLabel()
    e.cover.setFixedSize(88, 88)
    head = QHBoxLayout()
    head.addWidget(e.cover)
    data = QVBoxLayout()
    data.addWidget(label("AUDIO   /   44.1 kHz", "accent"))
    e.duration_label = label("")
    data.addWidget(e.duration_label)
    covers = QPushButton("更换封面")
    menu = QMenu(covers)
    menu.addAction("选择图片…", e.pick_cover)
    e.embedded_action = menu.addAction(
        "使用音频内嵌封面", lambda: e.change_cover("embedded")
    )
    menu.addAction("恢复波形封面", lambda: e.change_cover("wave"))
    covers.setMenu(menu)
    data.addWidget(covers)
    head.addLayout(data, 1)
    side.addLayout(head)
    tabs = QTabWidget()
    side.addWidget(tabs)

    def page(name):
        panel = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        tabs.addTab(scroll, name)
        form = QFormLayout(panel)
        form.setContentsMargins(1, 16, 9, 8)
        form.setSpacing(10)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        return form

    song = page("歌曲")
    for key, name, hint in [
        ("title", "曲名", "文件名"),
        ("author", "作者", "Unknown"),
        ("designer", "谱师", "MuseDashCustom"),
        ("romanized", "罗马音", "可选"),
        ("keywords", "标签", "逗号分隔"),
    ]:
        field = QLineEdit()
        field.setPlaceholderText(hint)
        field.setMaxLength(150)
        setattr(e, key, field)
        song.addRow(name, field)
        field.textEdited.connect(e.mark)
    e.scene = choices([f"scene_0{i}" for i in range(1, 6)])
    song.addRow("场景", e.scene)
    e.scene.activated.connect(e.mark)
    e.bpm = box(40, 300, 120, "", True)
    e.bpm.valueChanged.connect(e.mark)
    bpm_row = QHBoxLayout()
    bpm_row.addWidget(e.bpm, 1)
    bpm_row.addWidget(action("敲击", e.tap_bpm, "", "Ctrl+T"))
    song.addRow("BPM", bpm_row)
    adjust = QHBoxLayout()
    adjust.setSpacing(4)
    e.half = action("÷ 2", lambda: e.change_tempo(0.5))
    e.twice = action("× 2", lambda: e.change_tempo(2))
    e.original_tempo = action("还原", lambda: e.change_tempo())
    for widget, description in [
        (e.half, "将当前 BPM 减半"),
        (e.twice, "将当前 BPM 加倍"),
        (e.original_tempo, "还原载入时的 BPM"),
    ]:
        widget.setAccessibleName(description)
        widget.setToolTip(description + "，不改变播放速度")
        adjust.addWidget(widget)
    song.addRow("节拍校准", adjust)
    e.offset = box(-5000, 5000, 0, " ms")
    e.offset.valueChanged.connect(e.shift)
    song.addRow("全局偏移", e.offset)
    e.recover = CheckBox("保存恢复副本到指定目录")
    e.recover.setToolTip("仅对当前歌曲生效。停用或退出后，副本仍保留在所选目录。")
    e.recovery_info = label("可选 · 每分钟备份改动，包含完整歌曲")
    e.recovery_info.setTextFormat(Qt.TextFormat.PlainText)
    e.recovery_info.setWordWrap(True)
    song.addRow(e.recover)
    song.addRow(e.recovery_info)
    song.addRow(action("工程另存为…", lambda: e.save_project(save_as=True)))
    audio = e.audio_form = page("音频")
    e.input_selector = choices([])
    e.input_selector.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    e.input_selector.setMinimumContentsLength(8)
    e.input_selector.activated.connect(e.switch_input)
    audio.addRow("切换音轨", e.input_selector)
    audio.setRowVisible(e.input_selector, False)
    for key, name, lo, hi, val, unit, zero in [
        ("start", "裁剪起点", 0, 1200, 0, " s", "歌曲开头"),
        ("end", "裁剪终点", 0, 1200, 0, " s", "歌曲结尾"),
        ("gain", "增益", -24, 12, 0, " dB", ""),
        ("fade", "淡入淡出", 0, 10, 0, " s", "关闭"),
        ("preview", "试听起点", -1, 1200, -1, " s", "自动"),
        ("length", "试听长度", 1, 60, 20, " s", ""),
    ]:
        field = box(lo, hi, val, unit, True)
        if zero:
            field.setSpecialValueText(zero)
        setattr(e, key, field)
        audio.addRow(name, field)
        field.valueChanged.connect(e.mark)
    audio.addRow(label("试听起点相对于裁剪后的音频。"))
    e.preview_button = action("试听选曲片段", e.listen_demo)
    audio.addRow(e.preview_button)
    e.guide_button = action("导出当前难度的打击音试听", lambda: e.export(guide=True))
    e.guide_button.setToolTip("按实际谱面时间混音为独立 OGG，原曲和谱包不会被更改")
    audio.addRow(e.guide_button)
    chart = page("制谱")
    e.style_box = choices(
        ["均衡分轨", "上下交替", "镜像分轨", "偏重低频", "偏重高频", "乐句轮换"]
    )
    e.density = box(40, 180, 100, " %")
    e.pulse = choices(["原始候选", "每拍 1 点", "每拍 2 点", "每拍 4 点"])
    e.first = box(0, 1200, 0, " s", True)
    e.first.setDecimals(3)
    e.first.setSingleStep(0.01)
    e.first_here = action("取当前", lambda: e.first.setValue(e.seek.value() / 1000))
    first_row = QHBoxLayout()
    first_row.addWidget(e.first, 1)
    first_row.addWidget(e.first_here)
    chart.addRow("铺拍", e.pulse)
    chart.addRow("首拍", first_row)
    e.first.valueChanged.connect(e.mark)
    e.pulse.activated.connect(e.mark)
    chart.addRow("分轨风格", e.style_box)
    chart.addRow("音符密度", e.density)
    e.special = CheckBox("启用组合玩法")
    chart.addRow(e.special)
    e.features = {k: CheckBox(v) for k, v in FEATURES.items()}
    fields = list(e.features.values())
    for w in fields:
        w.setChecked(True)
        w.clicked.connect(e.mark)
    for a, b in zip(fields[::2], fields[1::2]):
        chart.addRow(a, b)
    chart.addRow(fields[-1])
    e.special.setChecked(True)
    e.variable = CheckBox("分段变速（实验）")
    e.variable.clicked.connect(e.mark)

    def pulse_mode():
        manual = e.pulse.currentIndex() != 0
        e.first.setEnabled(manual)
        e.first_here.setEnabled(manual)
        e.variable.setEnabled(not manual)
        if manual:
            e.variable.setChecked(False)

    def update_features():
        manual = e.pulse.currentIndex() != 0
        enabled = e.special.isChecked()
        for key, field in e.features.items():
            allowed = enabled and not (manual and key in ("holds", "cross"))
            if key == "cross":
                allowed = allowed and e.features["holds"].isChecked()
            field.setEnabled(allowed)
            if not enabled:
                field.setToolTip("先启用组合玩法")
            elif manual and key in ("holds", "cross"):
                field.setToolTip("人工铺拍不推断延音，可使用长按笔刷")
            elif key == "cross":
                field.setToolTip("先勾选延音长按，再在大师档穿插另一轨的击打")
            else:
                field.setToolTip("")

    e.special.toggled.connect(update_features)
    e.features["holds"].toggled.connect(update_features)
    e.pulse.currentIndexChanged.connect(update_features)
    update_features()
    e.pulse.currentIndexChanged.connect(pulse_mode)
    pulse_mode()
    chart.addRow(e.variable)
    e.grid_button = action("按小节编辑变速", e.edit_tempo_map)
    chart.addRow(e.grid_button)
    e.grid_button.setVisible(e.variable.isChecked())
    e.variable.toggled.connect(e.grid_button.setVisible)
    e.special.clicked.connect(e.reset)
    e.apply_button = action("应用风格并重新生成", e.reset)
    chart.addRow(e.apply_button)
    e.apply_hint = label("新设置尚未应用，导出使用当前时间轴。")
    e.apply_hint.setWordWrap(True)
    e.apply_hint.hide()
    chart.addRow(e.apply_hint)
    chart.addRow(label("导出难度与星级"))
    e.level_checks = []
    e.stars = []
    for name, stars, _ in LEVELS.values():
        flag = CheckBox(name)
        flag.setChecked(True)
        star = box(1, 12, stars, " ★")
        chart.addRow(flag, star)
        e.level_checks.append(flag)
        e.stars.append(star)
        flag.toggled.connect(star.setEnabled)
        flag.clicked.connect(e.mark)
        star.valueChanged.connect(e.mark)
    e.style_box.activated.connect(e.mark)
    e.density.valueChanged.connect(e.mark)
    e.navigation = Navigation(e, page("定位"))
    right = e.controls = QVBoxLayout()
    columns.addLayout(right, 1)
    right.setSpacing(11)
    e.level = choices([v[0] for v in LEVELS.values()])
    e.count = label("", "accent")
    e.zoom = choices(["3 秒", "6 秒", "12 秒"])
    e.zoom.setCurrentIndex(1)
    e.tool = choices(list(BRUSHES.values()))
    e.snap = choices(["自由", "1/4 拍", "1/2 拍", "整拍"])
    e.hold_time = box(0.15, 12, 0.5, " s", True)
    e.hold_time.setToolTip("长按和连打的点击时长，拖动可自由指定")
    e.hold_time.hide()
    e.tool.currentIndexChanged.connect(
        lambda i: e.hold_time.setVisible(tuple(BRUSHES)[i] in ("0F", "0G"))
    )
    e.track = track(e)
    e.first.valueChanged.connect(lambda *_: e.track.update())
    e.pulse.currentIndexChanged.connect(lambda *_: e.track.update())
    e.snap.currentIndexChanged.connect(e.track.update)
    e.variable.toggled.connect(lambda *_: e.track.update())
    e.start.valueChanged.connect(lambda *_: e.track.update())
    e.end.valueChanged.connect(lambda *_: e.track.update())
    e.bpm.valueChanged.connect(lambda *_: e.track.update())
    e.level.currentIndexChanged.connect(e.refresh)
    e.zoom.currentIndexChanged.connect(e.track.update)
    line(right, label("双轨编辑", "logo"), e.level, e.count, None, "视窗", e.zoom)
    e.overview = Overview(e)
    right.addWidget(e.overview)
    e.start.valueChanged.connect(e.overview.update)
    e.end.valueChanged.connect(e.overview.update)
    e.seek = QSlider(Qt.Orientation.Horizontal)
    right.addWidget(e.track, 1)
    e.brush_help = label("左绘制 · 右删除 · Alt+E")
    line(
        right,
        "笔刷",
        e.tool,
        e.hold_time,
        e.snap,
        action("撤销", e.undo, "", "Ctrl+Z"),
        action("重做", e.redo, "", "Ctrl+Shift+Z"),
        None,
        e.brush_help,
    )
    right.addWidget(e.seek)
    e.seek.valueChanged.connect(e.scrub)
    e.seek.valueChanged.connect(e.overview.update)
    e.play = action("▶  播放", e.toggle, "mint", "Space")
    e.clock = label("0.00 s", "accent")
    e.rate = choices(["0.5×", "0.75×", "1.0×", "1.25×", "1.5×"])
    e.rate.setCurrentIndex(2)
    e.volume = QSlider(Qt.Orientation.Horizontal)
    e.volume.setValue(75)
    e.volume.setRange(0, 100)
    e.volume.setFixedWidth(80)
    e.volume.valueChanged.connect(e.playback_options)
    e.rate.currentIndexChanged.connect(e.playback_options)
    e.hit = CheckBox("打击音")
    e.loop = CheckBox("循环")
    e.volume_caption = label("音量")
    line(
        right, e.play, e.clock, e.rate, e.hit, e.loop, None, e.volume_caption, e.volume
    )
    e.destination = choices(["另存为…"])
    from .steam import locations

    e.destination.addItems(list(map(str, locations())))
    e.destination.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    e.destination.setMinimumContentsLength(10)
    e.save = action("导出 .mdm   ↗", e.export, "primary", "Ctrl+E")
    e.inspect_button = action("预检", e.preflight, "", "Ctrl+Shift+E")
    line(right, "输出", e.destination, e.inspect_button, e.save).setStretch(1, 1)
    e.wheel_guard = SettingsWheel(e.side_panel)
    e.details = QPushButton("详情")
    e.status = Status(
        "就绪   ·   支持 MP3、FLAC、WAV、OGG、MP4、MKV 等本地媒体", e.details
    )
    e.progress = QProgressBar()
    e.progress.setAccessibleName("正在处理媒体")
    e.progress.setRange(0, 0)
    e.progress.setTextVisible(False)
    e.progress.setFixedSize(80, 6)
    e.progress.setStyleSheet(
        "QProgressBar {background:#343c5a;border:0;border-radius:3px} QProgressBar::chunk {background:#75e9d0;border-radius:3px}"
    )
    e.progress.hide()
    e.cancel_button = action("取消任务", e.cancel_task, "", "Esc")
    e.cancel_button.hide()
    line(root, e.status, e.details, e.progress, e.cancel_button).setStretch(0, 1)
    for key, text in {
        "seek": "歌曲进度，毫秒",
        "volume": "试听音量",
        "rate": "播放速度",
        "level": "预览难度",
        "tool": "音符笔刷",
        "snap": "节拍吸附",
        "zoom": "时间轴跨度",
        "hold_time": "持续段长度，秒",
        "destination": "导出位置",
        "first": "首拍位置",
        "bpm": "每分钟拍数",
        "status": "任务状态",
    }.items():
        getattr(e, key).setAccessibleName(text)
    for i, spin in enumerate(e.stars):
        spin.setAccessibleName(LEVELS[i + 1][0] + "星级")
    e.body.setEnabled(False)


def current(e):
    return Settings(
        **{
            key: getattr(e, key).text()
            for key in ("title", "author", "designer", "romanized", "keywords")
        },
        **{
            key: getattr(e, key).value()
            for key in (
                "bpm",
                "offset",
                "density",
                "start",
                "end",
                "gain",
                "fade",
                "preview",
                "length",
            )
        },
        style=STYLES[e.style_box.currentIndex()],
        pulse=(0, 1, 2, 4)[e.pulse.currentIndex()],
        first=e.first.value(),
        features=tuple(k for k, w in e.features.items() if w.isChecked())
        if e.special.isChecked()
        else (),
        special=False,
        variable=e.variable.isChecked(),
        scene=e.scene.currentText(),
        stars=tuple(s.value() for s in e.stars),
        levels=tuple(i + 1 for i, w in enumerate(e.level_checks) if w.isChecked()),
    )


def restore(e, cfg):
    for key in ("title", "author", "designer", "romanized", "keywords"):
        getattr(e, key).setText(getattr(cfg, key))
    e.offset.blockSignals(True)
    for key in (
        "bpm",
        "offset",
        "density",
        "start",
        "end",
        "gain",
        "fade",
        "preview",
        "length",
    ):
        getattr(e, key).setValue(getattr(cfg, key))
    e.offset.blockSignals(False)
    e.last_offset = cfg.offset
    e.scene.setCurrentText(cfg.scene)
    e.special.setChecked(bool(cfg.features) or cfg.special)
    for k, w in e.features.items():
        w.setChecked(not cfg.features or k in cfg.features)
    e.variable.setChecked(cfg.variable)
    e.first.setValue(cfg.first)
    e.pulse.setCurrentIndex((0, 1, 2, 4).index(cfg.pulse))
    e.style_box.setCurrentIndex(STYLES.index(cfg.style))
    for i, star in enumerate(e.stars):
        star.setValue(cfg.stars[i])
        e.level_checks[i].setChecked(i + 1 in cfg.levels)
    e.duration_label.setText(
        f"{e.project.duration:.2f} 秒   ·   "
        + (
            f"音轨 {e.project.input_track}/{len(e.project.tracks)}"
            if len(e.project.tracks) > 1
            else "OGG"
        )
    )
