"""MAACRO - start the app."""
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

# Optional captcha helper: the installed `screen_numbers` package if there is
# one, else a stand-in that reads nothing (the player types). Appended last,
# so an installed copy always wins.
sys.path.append(str(Path(__file__).resolve().parent / "games" / "anime_adventures" / "app" / "_fallback"))

# The rest of MAACRO is loaded in main(), after the "starting" box is up:
# loading it (numpy, OpenCV, text recognition…) is most of the start-up time.
from maacro import __version__  # noqa: E402  (cheap: just the package)

ICON = Path(__file__).resolve().parent / "maacro" / "assets" / "maacro.ico"


def already_running() -> bool:
    """True if another MAACRO is open (then it's brought to the front).

    Two copies would both click: one picks a card, the other un-picks it.
    """
    # use_last_error: ctypes.windll's GetLastError can be overwritten before we read it.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = kernel32.CreateMutexW(None, False, "MAACRO.SingleInstance")   # kept open while running
    if ctypes.get_last_error() != 183:   # ERROR_ALREADY_EXISTS
        return False
    user32.FindWindowW.restype = ctypes.c_void_p
    hwnd = user32.FindWindowW(None, f"MAACRO v{__version__}")
    if hwnd:
        user32.ShowWindow(ctypes.c_void_p(hwnd), 9)          # SW_RESTORE
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return True
    # A copy holds the lock but has no window: it froze (live 2026-12-03, twice - MAACRO then
    # wouldn't open at all). End it and start this one.
    stuck = stuck_copies()
    if not stuck:
        return True                                           # still starting up: leave it
    for pid in stuck:
        handle = kernel32.OpenProcess(0x0001, False, pid)     # PROCESS_TERMINATE
        if handle:
            kernel32.TerminateProcess(ctypes.c_void_p(handle), 1)
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    import time
    time.sleep(1.0)
    kernel32.CloseHandle(ctypes.c_void_p(main.mutex))
    main.mutex = kernel32.CreateMutexW(None, False, "MAACRO.SingleInstance")
    return ctypes.get_last_error() == 183


def stuck_copies(min_age_s: float = 20.0) -> list[int]:
    """Other MAACRO processes (not this one or the launcher that started it) running for more
    than min_age_s - only called when no MAACRO window exists."""
    import os
    import subprocess
    me, parent = os.getpid(), os.getppid()
    script = ("$now = Get-Date; Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
              "Where-Object { $_.CommandLine -like '*maacro*main.py*' } | "
              "ForEach-Object { '{0} {1}' -f $_.ProcessId, ($now - $_.CreationDate).TotalSeconds }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                             text=True, timeout=15, creationflags=0x08000000).stdout   # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                pid, age = int(parts[0]), float(parts[1].replace(",", "."))
            except ValueError:
                continue
            if pid not in (me, parent) and age > min_age_s:
                pids.append(pid)
    return pids


def log_crashes() -> None:
    """Write any uncaught error to the open game's logs/YYYY-MM-DD.log
    (games/<game>/logs, next to its macro log).

    The shortcut runs pythonw.exe (no console window), so without this a
    crash outside the macro loop would vanish without a trace."""
    import threading
    import traceback
    from datetime import datetime

    def write(exc_type, exc, tb) -> None:
        try:
            from games.registry import last_game
            log_dir = last_game().logs
            log_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now()
            text = "".join(traceback.format_exception(exc_type, exc, tb)).rstrip()
            with open(log_dir / f"{now:%Y-%m-%d}.log", "a", encoding="utf-8") as file:
                file.write(f"{now:%H:%M:%S} [Error] Crash (uncaught):\n{text}\n")
        except OSError:
            pass

    def on_error(exc_type, exc, tb) -> None:
        write(exc_type, exc, tb)
        sys.__excepthook__(exc_type, exc, tb)

    def on_thread_error(args) -> None:
        if args.exc_type is not SystemExit:
            write(args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = on_error
    threading.excepthook = on_thread_error


def main() -> int:
    log_crashes()
    if "--wait-for" in sys.argv:            # restarted after an update: let the old copy close first
        try:
            from maacro.self_update import wait_for_exit
            wait_for_exit(int(sys.argv[sys.argv.index("--wait-for") + 1]))
        except (IndexError, ValueError):
            pass
    if already_running():
        return 0
    # Show MAACRO's own icon on the taskbar instead of Python's.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MAACRO.App")
    except (AttributeError, OSError):
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("MAACRO")
    app.setWindowIcon(QIcon(str(ICON)))
    splash = starting_box()
    move_old_layout()
    from maacro.ui.theme import STYLESHEET
    from maacro.ui.window import MainWindow
    app.setStyleSheet(STYLESHEET)
    window = MainWindow(exit_on_close=True)
    window.show()
    splash.close()
    code = app.exec()
    # End for sure: a thread still running (a bot, a reader) kept the process alive after
    # the window closed (live 2026-12-02), and then MAACRO wouldn't open again (one copy only).
    from maacro.ui.window import end_process_now
    end_process_now()               # not os._exit: that can hang in DLL goodbye code


def move_old_layout() -> None:
    """First start after the games/ update: the old files at the top go into
    games/anime_adventures (backup in old_layout_backup/). See maacro/migrate.py."""
    from maacro import migrate
    try:
        if migrate.needed():
            migrate.migrate()
    except OSError:
        pass        # never stop MAACRO from opening; the files stay where they were


def starting_box():
    """A small "starting" box, up in a fraction of a second, while the rest
    of MAACRO loads (Qt only: nothing heavy is imported for it). The window
    itself is see-through, so the box's rounded corners stay round."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget
    box = QWidget()
    box.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint
                       | Qt.WindowType.NoDropShadowWindowHint)
    box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    box.setFixedSize(280, 110)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    label = QLabel(f"MAACRO v{__version__}\nStarting…")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet("background:#0f1117; color:#e6e6f0; font-size:15px; font-weight:600;"
                        "border:1px solid #7c5cff; border-radius:12px;")
    layout.addWidget(label)
    box.show()
    QApplication.processEvents()
    return box


if __name__ == "__main__":
    sys.exit(main())
