"""The MAACRO window: a game bar on top, the picked game's pages below.

Each game (games/registry.py) is a container widget with its own sidebar and
pages. The game open last is built first; the others are built quietly a
moment later, so their timers (start at a time, resume after a restart,
hotkeys, the Discord bot) work whichever game is on screen. While a macro
runs the window stays on that game.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QStackedWidget,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

from games.registry import BY_KEY, GAMES, Game, last_game, save_game

from .. import __version__
from .wheel_guard import WheelGuard

BUILD_OTHERS_AFTER_MS = 1500
ICON = Path(__file__).resolve().parents[1] / "assets" / "maacro.ico"


def lower_priority() -> None:
    """Run MAACRO below normal priority, so Roblox gets the CPU first."""
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL
    except (OSError, AttributeError):
        pass


def end_process_now() -> None:
    """End MAACRO at once. os._exit still runs every DLL's goodbye code, and one of them can
    hang there (live 2026-12-03 13:19: "Closed." logged, then 'Not Responding' until Windows
    killed it). TerminateProcess skips all that; everything worth keeping is written by now."""
    import os
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), 0)
    except (OSError, AttributeError):
        pass
    os._exit(0)


class MainWindow(QMainWindow):
    def __init__(self, game: str | None = None, remember: bool = True, exit_on_close: bool = False):
        super().__init__()
        self._exit_on_close = exit_on_close           # the real app (main.py): end the process for sure
        self.setWindowTitle(f"MAACRO v{__version__}")      # main.py finds the open copy by it
        self._wheel_guard = WheelGuard(self)                 # the wheel scrolls pages, never changes boxes
        QApplication.instance().installEventFilter(self._wheel_guard)
        self.resize(1280, 800)
        self.setMinimumSize(1000, 640)
        self._remember = remember
        self._closing = False

        central = QWidget()
        column = QVBoxLayout(central)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.setCentralWidget(central)

        bar = QWidget(objectName="GameBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(40)
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(6)
        row.addWidget(QLabel("GAME", objectName="GameLabel"))
        self._buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for g in GAMES:
            button = QPushButton(g.name, objectName="GameButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, key=g.key: self.show_game(key))
            group.addButton(button)
            row.addWidget(button)
            self._buttons[g.key] = button
        row.addStretch()
        self.note = QLabel("", objectName="Muted")
        row.addWidget(self.note)
        column.addWidget(bar)

        self.games = QStackedWidget()
        column.addWidget(self.games, 1)
        self.views: dict[str, QWidget] = {}
        self._note_timer = QTimer(self, singleShot=True, interval=4000, timeout=lambda: self.note.setText(""))

        first = BY_KEY.get(game) if game else last_game()
        self.game: Game = first or GAMES[0]
        self._show(self.game)
        QTimer.singleShot(BUILD_OTHERS_AFTER_MS, self._build_others)
        QTimer.singleShot(5000, lower_priority)
        self.tray = self._make_tray()

    # --- tray icon (by the clock, while MAACRO is open) -------------------------------
    def _make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(QIcon(str(ICON)), self)
        menu = QMenu(self)
        for text, slot in (("Show MAACRO", self.bring_up), ("Stop", self.stop_all), ("Quit", self.close)):
            action = QAction(text, menu)
            action.triggered.connect(slot)
            menu.addAction(action)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.bring_up()
                               if reason in (QSystemTrayIcon.ActivationReason.DoubleClick,
                                             QSystemTrayIcon.ActivationReason.Trigger) else None)
        tray.show()
        self._tray_timer = QTimer(self, interval=2000, timeout=self._update_tray)
        self._tray_timer.start()
        self._update_tray(tray)
        return tray

    def _update_tray(self, tray=None) -> None:
        tray = tray or self.tray
        if tray is not None:
            state = "running" if self.busy() else "not running"
            tray.setToolTip(f"MAACRO v{__version__} — {self.game.name}, {state}")

    def bring_up(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def stop_all(self) -> None:
        """Stop whatever is running, in every game."""
        for view in self.views.values():
            for name in ("stop",):
                stop = getattr(view, name, None)
                if callable(stop):
                    stop()
            page = getattr(view, "main_page", None)
            stop_macro = getattr(page, "stop_macro", None)
            if callable(stop_macro):
                stop_macro()

    # --- games -------------------------------------------------------------
    def view(self, key: str) -> QWidget:
        """The game's container (built now if it isn't yet)."""
        if key not in self.views:
            widget = BY_KEY[key].build(self.games)
            self.games.addWidget(widget)
            self.views[key] = widget
            self._tell_active(key, widget)
        return self.views[key]

    def _tell_active(self, key: str, widget) -> None:
        """Only the game on screen may start its macro (hotkeys, resume, schedules)."""
        set_active = getattr(widget, "set_active", None)
        if set_active is not None:
            set_active(key == getattr(self, "game", GAMES[0]).key)

    def _build_others(self) -> None:
        if self._closing:
            return
        for g in GAMES:
            if g.key not in self.views:
                self.view(g.key)
                QTimer.singleShot(200, self._build_others)     # one at a time
                return

    def busy(self) -> bool:
        current = self.views.get(self.game.key)
        return bool(current is not None and getattr(current, "busy", lambda: False)())

    def show_game(self, key: str) -> bool:
        """Switch to a game. Refused (False) while a macro runs."""
        if key == self.game.key:
            self._buttons[key].setChecked(True)
            return True
        if self.busy():
            self._buttons[self.game.key].setChecked(True)
            self._say(f"Stop {self.game.name} first to switch games.")
            return False
        self._show(BY_KEY[key])
        return True

    def _show(self, game: Game) -> None:
        self.game = game
        self.games.setCurrentWidget(self.view(game.key))
        for key, widget in self.views.items():
            self._tell_active(key, widget)
        self._buttons[game.key].setChecked(True)
        if self._remember:
            save_game(game.key)

    def _say(self, text: str) -> None:
        self.note.setText(text)
        self._note_timer.start()

    # --- closing -------------------------------------------------------------
    def closeEvent(self, event) -> None:
        self._closing = True
        # If closing hangs, end anyway (live 2026-12-03: a copy hung while closing, stayed in the
        # background and MAACRO wouldn't open again - only one copy may run).
        import os
        import subprocess
        # A separate tiny process ends MAACRO 8 s from now if closing hasn't finished: a Python
        # timer can't run when the closing code is stuck (live 2026-12-03: a copy froze while
        # closing even with one), and the frozen copy then kept MAACRO from opening.
        if self._exit_on_close:
            try:
                # ping waits (timeout doesn't without a console: it ended at once - tested 2026-12-03)
                subprocess.Popen(["cmd", "/c",
                                  f"ping -n 9 127.0.0.1 >nul & taskkill /F /PID {os.getpid()} >nul 2>&1"],
                                 creationflags=0x08000000)               # CREATE_NO_WINDOW
            except OSError:
                pass
        self._log_closing("Closing MAACRO…")
        if getattr(self, "tray", None) is not None:
            self.tray.hide()
        for key, view in self.views.items():
            shutdown = getattr(view, "shutdown", None)
            if shutdown is not None:
                self._log_closing(f"Stopping {BY_KEY[key].name}…")
                shutdown()
        self._log_closing("Closed.")
        super().closeEvent(event)
        if self._exit_on_close:
            self.hide()
            end_process_now()

    def _log_closing(self, text: str) -> None:
        """Closing steps go to the open game's log (to see where it hangs, if it ever does)."""
        from datetime import datetime
        try:
            folder = self.game.logs
            folder.mkdir(parents=True, exist_ok=True)
            now = datetime.now()
            with open(folder / f"{now:%Y-%m-%d}.log", "a", encoding="utf-8") as file:
                file.write(f"{now:%H:%M:%S} [Info] {text}\n")
        except OSError:
            pass
