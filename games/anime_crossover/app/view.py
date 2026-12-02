"""Anime Crossover in the MAACRO window. No modes yet: it starts once the
game's screens (lobby, a match, the end screen) are known."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget


class AnimeCrossoverView(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget(objectName="Sidebar")
        sidebar.setFixedWidth(84)
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(8, 0, 8, 12)
        side.setSpacing(4)
        brand = QLabel("MAACRO", objectName="Brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(brand)
        group = QButtonGroup(self)
        button = QToolButton(objectName="NavButton")
        button.setText("▦\nMain")
        button.setCheckable(True)
        button.setChecked(True)
        button.setFixedSize(68, 54)
        group.addButton(button)
        side.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        side.addStretch()
        root.addWidget(sidebar)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Anime Crossover", objectName="PageTitle"))
        note = QLabel("Nothing to play yet. The Anime Crossover macro is built from the game's own "
                      "screens: the lobby, a match and the end screen.", objectName="Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        root.addWidget(page, 1)
        self.main_page = page

    def busy(self) -> bool:
        return False

    def shutdown(self) -> None:
        pass
