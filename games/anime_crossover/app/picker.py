"""Picking a stage in Anime Crossover's stage windows.

The player opens the Story (or Elemental Caverns) window in the lobby; this
picks the map / cavern, the stage, the difficulty and presses Select or
Matchmaking, checking each step on the screen. What happens after that (the
match itself) isn't built yet.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

from . import stage_select as ss
from .catalogue import BY_KEY
from .settings import CrossoverSettings
from .shared import OcrLine, OcrReader, capture_window, find_roblox_window, inp

WINDOW_WAIT = 120         # s to wait for the player to open the stage window
STEP_WAIT = 0.6           # s after a click before reading again
MAX_CARD_CLICKS = 30      # Story: cards tried before giving up on a map
START_WAIT = {"Select": 40, "Matchmaking": 180}   # s for the window to close after the button


class StopPicking(Exception):
    """Stop pressed, Roblox gone, you switched away, or a step that can't be done (already logged)."""


def foreground_window() -> int:
    import ctypes
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    return user32.GetForegroundWindow() or 0


class StagePicker(QThread):
    log = Signal(str, str)          # text, level ("Info" / "Warn" / "Error" / "Success")
    status = Signal(str)

    def __init__(self, settings: CrossoverSettings, parent=None, reader: OcrReader | None = None,
                 clock=time.monotonic, sleep=time.sleep):
        super().__init__(parent)
        self.settings = settings
        self._reader = reader
        self._clock, self._sleep_fn = clock, sleep
        self.hwnd: int | None = None
        self.result: str | None = None      # "started" / "failed" / "stopped"
        self._had_focus = False             # Roblox has been in front since the start

    # --- helpers ------------------------------------------------------------
    def foreground(self) -> int:
        return foreground_window()

    def _check(self) -> None:
        if self.isInterruptionRequested():
            raise StopPicking("stopped")
        if getattr(self.settings, "stop_on_switch", True) and self.hwnd:
            if self.foreground() == self.hwnd:
                self._had_focus = True
            elif self._had_focus:
                # You switched to another window: stop now, never pull Roblox back in front.
                self.log.emit("You switched away from Roblox — stopped (nothing more is pressed).", "Warn")
                raise StopPicking("stopped")

    def act(self, name: str, *args, **kwargs):
        """Every key press / click goes through here: checked first, so nothing
        is pressed (and Roblox isn't brought back) once you've switched away -
        and nothing at all unless Roblox is really the window in front (live
        2026-12-02 16:04: Roblox didn't come up, the walk's keys went into
        MAACRO's own window and garbled the plan text)."""
        self._check()
        if name != "key_up":
            self.bring_roblox()
        return getattr(inp, name)(*args, **kwargs)

    def bring_roblox(self) -> None:
        if not self.hwnd or self.foreground() == self.hwnd:
            if self.hwnd:
                self._had_focus = True
            return
        for _ in range(4):
            inp.focus(self.hwnd)
            if self.foreground() == self.hwnd:
                self._had_focus = True
                return
            self._sleep_fn(0.25)
        self.log.emit("Couldn't bring Roblox to the front — stopped without pressing anything. Click on "
                      "Roblox once, then Start again.", "Error")
        raise StopPicking("no focus")

    def _sleep(self, seconds: float) -> None:
        end = self._clock() + seconds
        while self._clock() < end:
            self._check()
            self._sleep_fn(min(0.1, max(0.0, end - self._clock())))

    def _frame(self) -> np.ndarray:
        frame = capture_window(self.hwnd) if self.hwnd else None
        if frame is None:
            self.log.emit("Roblox window not found (closed or minimised).", "Error")
            raise StopPicking("no window")
        return frame[:, :, :3] if frame.ndim == 3 and frame.shape[2] == 4 else frame

    def read(self, scale: float = 1.0, box: tuple[int, int, int, int] | None = None) -> list[OcrLine]:
        """Text on screen (box = x, y, w, h of a part of it; scale > 1 reads small text better)."""
        self._check()
        frame = self._frame()
        ox = oy = 0
        if box is not None:
            x, y, w, h = (int(v) for v in box)
            x, y = max(0, x), max(0, y)
            frame, ox, oy = frame[y:y + h, x:x + w], x, y
        if frame.size == 0:
            return []
        if scale != 1.0:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        if self._reader is None:
            self._reader = OcrReader()
        lines = self._reader.read(frame)
        if scale == 1.0 and not ox and not oy:
            return lines
        return [_moved(line, scale, ox, oy) for line in lines]

    def click(self, point, what: str) -> None:
        self._check()
        x, y = (point.x, point.y) if hasattr(point, "x") and not isinstance(point, OcrLine) else ss.center(point)
        self.act("click", self.hwnd, x, y)
        self.log.emit(f"Clicked {what}.", "Info")
        self._sleep(STEP_WAIT)

    def _fail(self, text: str) -> None:
        self.log.emit(text, "Warn")
        raise StopPicking(text)

    # --- run ----------------------------------------------------------------------
    def run(self) -> None:
        mode = BY_KEY[self.settings.mode]
        try:
            if not mode.ready:
                self._fail(f"{mode.name} isn't built yet: {mode.note}")
            self.hwnd = find_roblox_window()
            if not self.hwnd:
                self._fail("Roblox isn't open.")
            kind = "story" if mode.key == "story" else "caverns"
            lines = self.wait_for_window(kind, mode.name)
            if kind == "story":
                self.pick_story(lines)
            else:
                self.pick_cavern(lines)
            self.start_stage()
            self.result = "started"
        except StopPicking as stop:
            self.result = "stopped" if str(stop) == "stopped" else "failed"
            if self.result == "stopped":
                self.log.emit("Stopped.", "Info")
        except Exception as error:           # never crash the window over one run
            self.result = "failed"
            self.log.emit(f"Stage picking failed: {error!r}", "Error")
        finally:
            self.status.emit("")

    def wait_for_window(self, kind: str, name: str) -> list[OcrLine]:
        title = "Story" if kind == "story" else "Elemental Caverns"
        self.status.emit(f"Waiting for the {title} window")
        deadline = self._clock() + WINDOW_WAIT
        told = False
        while True:
            lines = self.read()
            seen = ss.window_kind(lines)
            if seen == kind:
                self.log.emit(f"{title} window found.", "Info")
                return lines
            if not told:
                self.log.emit(f"Open the {title} window in the lobby — {name} starts from there.", "Info")
                told = True
            if self._clock() > deadline:
                self._fail(f"The {title} window didn't open within {WINDOW_WAIT // 60} minutes.")
            self._sleep(1.0)

    # --- Story ----------------------------------------------------------------------
    def pick_story(self, lines: list[OcrLine]) -> None:
        s = self.settings
        self.status.emit(f"Story: {s.story_map}")
        layout = ss.StoryLayout.find(lines)
        if layout is None:
            self._fail("The Story window's buttons can't be read.")
        if layout.shows_map(lines, s.story_map):
            self.log.emit(f"{s.story_map} is already picked.", "Info")
        else:
            self.find_story_map(layout)
        lines = self.read()
        layout = ss.StoryLayout.find(lines) or layout
        tile = ss.find_label(lines, s.story_stage) or (ss.find_word(lines, s.story_stage)
                                                      if s.story_stage == "Infinity" else None)
        if tile is None:
            self._fail(f"{s.story_stage} isn't on the Story window (not unlocked yet?).")
        self.click(tile, s.story_stage)
        self.set_difficulty(s.difficulty)

    def find_story_map(self, layout: ss.StoryLayout) -> None:
        """Click cards until the right side shows the map. Text on the cards
        first (when it reads), else every card from the top of the list down."""
        name = self.settings.story_map
        u = layout.unit
        list_box = (layout.card_slots()[0].x - 0.3 * u, layout.friends.y,
                    0.6 * u, 1.15 * u)
        line = ss.best_line(self.read(2.0, list_box), name, 0.8)
        if line is not None:
            self.click(line, f"the {name} card")
            if layout.shows_map(self.read(), name):
                return
        spot = layout.list_point()
        self.act("scroll", self.hwnd, spot.x, spot.y, -15)          # to the top
        self._sleep(0.4)
        seen: list[str] = []
        clicks = 0
        same_rounds = 0
        while clicks < MAX_CARD_CLICKS:
            new = False
            for index, slot in enumerate(layout.card_slots()):
                self.click(slot, f"map card {index + 1}")
                clicks += 1
                lines = self.read()
                if layout.shows_map(lines, name):
                    self.log.emit(f"{name} picked.", "Info")
                    return
                title = ss.norm(layout.panel_title(lines))
                if title and title not in seen:
                    seen.append(title)
                    new = True
            same_rounds = 0 if new else same_rounds + 1
            if same_rounds >= 2:                              # the end of the list
                break
            self.act("scroll", self.hwnd, spot.x, spot.y, 2)
            self._sleep(0.4)
        self._fail(f"{name} wasn't found in the Story list (locked, or its name didn't read).")

    # --- Elemental Caverns --------------------------------------------------------------
    def pick_cavern(self, lines: list[OcrLine]) -> None:
        cavern = self.settings.cavern
        self.status.emit(f"Elemental Caverns: {cavern}")
        line = ss.find_cavern(lines, cavern)
        if line is None:
            listed = ss.cavern_lines(lines)
            if not listed:
                self._fail("The cavern list can't be read.")
            spot = ss.center(listed[len(listed) // 2])
            for direction in (-10, 3, 3, 3, 3):                # top first, then down
                self.act("scroll", self.hwnd, spot.x, spot.y, direction)
                self._sleep(0.4)
                line = ss.find_cavern(self.read(), cavern)
                if line is not None:
                    break
        if line is None:
            self._fail(f"{cavern} isn't in the cavern list.")
        self.click(line, cavern)
        self.set_difficulty(self.settings.cavern_difficulty)

    # --- both ---------------------------------------------------------------------------
    def set_difficulty(self, wanted: str) -> None:
        value, shown = ss.read_difficulty(self.read())
        if value is None:
            self.log.emit(f"No difficulty box seen — keeping the game's choice ({wanted} wanted).", "Warn")
            return
        if shown == wanted:
            return
        self.click(value, f"the difficulty box ({shown})")
        box = (value.x - 2 * value.w, value.y - 8 * value.h, 5 * value.w, 9 * value.h)
        option = ss.difficulty_option(self.read(2.0, box), value, wanted)
        if option is None:
            self.click(value, "the difficulty box (closing it)")
            self._fail(f"{wanted} isn't in the difficulty list.")
        self.click(option, wanted)
        _, now = ss.read_difficulty(self.read())
        if now != wanted:
            self._fail(f"{wanted} didn't take (locked?). Shown: {now or 'unreadable'}.")
        self.log.emit(f"Difficulty: {wanted}.", "Info")

    def start_stage(self) -> None:
        button_name = self.settings.join
        lines = self.read()
        button = ss.find_word(lines, button_name)
        if button is None:
            self._fail(f"No {button_name} button.")
        self.click(button, button_name)
        self.status.emit("Starting the stage")
        deadline = self._clock() + START_WAIT[button_name]
        while self._clock() < deadline:
            if ss.window_kind(self.read()) is None:
                self.log.emit("Stage window closed: the stage is starting.", "Info")
                return
            self._sleep(1.0)
        self._fail(f"The stage window is still open {START_WAIT[button_name]} s after {button_name}.")


def _moved(line: OcrLine, scale: float, ox: int, oy: int) -> OcrLine:
    """A line read on a cut-out / zoomed picture, back in window pixels."""
    def box(item):
        return (int(item.x / scale + ox), int(item.y / scale + oy), int(item.w / scale), int(item.h / scale))
    words = tuple(w._replace(**dict(zip("xywh", box(w)))) for w in line.words)
    x, y, w, h = box(line)
    return OcrLine(line.text, x, y, w, h, words)
