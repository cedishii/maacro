"""Anime Adventures in the MAACRO window: its sidebar on the left, its pages
on the right. The window itself (title, game picker) is maacro/ui/window.py."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QStackedWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from ..capture import CaptureThread
from ..detector import DetectorThread
from ..modes import light_mode
from ..stats import SessionStats
from .actions_page import ActionsPage
from .configs_page import ConfigsPage
from .detection_page import DetectionPage
from .main_page import MainPage
from .modes_page import ModesPage
from .recorder_page import RecorderPage
from .settings_page import SettingsPage
from .stats_page import StatsPage

from ..vision import fast_text as _fast_text
_fast_text.install()     # also in every module loaded by now

# (icon, label, when it gets built)
PAGES = [
    ("▦", "Main", None),
    ("▤", "Stats", None),
    ("◈", "Modes", None),
    ("☰", "Actions", None),
    ("◉", "Recorder", None),
    ("⚙", "Configs", None),
    ("⌕", "Detection", None),
    ("✦", "Settings", None),
]


NORMAL_CAPTURE_MS, LIGHT_CAPTURE_MS = 200, 333    # 5 or 3 pictures a second
NORMAL_READ_MS, LIGHT_READ_MS = 250, 500          # 4 or 2 screen reads a second


def placeholder_page(title: str, note: str) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.addWidget(QLabel(title, objectName="PageTitle"))
    layout.addWidget(QLabel(f"Coming soon. {note}", objectName="Muted"))
    layout.addStretch()
    return page


class AnimeAdventuresView(QWidget):
    """Everything Anime Adventures: sidebar, pages, the capture and
    screen-reading threads. One of the game containers in the window."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.stats = SessionStats(self)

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
        root.addWidget(sidebar)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        self.capture = CaptureThread(fps=5, parent=self)
        self.detector = DetectorThread(self.capture, parent=self)
        self.main_page = MainPage(self.stats, self.capture, self.detector)
        # Only the Main page is built now; the others the first time they're
        # opened (about 30 ms each), so the window shows sooner.
        self.recorder_page = self.detection_page = None
        self._factories = {
            "Main": lambda: self.main_page,
            "Detection": self._make_detection,
            "Configs": lambda: ConfigsPage(self.capture),
            "Modes": lambda: ModesPage(self.main_page),
            "Settings": lambda: SettingsPage(self.main_page.notifier, self.main_page.apply_app_settings),
            "Stats": StatsPage,
            "Actions": ActionsPage,
            "Recorder": self._make_recorder,
        }
        self._built: dict[int, QWidget] = {}
        self.main_page.mode_changed.connect(self._sync_mode)

        group = QButtonGroup(self)
        group.setExclusive(True)
        for index, (icon, label, note) in enumerate(PAGES):
            if note is not None:
                self.pages.addWidget(placeholder_page(label, note))
            elif index == 0:
                self.pages.addWidget(self.main_page)
                self._built[0] = self.main_page
            else:
                self.pages.addWidget(QWidget())     # stand-in until it's opened
            button = QToolButton(objectName="NavButton")
            button.setText(f"{icon}\n{label}")
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setFixedSize(68, 54)
            button.clicked.connect(lambda _=False, i=index: self.show_page(i))
            group.addButton(button)
            side.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
            if index == 0:
                button.setChecked(True)
        side.addStretch()

        # Show the window first, then start watching the game; lower MAACRO's
        # priority once it's open (while starting it needs the CPU).
        self._closing = False
        QTimer.singleShot(200, self._start_watching)
        # The other pages are built quietly, one at a time, once the window is
        # up, so the first click on any of them is instant too.
        QTimer.singleShot(1500, self._build_next_page)
        self._load_timer = QTimer(self, interval=500, timeout=self._set_load)
        self._load_timer.start()
        # Watchdog: if the capture or screen-reading thread ever ends by
        # itself, start it again (they're meant to run until MAACRO closes).
        self._closing = False
        self._thread_watch = QTimer(self, interval=5000, timeout=self._restart_dead_threads)
        self._thread_watch.start()

    def _build_next_page(self) -> None:
        if self._closing:
            return
        for index, (_, _, note) in enumerate(PAGES):
            if note is None and index not in self._built:
                self._build_page(index)
                QTimer.singleShot(200, self._build_next_page)
                return

    def show_page(self, index: int) -> None:
        """Open a page (built now if it isn't yet)."""
        self._build_page(index)
        self.pages.setCurrentIndex(index)
        self._set_load()

    def _build_page(self, index: int) -> None:
        if index not in self._built and PAGES[index][2] is None:
            page = self._factories[PAGES[index][1]]()
            stand_in = self.pages.widget(index)
            self.pages.insertWidget(index, page)
            self.pages.removeWidget(stand_in)
            stand_in.deleteLater()
            self._built[index] = page
            self._follow_mode(page)

    def _follow_mode(self, page) -> None:
        """Pages with a mode of their own (Configs tab, Actions, Recorder)
        show the mode picked on the Main page."""
        show = getattr(page, "show_mode", None)
        mode = getattr(self.main_page, "mode", None)
        if show is not None and mode:
            show(mode)

    def _sync_mode(self, _key: str = "") -> None:
        for page in self._built.values():
            if page is not self.main_page:
                self._follow_mode(page)

    def _make_detection(self) -> QWidget:
        self.detection_page = DetectionPage(self.capture, self.detector)
        return self.detection_page

    def _make_recorder(self) -> QWidget:
        self.recorder_page = RecorderPage(self.capture, self.detector)
        return self.recorder_page

    def _start_watching(self) -> None:
        if not self._closing and getattr(self.main_page, "game_active", True):
            self._set_load()
            self.capture.start()
            self.detector.start()

    def _set_load(self) -> None:
        """Full speed only while it's needed: the macro running, or a page that
        shows the game (Main, Detection, Recorder) on screen. Otherwise one
        picture and one read a second."""
        page = self.pages.currentWidget()
        visible = self.isVisible() and not self.window().isMinimized()
        running = self.main_page.stats.running or any(t.isRunning() for t in self.main_page.macros.values())
        shows_game = visible and page is not None and page in (self.main_page, self.recorder_page,
                                                               self.detection_page)
        self.capture.idle = self.detector.idle = not (running or shows_game)
        light = self._light_mode()
        self.capture.interval_ms = LIGHT_CAPTURE_MS if light else NORMAL_CAPTURE_MS
        self.detector.interval_ms = LIGHT_READ_MS if light else NORMAL_READ_MS
        # Everything placed and maxed, just watching the match: read less often.
        macro = self.main_page.macro
        m = getattr(macro, "match", None)
        self.detector.relaxed = bool(running and m is not None and m.upgrades_done and not m.pending
                                     and self.detector.tracker.screen == "in_match")
        self.capture.preview_wanted = visible and page is not None and page in (self.main_page,
                                                                                self.recorder_page)

    def _light_mode(self) -> bool:
        """Settings → Light mode (read from mode.json at most every 2 s)."""
        now = time.monotonic()
        if now - getattr(self, "_light_read_at", -1e9) > 2:
            self._light_read_at, self._light = now, light_mode()
        return self._light

    def _restart_dead_threads(self) -> None:
        if self._closing or not getattr(self.main_page, "game_active", True):
            return                                   # paused while another game is open
        for name, thread in (("Window capture", self.capture), ("Screen reading", self.detector)):
            if not thread.isRunning():
                self.main_page.log_panel.log(f"{name} stopped unexpectedly — restarting it.", "Warn")
                thread.start()

    def set_active(self, on: bool) -> None:
        """The window shows this game (or another one): only then may its macro start, and only
        then does it capture and read the screen (it cost CPU while Crossover was played)."""
        was = getattr(self.main_page, "game_active", True)
        self.main_page.game_active = on
        if on and not was:
            QTimer.singleShot(0, self._start_watching)
        elif not on and was and not self.busy():
            for thread in (self.detector, self.capture):
                thread.requestInterruption()

    def busy(self) -> bool:
        """A macro is running (the window won't switch games then)."""
        return bool(self.main_page.stats.running
                    or any(t.isRunning() for t in self.main_page.macros.values()))

    def shutdown(self) -> None:
        """Stop everything (the window is closing)."""
        if self._closing:
            return
        self._closing = True
        self.main_page.shutdown()
        if self.recorder_page is not None:
            self.recorder_page.shutdown()
        for thread in (self.detector, self.capture):
            thread.requestInterruption()
        for thread in (self.detector, self.capture):
            thread.wait(3000)


MainWindow = AnimeAdventuresView     # the old name (tests, scripts)
