"""The Placement page: pin units on a screenshot, put the actions in order.

Take screenshot → the Roblox view now (stand where the walk ends, camera as you
play) becomes the plan's picture. Pick a key 1-7, click the picture: that unit
goes there. Drag a pin to move it, right-click to remove it. On the right,
every unit and the Ready click in order, each unit with its wave and upgrade.
Save → the plan the runner plays.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from maacro.ui import theme

from . import plan as plans
from .placement import KEY_COLOURS, KEYS, Item, Layout, layout_path, plan_header

PIN_RADIUS = 9          # px on screen


class Canvas(QWidget):
    """The screenshot with the pins on it."""
    changed = Signal()

    def __init__(self, page: "PlacementPage"):
        super().__init__()
        self.page = page
        self.image: QImage | None = None
        self.dragging: Item | None = None
        self.setMinimumSize(480, 260)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def set_image(self, path: Path) -> None:
        image = QImage(str(path)) if path.exists() else QImage()
        self.image = None if image.isNull() else image
        self.update()

    def picture_rect(self) -> QRectF:
        if self.image is None:
            return QRectF()
        w, h = self.width(), self.height()
        scale = min(w / self.image.width(), h / self.image.height())
        pw, ph = self.image.width() * scale, self.image.height() * scale
        return QRectF((w - pw) / 2, (h - ph) / 2, pw, ph)

    def to_fraction(self, pos: QPointF) -> tuple[float, float] | None:
        r = self.picture_rect()
        if r.isEmpty() or not r.contains(pos):
            return None
        return (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()

    def to_widget(self, x: float, y: float) -> QPointF:
        r = self.picture_rect()
        return QPointF(r.x() + x * r.width(), r.y() + y * r.height())

    def pin_at(self, pos: QPointF) -> Item | None:
        for unit in reversed(self.page.layout.units()):
            p = self.to_widget(unit.x, unit.y)
            if (p.x() - pos.x()) ** 2 + (p.y() - pos.y()) ** 2 <= (PIN_RADIUS + 3) ** 2:
                return unit
        return None

    # --- mouse -------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        pos = event.position()
        pin = self.pin_at(pos)
        if event.button() == Qt.MouseButton.RightButton:
            if pin is not None:
                self.page.layout.remove(pin)
                self.changed.emit()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if pin is not None:
            self.dragging = pin
            return
        spot = self.to_fraction(pos)
        if spot is not None:
            self.page.layout.add_unit(self.page.key, *spot)
            self.changed.emit()

    def mouseMoveEvent(self, event) -> None:
        if self.dragging is not None:
            spot = self.to_fraction(event.position())
            if spot is not None:
                self.dragging.x, self.dragging.y = round(spot[0], 4), round(spot[1], 4)
                self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.dragging is not None:
            self.dragging = None
            self.changed.emit()

    # --- drawing -------------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.CARD))
        if self.image is None:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "No screenshot yet.\nStand where the walk ends (camera as you play), "
                             "then press Take screenshot.")
            return
        painter.drawImage(self.picture_rect(), self.image)
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(7.5)
        painter.setFont(font)
        for unit in self.page.layout.units():
            p = self.to_widget(unit.x, unit.y)
            colour = QColor(KEY_COLOURS.get(unit.key, "#ffffff"))
            painter.setPen(QPen(QColor("#000000"), 3))
            painter.setBrush(colour)
            painter.drawEllipse(p, PIN_RADIUS, PIN_RADIUS)
            painter.setPen(QColor("#000000"))
            label = unit.label(self.page.layout.items).replace("Key ", "")
            painter.drawText(QRectF(p.x() - 14, p.y() - 8, 28, 16), Qt.AlignmentFlag.AlignCenter,
                             label.split(" · ")[0])
            painter.setPen(QColor("#ffffff"))
            painter.drawText(QPointF(p.x() + PIN_RADIUS + 3, p.y() + 4), label)


class PlacementPage(QWidget):
    saved = Signal(str)            # plan name: the Main page reloads it

    def __init__(self, plan_name, plans_dir: Path | None = None, capture=None, log=None):
        super().__init__()
        self._plan_name = plan_name            # () -> the plan picked on the Main page
        self._plans_dir = plans_dir
        self._capture = capture                # () -> BGR picture of Roblox, or None
        self._log = log or (lambda text, level="Info": None)
        self.key = "1"
        self.layout = Layout()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(QLabel("Placement", objectName="PageTitle"))
        # Pins and the screenshot save to the act picked on Main - shown big, so it's never a surprise
        # (live 2026-12-03: an act 3 setup was saved while Main still said Stage 1).
        self.plan_label = QLabel("", objectName="PanelTitle")
        self.plan_label.setToolTip("Pins and the screenshot are saved for this act. Change the act on the Main page.")
        top.addWidget(self.plan_label)
        top.addStretch()
        self.shot_button = QPushButton("Take screenshot")
        self.shot_button.setToolTip("The Roblox view right now becomes this plan's picture (the old one is "
                                    "kept until you take a new one). Stand where the walk ends first.")
        self.shot_button.clicked.connect(self.take_screenshot)
        self.save_button = QPushButton("Save to plan", objectName="StartButton")
        self.save_button.clicked.connect(self.save)
        top.addWidget(self.shot_button)
        top.addWidget(self.save_button)
        root.addLayout(top)

        keys = QHBoxLayout()
        keys.addWidget(QLabel("Key to place:", objectName="Muted"))
        self.key_buttons = {}
        group = QButtonGroup(self)
        for key in KEYS:
            button = QPushButton(key)
            button.setCheckable(True)
            button.setFixedSize(38, 30)
            colour = KEY_COLOURS[key]
            button.setStyleSheet(f"QPushButton {{ background: {colour}; color: #000; font-weight: 700; "
                                 f"border: 2px solid transparent; border-radius: 6px; }} "
                                 f"QPushButton:checked {{ border: 2px solid #ffffff; }}")
            button.clicked.connect(lambda _=False, k=key: self.set_key(k))
            group.addButton(button)
            keys.addWidget(button)
            self.key_buttons[key] = button
        self.key_buttons["1"].setChecked(True)
        keys.addWidget(QLabel("  click the picture to pin · drag to move · right-click to remove",
                              objectName="Muted"))
        keys.addStretch()
        root.addLayout(keys)

        body = QHBoxLayout()
        self.canvas = Canvas(self)
        self.canvas.changed.connect(self.refresh)
        body.addWidget(self.canvas, 3)
        side = QFrame(objectName="Panel")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(12, 12, 12, 12)
        side_layout.addWidget(QLabel("Order (top first)", objectName="PanelTitle"))
        side_layout.addWidget(QLabel("Wave 0 = before the start. Auto from wave = when its upgrade "
                                     "switches to Auto (≤ its wave: right after placing).", objectName="Muted",
                                     wordWrap=True))
        self.rows_holder = QWidget()
        self.rows = QVBoxLayout(self.rows_holder)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.rows_holder)
        side_layout.addWidget(scroll, 1)
        gate_row = QHBoxLayout()
        gate_row.addWidget(QLabel("Other units' Auto waits until", objectName="Muted"))
        self.max_box = QComboBox()
        self.max_box.addItem("— (no wait)", "")
        for key in KEYS:
            self.max_box.addItem(f"key {key}", key)
        self.max_box.currentIndexChanged.connect(self._set_max_first)
        gate_row.addWidget(self.max_box)
        gate_row.addWidget(QLabel("is maxed", objectName="Muted"))
        gate_row.addStretch()
        side_layout.addLayout(gate_row)
        self.problems = QLabel("", wordWrap=True)
        self.problems.setStyleSheet(f"color: {theme.WARN};")
        side_layout.addWidget(self.problems)
        side.setMinimumWidth(470)
        body.addWidget(side, 2)
        root.addLayout(body, 1)
        self.reload()

    # --- plan / files ------------------------------------------------------------------
    def plan_name(self) -> str:
        return self._plan_name() or plans.DEFAULT_PLAN_NAME

    def reload(self) -> None:
        """Show the picked plan's screenshot and pins."""
        name = self.plan_name()
        self.plan_label.setText(f"for  {plans.container_label(name)}   (change on Main)")
        self.layout = Layout.load(layout_path(name, self._plans_dir))
        self.canvas.set_image(plans.reference_path(name, self._plans_dir))
        self.max_box.blockSignals(True)
        self.max_box.setCurrentIndex(max(0, self.max_box.findData(self.layout.max_first)))
        self.max_box.blockSignals(False)
        self.refresh()

    def take_screenshot(self) -> None:
        frame = self._capture() if self._capture else None
        if frame is None:
            QMessageBox.information(self, "Take screenshot", "Roblox isn't open (or is minimised).")
            return
        import cv2
        path = plans.reference_path(self.plan_name(), self._plans_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), frame[:, :, :3])
        self.canvas.set_image(path)
        self._log("New screenshot for the plan — the pins stay where they were; move them if needed.", "Info")

    def save(self) -> None:
        name = self.plan_name()
        missing = self.layout.without_auto()
        if missing:
            labels = ", ".join(u.label(self.layout.items) for u in missing)
            box = QMessageBox(QMessageBox.Icon.Warning, "Save to plan",
                              f"These units have no Auto, so they won't upgrade:\n{labels}", parent=self)
            give = box.addButton("Switch Auto on for them", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Save without", QMessageBox.ButtonRole.DestructiveRole)
            cancel = box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is cancel:
                return
            if box.clickedButton() is give:
                self.layout.give_auto()
                self.refresh()
        text = plans.load_plan(name, self._plans_dir)
        new_text = self.layout.plan_text(plan_header(text))
        try:
            plans.save_plan(name, new_text, self._plans_dir)
        except ValueError as error:
            QMessageBox.warning(self, "Save to plan", f"The plan doesn't work yet: {error}")
            return
        self.layout.save(layout_path(name, self._plans_dir))
        self._log(f"Placements saved for {plans.container_label(name)} ({len(self.layout.units())} units).", "Success")
        self.saved.emit(name)

    # --- editing --------------------------------------------------------------------------
    def set_key(self, key: str) -> None:
        self.key = key
        self.key_buttons[key].setChecked(True)

    def refresh(self) -> None:
        """Rebuild the order list and redraw the pins."""
        while self.rows.count():
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        for item in self.layout.items:
            self.rows.addWidget(self._row(item))
        self.rows.addStretch()
        self.problems.setText("\n".join(self.layout.problems()))
        self.canvas.update()

    def _row(self, item: Item) -> QWidget:
        row = QFrame(objectName="Card")
        line = QHBoxLayout(row)
        line.setContentsMargins(8, 4, 8, 4)
        line.setSpacing(6)
        chip = QLabel()
        chip.setFixedSize(14, 14)
        colour = KEY_COLOURS.get(item.key, theme.ACCENT) if item.kind == "unit" else theme.WIN
        chip.setStyleSheet(f"background: {colour}; border-radius: 7px;")
        line.addWidget(chip)
        line.addWidget(QLabel(item.label(self.layout.items)), 1)
        if item.kind == "unit":
            line.addWidget(QLabel("wave", objectName="Muted"))
            wave = QSpinBox()
            wave.setRange(0, 200)
            wave.setValue(item.wave)
            wave.valueChanged.connect(lambda v, i=item: self._set(i, "wave", v))
            line.addWidget(wave)
            auto = QComboBox()
            for text, value in (("no auto", ""), ("Auto top", "top"), ("Auto bot", "bot")):
                auto.addItem(text, value)
            auto.setCurrentIndex(max(0, auto.findData(item.auto)))
            auto.currentIndexChanged.connect(lambda _=0, i=item, box=auto: self._set(i, "auto", box.currentData()))
            line.addWidget(auto)
            line.addWidget(QLabel("from", objectName="Muted"))
            auto_wave = QSpinBox()
            auto_wave.setRange(0, 200)
            auto_wave.setValue(item.auto_wave)
            auto_wave.setEnabled(bool(item.auto))
            auto_wave.valueChanged.connect(lambda v, i=item: self._set(i, "auto_wave", v))
            line.addWidget(auto_wave)
        for text, step in (("Up", -1), ("Down", 1)):
            button = QPushButton(text)
            button.setFixedWidth(46)
            button.clicked.connect(lambda _=False, i=item, s=step: self._move(i, s))
            line.addWidget(button)
        if item.kind == "unit":
            remove = QPushButton("Del")
            remove.setToolTip("Remove this unit (or right-click its pin)")
            remove.setFixedWidth(38)
            remove.clicked.connect(lambda _=False, i=item: self._remove(i))
            line.addWidget(remove)
        return row

    def _set_max_first(self, _index: int = 0) -> None:
        self.layout.max_first = self.max_box.currentData()

    def _set(self, item: Item, name: str, value) -> None:
        setattr(item, name, value)
        if name == "auto":
            self.layout.key_auto[item.key] = value     # new pins of this key start the same way
            self.refresh()                       # enables / disables "from"
        else:
            self.problems.setText("\n".join(self.layout.problems()))

    def _move(self, item: Item, step: int) -> None:
        self.layout.move(item, step)
        self.refresh()

    def _remove(self, item: Item) -> None:
        self.layout.remove(item)
        self.refresh()
