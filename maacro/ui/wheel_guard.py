"""The mouse wheel scrolls pages, never changes boxes (every game's pages)."""
from __future__ import annotations

from PySide6.QtCore import QObject


class WheelGuard(QObject):
    """App-wide: the mouse wheel over a spin box or drop-down list scrolls the
    page instead of changing the value (scrolling down Configs used to change
    whatever box passed under the mouse)."""

    def eventFilter(self, obj, event) -> bool:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QApplication, QComboBox
        if event.type() != QEvent.Type.Wheel or not isinstance(obj, (QAbstractSpinBox, QComboBox)):
            return False
        if isinstance(obj, QComboBox) and obj.view().isVisible():
            return False                     # its open list scrolls as usual
        area = obj.parent()
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parent()
        if area is not None:
            QApplication.sendEvent(area.verticalScrollBar(), event)
        return True
