"""Playing Anime Crossover: stage window → match plan → end screen → again.

Start it anywhere:
  * a stage window (Story / Elemental Caverns) open → picks the stage first;
  * before the start (the "Start Game / Ready" vote) → plays the plan from the top;
  * in a match it didn't start → waits for the end (it doesn't know where units are);
  * the end screen → presses the end button (Replay / Next Level / Back to Lobby).
After Replay the plan runs again from the spawn.
"""
from __future__ import annotations

import dataclasses
import time

from PySide6.QtCore import Signal

from . import align
from . import match_screens as ms
from . import picker as _picker
from . import stage_select as ss
from .picker import StagePicker, StopPicking
from .plan import Step, parse_plan, spot_candidates
from .shared import inp

PLACE_TRIES = 6              # spots clicked before putting the unit away and trying again
PLACE_GIVE_UP = 8 * 60       # s on one unit before skipping it
WIDEN = (1.0, 2.0, 3.0, 4.0)  # the pin's oval, times this, on each round after the first one failed
REWARDS_WAIT = 6.0           # s at most for the end screen's reward cards to finish popping in
SPREAD = 0.003              # window fraction between two clicks of one round (times the widening)
RETRY_WAIT = 3.0             # s before trying a unit again
HOLDING = 0.015              # screen change after the key: holding a unit (4-50 % seen, 0.2 % idle)
PARK = (0.75, 0.13)          # where the mouse rests while comparing pictures (trees, no buttons)
AUTO_WAIT = 4 * 60           # s to wait for queued units before switching their Auto
MAX_WAIT = 15 * 60           # s to wait for "wait maxed" before switching the others on anyway
PLAYER = (0.499, 0.52)       # where the camera keeps your character (fraction of the window)
WALK_CLOSE = 0.012           # walk correction: close enough (fraction of the window)
WALK_SPEED = (0.09, 0.17)    # measured: window fractions a second for A/D and W/S (zoomed out)
WALK_STEPS = 8               # correction steps at most
END_WAIT = 30 * 60           # s in a match before giving up waiting for the end
LOBBY_WAIT = 90              # s after Back to Lobby / Next Level for something known


def switch_word(text: str) -> bool | None:
    """On / Off from a switch's text, whatever is stuck around it ("Auto On O", "O off", "Auto Off")."""
    for token in text.replace("'", " ").split():
        t = ms.norm(token)
        if t in ("off", "of", "oft", "0ff"):
            return False
        if t in ("on", "one", "0n"):
            return True
    t = ms.norm(text)
    if t.endswith(("off", "of")):
        return False
    if t.endswith(("on", "one")):
        return True
    return None


class MatchRunner(StagePicker):
    finished_run = Signal(bool)          # one match over: won?

    def __init__(self, settings, plan_text: str, parent=None, reference=None, **kwargs):
        super().__init__(settings, parent, **kwargs)
        self.plan = parse_plan(plan_text)
        self.reference = reference           # Path of the plan's view after the walk (or None)
        self.view = None                     # reference → live view transform (align.py)
        self.placed: dict[str, list[tuple[float, float]]] = {}
        self.names: dict[str, str] = {}          # hotbar key → the unit's name on its panel
        self.pending_auto: list[tuple] = []      # (key, x, y, top/bot, since): queued units still to switch
        self._auto_checked = -1e9
        self.wins = self.losses = 0

    # --- helpers ------------------------------------------------------------
    def size(self) -> tuple[int, int]:
        frame = self._frame()
        return frame.shape[1], frame.shape[0]

    def at(self, x: float, y: float) -> tuple[float, float]:
        w, h = self.size()
        return x * w, y * h

    def spot(self, x: float, y: float) -> tuple[float, float]:
        """A plan spot in window pixels, moved the way the view moved."""
        return self.at(*align.move(self.view, x, y))

    def correct_walk(self, reference) -> None:
        """Walk the rest of the way: where the reference's standing spot is in
        this view tells which way and how far is left (the camera follows the
        character, so the spot should be where the character is)."""
        for _ in range(WALK_STEPS):
            self._check()
            matrix, _points = align.find_transform(reference, self._frame())
            if matrix is None:
                self._fail("After the walk this view doesn't match the plan's saved view, so the character "
                           "isn't where the plan expects — stopped instead of placing units in the wrong "
                           "places. Check the walk (Record walk) or the camera, then Save view again.")
            tx, ty = align.move(matrix, *PLAYER)
            ex, ey = tx - PLAYER[0], ty - PLAYER[1]
            if abs(ex) <= WALK_CLOSE and abs(ey) <= WALK_CLOSE:
                return
            for error, (minus, plus), speed in ((ex, ("a", "d"), WALK_SPEED[0]), (ey, ("w", "s"), WALK_SPEED[1])):
                if abs(error) <= WALK_CLOSE:
                    continue
                key = minus if error < 0 else plus
                seconds = min(0.8, max(0.05, abs(error) / speed * 0.8))    # a bit short: no overshoot
                self.act("key_down", key)
                try:
                    end = time.perf_counter() + seconds
                    while time.perf_counter() < end:
                        inp.precise_sleep(min(0.02, max(0.0, end - time.perf_counter())))
                finally:
                    inp.key_up(key)
            self._sleep(0.5)
        self.log.emit("Walk check: still a little off after the corrections — the spots follow the view.",
                      "Info")

    def align_view(self, walked: bool = False) -> None:
        """After the walk: match this view with the plan's reference picture
        (correcting the walk first), so the spots follow it."""
        self.view = None
        if self.reference is None:
            return
        frame = self._frame()
        if self.reference.exists() and walked:
            import cv2
            reference = cv2.imread(str(self.reference))
            if reference is not None:
                self.correct_walk(reference)
                frame = self._frame()
        if not self.reference.exists():
            self.log.emit("The plan has no saved view: the walk can't be checked and the spots are used "
                          "as written. Stand where the walk ends and press 'Save view'.", "Warn")
            return
        import cv2
        reference = cv2.imread(str(self.reference))
        if reference is None:
            return
        self.view, points = align.find_transform(reference, frame)
        if self.view is None:
            self.log.emit(f"This view doesn't match the plan's picture ({points} points) — using the spots "
                          "as written. Did the walk end somewhere else?", "Warn")
        else:
            dx, dy = align.move(self.view, 0.5, 0.5)
            self.log.emit(f"View matched ({points} points; centre off by {dx - 0.5:+.3f}, {dy - 0.5:+.3f}).",
                          "Info")

    def read_screen(self):
        """Lines for telling the screens apart. At the full 1920 width the
        "Wave 10 / 25" line didn't read live; 80 % size reads it."""
        lines = self.read()
        if ms.screen(lines) is None and not ss.window_kind(lines):
            smaller = self.read(0.8)
            if ms.screen(smaller) is not None:
                return smaller
        return lines

    def park(self) -> None:
        self.act("move_to", self.hwnd, *self.at(*PARK))

    def deselect(self) -> None:
        """Click empty scenery: an open unit panel closes, so a panel showing
        after clicking a spot belongs to the unit standing there."""
        self.act("click", self.hwnd, *self.at(*PARK))
        self._sleep(0.3)

    def unit_there(self, slot: str, x: float, y: float, quiet: bool = False) -> bool:
        x, y = getattr(self, "landed", {}).get((slot, round(x, 4), round(y, 4)), (x, y))
        self._own = (slot, round(x, 4), round(y, 4)) in getattr(self, "own_spots", set())
        return self._unit_there(slot, x, y, quiet)

    def _unit_there(self, slot: str, x: float, y: float, quiet: bool = False) -> bool:
        """Click the spot (after closing any panel): is a key-`slot` unit standing there?
        The spot is where its feet are; small units (Batman) are also tried a little higher."""
        px, py = self.spot(x, y)
        _, h = self.size()
        for lift in (0.0, 0.014, 0.028):
            self.deselect()
            self.act("click", self.hwnd, px, py - lift * h)
            self._sleep(0.7)
            if self.right_unit(slot, quiet):
                return True
        return False

    def holding(self, base, frame=None) -> float:
        """How much the screen differs from `base` (taken with nothing held)."""
        return ms.change(base, self._frame() if frame is None else frame)

    # --- main loop ----------------------------------------------------------------
    def run(self) -> None:
        try:
            self.hwnd = _picker.find_roblox_window()
            if not self.hwnd:
                self._fail("Roblox isn't open.")
            self.loop()
            self.result = "stopped"
        except StopPicking as stop:
            self.result = "stopped" if str(stop) == "stopped" else "failed"
            if self.result == "stopped":
                self.log.emit("Stopped.", "Info")
        except Exception as error:               # never crash the window over one run
            self.result = "failed"
            self.log.emit(f"Stopped by an error: {error!r}", "Error")
        finally:
            try:
                inp.release_all()
            except Exception:
                pass
            self.status.emit("")

    def loop(self) -> None:
        told = None
        while True:
            self._check()
            lines = self.read_screen()
            kind = ms.screen(lines)
            window = None if kind else ss.window_kind(lines)
            if window and self.settings.mode in ("story", "caverns"):
                self.pick_stage(lines)
                continue
            if kind == "prestart":
                self.play_match()
                continue
            if kind == "end":
                self.finish(lines)
                continue
            if kind == "match":
                if told != "match" and self.already_there():
                    # Standing where the walk ends: pick the plan up from here (units already
                    # down are counted, missing ones placed, Auto switched on where it's off).
                    self.log.emit("A match is going and you're at the plan's spot — picking it up from here.",
                                  "Info")
                    told = "match"
                    self.play_match(resume=True)
                    continue
                if told != "match":
                    self.log.emit("A match is going and you're not where the plan's walk ends — waiting for "
                                  "its end (the plan starts with the next one).", "Info")
                    told = "match"
                self.status.emit("Waiting for the end of this match")
                self._sleep(3)
                continue
            if told != "unknown":
                self.log.emit("Waiting for a stage window, a match start or an end screen…", "Info")
                told = "unknown"
            self.status.emit("Waiting")
            self._sleep(2)

    def pick_stage(self, lines) -> None:
        kind = "story" if self.settings.mode == "story" else "caverns"
        if ss.window_kind(lines) != kind:
            self._fail(f"That's the {'Elemental Caverns' if kind == 'story' else 'Story'} window, but the "
                       f"mode is {'Story' if kind == 'story' else 'Elemental Caverns'}.")
        if kind == "story":
            self.pick_story(lines)
        else:
            self.pick_cavern(lines)
        self.start_stage()

    # --- the match ----------------------------------------------------------------
    def play_match(self, resume: bool = False) -> None:
        """Play the plan. resume: the match (or the plan) is already under way - no walk,
        no Ready once it's started, and units already standing at their spots are counted."""
        self.placed = {}
        self.names = {}
        self.pending_auto = []
        self.own_spots = set()                     # (key, x, y) MAACRO itself placed this match
        self.landed = {}                           # (key, pin x, y) → where it went down, off its pin
        self.aliases = {}                          # key → other names its units showed (upgrades)
        self.ready_wanted = False
        self.view = None
        self.resuming = resume
        self.walked = False
        self.fixed_names = {}
        for step in self.plan:
            if step.kind == "units":
                self.fixed_names.update(dict(step.slots))
        self.names = dict(self.fixed_names)
        started = time.monotonic()
        self.match_started = None if resume else self._clock()     # its time goes into the run history
        if resume or not any(step.kind == "walk" for step in self.plan):
            self.align_view()
        self.log.emit(f"{'Picking up' if resume else 'Match start —'} the plan ({len(self.plan)} steps).", "Info")
        for index, step in enumerate(self.plan, start=1):
            self._check()
            self.status.emit(f"Step {index}/{len(self.plan)}: {step.describe()}")
            if self.ended():
                self.log.emit("The match ended before the plan was done.", "Warn")
                return
            self.keep_ready()
            self.settle_autos()
            getattr(self, f"do_{step.kind}")(step)
        self.log.emit(f"Plan done ({(time.monotonic() - started) / 60:.1f} min) — waiting for the end.", "Info")
        deadline = self._clock() + END_WAIT
        while self._clock() < deadline:
            if ms.screen(self.read()) == "end":
                return
            self.keep_ready()
            self.settle_autos()
            self.status.emit("Plan done — waiting for the end" + (
                f" ({len(self.pending_auto)} queued unit(s) still to switch to Auto)" if self.pending_auto else ""))
            self._sleep(3)
        self._fail(f"No end screen after {END_WAIT // 60} minutes.")

    def ended(self) -> bool:
        return ms.screen(self.read()) == "end"

    def already_there(self) -> bool:
        """The view already matches the plan's saved view (standing where the walk ends)."""
        if self.reference is None or not self.reference.exists():
            return False
        import cv2
        reference = cv2.imread(str(self.reference))
        if reference is None:
            return False
        matrix, _ = align.find_transform(reference, self._frame())
        if matrix is None:
            return False
        tx, ty = align.move(matrix, *PLAYER)
        return abs(tx - PLAYER[0]) <= 2 * WALK_CLOSE and abs(ty - PLAYER[1]) <= 2 * WALK_CLOSE

    def do_walk(self, step: Step) -> None:
        if getattr(self, "resuming", False):
            return                                   # already checked: standing at the plan's spot
        if self.already_there():
            self.log.emit("Already standing where the walk ends — no walk (units already down are counted).",
                          "Info")
            self.resuming = True
            self.align_view()
            return
        self.log.emit(f"Walking: {step.text[5:]}", "Info")
        self.act("focus", self.hwnd)
        if step.sprint:
            self.act("key_down", "shift")
        try:
            for part in step.walk:
                self._check()
                if part.turn:
                    self.act("turn_camera", part.turn)
                    continue
                for key in part.keys:
                    self.act("key_down", key)
                try:
                    end = time.perf_counter() + part.seconds
                    while time.perf_counter() < end:
                        self._check()
                        inp.precise_sleep(min(0.02, max(0.0, end - time.perf_counter())))
                finally:
                    for key in part.keys:
                        inp.key_up(key)
        finally:
            if step.sprint:
                inp.key_up("shift")
        self._sleep(0.4)
        self.walked = True                           # from the spawn: none of our units are down yet
        self.align_view(walked=True)

    def do_ready(self, step: Step | None = None) -> None:
        """Press Ready and make sure the vote counted. Live 2026-12-02 15:03 "Ready" didn't
        read once, MAACRO gave up and the whole 296 s timer ran out with everything queued."""
        w = ms.wave(self.read_screen())
        if w is not None and w[0] > 0:
            return                                   # the match is already on
        self.ready_wanted = True
        for attempt in range(4):
            point, lines = self.ready_point()
            if point is None:
                if ms.wave(lines) not in (None,) and ms.wave(lines)[0] > 0:
                    return                                       # the match is on
                if ms.screen(lines) not in ("prestart", None):
                    return
                self._sleep(0.8)
                continue
            self.click(point, "Ready")
            self._sleep(0.8)
            if not self.vote_open():
                self.ready_wanted = False
                return
        self.log.emit("Ready didn't take yet — pressing it again between steps.", "Warn")

    def ready_point(self):
        """(where Ready is, the lines read). The word at 100 / 80 / 150 % size, or (the box
        reads but not the word) just under "0/1 Votes"."""
        lines = []
        w, h = self.size()
        for scale in (1.0, 0.8, 1.5):
            lines = self.read(scale)
            button = ms.find(lines, "Ready")
            if button is not None and 0.38 * w < button.x + button.w / 2 < 0.62 * w and button.y < 0.35 * h:
                return button, lines                             # only the one in the vote box
            votes = next((l for l in lines if "vote" in ms.norm(l.text) or "wtes" in ms.norm(l.text)), None)
            title = ms.find(lines, "Start Game")
            if votes is not None and title is not None:
                cx = title.x + title.w / 2
                gap = (votes.y + votes.h / 2) - (title.y + title.h / 2)
                return ss.Point(cx, votes.y + votes.h / 2 + 1.4 * gap), lines
        return None, lines

    def vote_open(self) -> bool:
        """The Start Game box still waits for a vote ("0/1 Votes")."""
        for scale in (1.0, 0.8):
            lines = self.read(scale)
            for line in lines:
                t = ms.norm(line.text)
                if ("vote" in t or "wtes" in t) and t.startswith(("0", "o")):
                    return True
            if ms.find(lines, "Start Game") is not None:
                return ms.find(lines, "Ready") is not None
        return False

    def keep_ready(self) -> None:
        """Between steps: Ready was asked for but the match hasn't started - press again."""
        if getattr(self, "ready_wanted", False):
            w = ms.wave(self.read_screen())
            if w is not None and w[0] > 0:
                self.ready_wanted = False
            elif self.vote_open():
                self.do_ready()
            else:
                self.ready_wanted = False

    def do_wave(self, step: Step) -> None:
        target = int(step.number)
        while True:
            lines = self.read_screen()
            if ms.screen(lines) == "end":
                return
            w = ms.wave(lines)
            if w is not None and w[0] >= target:
                return
            self._sleep(1.5)

    def do_waitmax(self, step: Step) -> None:
        """Wait until the key's unit shows MAXED on its panel (live: Bulma's bottom path ends
        with "MAXED OUT"); placed units keep fighting, only the next Auto steps wait."""
        spots = self.placed.get(step.slot, [])
        if not spots:
            self.log.emit(f"Wait maxed: no key-{step.slot} unit placed — going on.", "Warn")
            return
        self.log.emit(f"Waiting until key {step.slot} is maxed before switching the others to Auto.", "Info")
        deadline = self._clock() + MAX_WAIT
        while self._clock() < deadline:
            if self.ended():
                return
            self.settle_autos()
            if self.unit_there(step.slot, *spots[0], quiet=True) and self.panel_says_maxed():
                self.deselect()
                self.log.emit(f"Key {step.slot} is maxed — switching the others to Auto.", "Info")
                return
            self.deselect()
            self.status.emit(f"Waiting until key {step.slot} is maxed")
            self._sleep(6)
        self.log.emit(f"Key {step.slot} didn't show MAXED in {MAX_WAIT // 60} minutes — switching the others "
                      "to Auto anyway.", "Warn")

    def panel_says_maxed(self) -> bool:
        w, h = self.size()
        for scale in (1.0, 0.8):
            for line in self.read(scale):
                if line.x < w * 0.3 and "maxed" in ms.norm(line.text):
                    return True
        return False

    def do_units(self, step: Step) -> None:
        pass                                          # read at the start of the match

    def do_wait(self, step: Step) -> None:
        self._sleep(step.number)

    def do_key(self, step: Step) -> None:
        self.act("press", self.hwnd, step.slot)
        self._sleep(0.3)

    def do_place(self, step: Step) -> None:
        if getattr(self, "resuming", False):
            self.place_resuming(step)
            return
        start = 0
        taken = self.placed.setdefault(step.slot, [])
        # Units already standing there (MAACRO restarted mid-plan) are counted - not needed right after
        # walking in from the spawn, and checking costs ~4 s a unit (live 2026-12-03: 8.5 s a placement).
        if (not getattr(self, "walked", False) and (step.x, step.y) not in taken
                and self.unit_there(step.slot, step.x, step.y, quiet=True)):
            # Already standing there (e.g. MAACRO was restarted mid-plan): count it, don't place another.
            taken.append((step.x, step.y))
            self.log.emit(f"Key {step.slot} is already at its spot — counted, not placed again.", "Info")
            start = 1
            if step.path and not self.auto_on_open_panel(step.slot, step.path):
                self.pending_auto.append((step.slot, step.x, step.y, step.path, self._clock()))
        self.deselect()
        for n in range(start, step.count):
            label = f"key {step.slot} ({n + 1}/{step.count})" if step.count > 1 else f"key {step.slot}"
            if not self.place_one(step, label):
                self.log.emit(f"Skipped {label}: not placed in {PLACE_GIVE_UP // 60} minutes.", "Warn")
                continue
            if step.path:
                x, y = self.placed[step.slot][-1]
                if not getattr(self, "last_queued", False) and self.auto_on_open_panel(step.slot, step.path):
                    continue
                self.pending_auto.append((step.slot, x, y, step.path, self._clock()))
                self.settle_autos(force=True)

    def place_resuming(self, step: Step) -> None:
        """Picking a plan up: for each unit of the step, a unit of that key already at the
        next spot is counted (and its Auto switched on if it's off); only missing ones are placed."""
        taken = self.placed.setdefault(step.slot, [])
        for n in range(step.count):
            label = f"key {step.slot} ({n + 1}/{step.count})" if step.count > 1 else f"key {step.slot}"
            everyone = [p for spots in self.placed.values() for p in spots]
            spots = spot_candidates(step, everyone)
            if spots and self.unit_there(step.slot, *spots[0], quiet=True):
                taken.append(spots[0])
                self.log.emit(f"{label.capitalize()} is already down — counted.", "Info")
                if step.path and not self.auto_on_open_panel(step.slot, step.path):
                    self.pending_auto.append((step.slot, *spots[0], step.path, self._clock()))
                continue
            self.deselect()
            if not self.place_one(step, label):
                self.log.emit(f"Skipped {label}: not placed in {PLACE_GIVE_UP // 60} minutes.", "Warn")
                continue
            if step.path:
                x, y = taken[-1]
                if not getattr(self, "last_queued", False) and self.auto_on_open_panel(step.slot, step.path):
                    continue
                self.pending_auto.append((step.slot, x, y, step.path, self._clock()))
                self.settle_autos(force=True)

    def auto_on_open_panel(self, slot: str, path: str) -> bool:
        """Right after a placement the game opens that unit's panel: switch its
        Auto there and then (no clicking the unit again, no reading which unit
        it is - live, Batman's panel read too badly for that and its Auto never
        went on)."""
        toggles = self.panel_toggles()
        if len(toggles) < 2:
            return False
        if self.switch_auto(0 if path == "top" else 1):
            self.log.emit(f"Auto {path} on for key {slot} (right after placing).", "Info")
            return True
        return False

    def settle_autos(self, force: bool = False) -> None:
        """Switch Auto on for placed units that asked for it, once they stand
        there (queued ones are tried again every few seconds)."""
        if not self.pending_auto or (not force and self._clock() - self._auto_checked < 5):
            return
        self._auto_checked = self._clock()
        for item in list(self.pending_auto):
            slot, x, y, path, since = item
            self._check()
            if not self.unit_there(slot, x, y):
                continue
            if self.switch_auto(0 if path == "top" else 1):
                self.pending_auto.remove(item)
                self.log.emit(f"Auto {path} on for key {slot} at {x:.3f} {y:.3f}.", "Info")
            else:
                self.log.emit(f"Auto {path} for key {slot}: the switch didn't confirm — trying again.", "Warn")
        self.deselect()
        late = [item for item in self.pending_auto if self._clock() - item[4] > 20]
        if late and self._clock() - getattr(self, "_late_told", -1e9) > 30:
            self._late_told = self._clock()
            keys = ", ".join(f"key {s}" for s, *_ in late)
            self.log.emit(f"STILL NO AUTO on {len(late)} unit(s) ({keys}) — retrying; switch them by hand "
                          "if this keeps up.", "Warn")

    def place_one(self, step: Step, label: str) -> bool:
        """Park the mouse, take a picture, press the key: the screen changes
        (the range, green / red ground) = holding it. Click inside the oval:
        when the screen is back to the picture, it's down (or queued: the game
        places it by itself once there's money). Still holding after a few
        spots → press the key again to put it away and retry later."""
        taken = self.placed.setdefault(step.slot, [])
        everyone = [p for spots in self.placed.values() for p in spots]
        deadline = self._clock() + PLACE_GIVE_UP
        told = False
        tries = 0                             # rounds of spots clicked: each one looks a bit further out
        tried: set = set()
        self.deselect()                       # an open unit panel could sit under a spot (its buttons!)
        while self._clock() < deadline:
            if self.ended():
                return False
            self.park()
            self._sleep(0.25)
            base = self._frame()
            self.act("press", self.hwnd, step.slot)
            self._sleep(0.4)
            held = self._frame()
            moved = self.holding(base, held)
            if moved < HOLDING:
                if not told:
                    self.log.emit(f"Key {step.slot} didn't pick up a unit — trying again.", "Info")
                    told = True
                self._sleep(RETRY_WAIT)
                continue
            spots = self.spots_round(step, everyone, tries, tried)
            if tries and tries <= len(WIDEN) and spots:
                self.log.emit(f"{label}: trying spots around its pin (up to {WIDEN[tries - 1]:g}x its "
                              "oval).", "Info")
            tries += 1
            for x, y in spots:
                tried.add((round(x, 4), round(y, 4)))
                self._check()
                self.act("click", self.hwnd, *self.spot(x, y))
                self._sleep(0.35)
                lines = self.read()
                was_queued = ms.queued(lines)
                self.park()
                self._sleep(0.3)
                after = self._frame()
                # Down = the picture is back to how it was before the key (closer to that
                # than to the "holding" picture; moving enemies change both alike). A unit
                # that only fits on roofs changes the screen by just ~4 %.
                if ms.change(base, after) < ms.change(held, after):
                    taken.append((x, y))
                    self.last_queued = was_queued
                    self.own_spots.add((step.slot, round(x, 4), round(y, 4)))
                    if tries > 1:                  # off its pin: later steps naming the pin find it here
                        self.landed[(step.slot, round(step.x, 4), round(step.y, 4))] = (x, y)
                    if was_queued:
                        self.log.emit(f"Queued {label} at {x:.3f} {y:.3f} (not enough coins yet — the game "
                                      "places it when there's money).", "Info")
                    else:
                        self.log.emit(f"Placed {label} at {x:.3f} {y:.3f}.", "Info")
                        self.learn_name(step.slot)
                        self.check_placed_unit(step.slot, lines)
                    return True
            self.act("press", self.hwnd, step.slot)                    # put it away
            self._sleep(0.4)
            if ms.screen(self.read_screen()) == "prestart":
                # Before the start there's no money coming in and the game doesn't queue units
                # (live: stuck 3 min on a Madara with 100 coins): start the match.
                self.log.emit(f"{label} can't go down before the start — pressing Ready so money comes in.",
                              "Info")
                self.do_ready(step)
            if not told:
                self.log.emit(f"{label}: no spot in the oval took it — trying again.", "Warn")
                told = True
            self._sleep(RETRY_WAIT)
        return False

    def check_placed_unit(self, slot: str, lines) -> None:
        """The panel that opened after placing names another unit than this key's: say so
        (live 2026-12-03: a Knight King, hotbar key 2 - not in the plan - stood on key 4's spot)."""
        from difflib import SequenceMatcher
        want = self.names.get(slot)
        if not want:
            return
        w, h = self.size()
        name = ms.panel_name(lines, w, h)
        if not name:
            return
        known = [want, *self.aliases.get(slot, ())] if isinstance(getattr(self, "aliases", None), dict) else [want]
        if max(SequenceMatcher(None, ms.norm(name), ms.norm(k)).ratio() for k in known) < 0.5:
            self.log.emit(f"Key {slot} put down '{name}', not {want} — is the hotbar still in the plan's order "
                          f"(units line)?", "Warn")

    @staticmethod
    def spots_round(step: Step, everyone, tries: int, tried: set) -> list[tuple[float, float]]:
        """The spots for one round of clicks. The first round is the pin itself; when none
        took the unit, later rounds spread over a wider oval around it (live 2026-12-03: four
        losses in a row with key 4 refused on its pin for 2.5 minutes, while the old tries
        all sat within 3 pixels of each other)."""
        if tries == 0:
            return spot_candidates(step, everyone)[:PLACE_TRIES]
        scale = WIDEN[min(tries, len(WIDEN)) - 1]
        wide = dataclasses.replace(step, rx=max(step.rx, 0.008) * scale, ry=max(step.ry, 0.012) * scale)
        out: list[tuple[float, float]] = []
        for x, y in spot_candidates(wide, everyone):
            if (round(x, 4), round(y, 4)) in tried:
                continue
            # spread the round out: not two clicks on (almost) the same pixel
            if all(abs(x - ox) >= SPREAD * scale or abs(y - oy) >= SPREAD * scale * 1.5 for ox, oy in out):
                out.append((x, y))
            if len(out) == PLACE_TRIES:
                break
        return out

    def learn_name(self, slot: str) -> None:
        """After a placement the unit's panel shows it: remember its name."""
        if slot in self.names or getattr(self, "fixed_names", None):
            return
        w, h = self.size()
        name = ms.panel_name(self.read(), w, h)
        if name and name not in self.names.values():
            self.names[slot] = name

    def do_auto(self, step: Step) -> None:
        if step.spot:                                    # one unit, by its spot
            x, y = step.spot
            if self.unit_there(step.slot, x, y) and self.switch_auto(0 if step.path == "top" else 1):
                self.log.emit(f"Auto {step.path} on for key {step.slot} at {x:.3f} {y:.3f}.", "Info")
            else:
                self.pending_auto.append((step.slot, x, y, step.path, self._clock()))
            self.deselect()
            return
        units = self.placed.get(step.slot, [])
        if not units:
            self.log.emit(f"Auto {step.path}: no key-{step.slot} units placed.", "Warn")
            return
        done = 0
        waiting = list(units)
        deadline = self._clock() + AUTO_WAIT
        while waiting and self._clock() < deadline:
            for x, y in list(waiting):
                self._check()
                if not self.unit_there(step.slot, x, y):
                    continue                                    # queued: not there yet
                waiting.remove((x, y))
                if self.switch_auto(0 if step.path == "top" else 1):
                    done += 1
            if waiting:
                if self.ended():
                    break
                self._sleep(RETRY_WAIT)
        if waiting:
            self.log.emit(f"Auto {step.path}: {len(waiting)} key-{step.slot} unit(s) never showed up "
                          f"(still queued?).", "Warn")
        level = "Info" if done == len(units) else "Warn"
        self.log.emit(f"Auto {step.path} on {done}/{len(units)} key-{step.slot} units.", level)

    def do_waitfor(self, step: Step) -> None:
        if self.vote_open():
            # Still before the start: queued units can't go down (no coins come in) - start it.
            self.log.emit("Waiting for units before the start can't work (no coins come in) — pressing Ready.",
                          "Info")
            self.do_ready()
        want = [(slot, x, y) for slot in step.slots for x, y in self.placed.get(slot, [])]
        if not want:
            self.log.emit(f"Wait for: no key {', '.join(step.slots)} units placed.", "Warn")
            return
        deadline = self._clock() + PLACE_GIVE_UP
        while want and self._clock() < deadline:
            for item in list(want):
                self._check()
                if self.unit_there(*item):
                    want.remove(item)
            if want:
                if self.ended():
                    return
                self.status.emit(f"Waiting for key {', '.join(sorted({s for s, _, _ in want}))} to go down")
                self._sleep(RETRY_WAIT)
        self.deselect()
        if want:
            self.log.emit(f"Key {', '.join(sorted({s for s, _, _ in want}))} still not down after "
                          f"{PLACE_GIVE_UP // 60} minutes — going on.", "Warn")
        else:
            self.log.emit(f"Key {', '.join(step.slots)} units are down.", "Info")

    def right_unit(self, slot: str, quiet: bool = False) -> bool:
        """The panel open is a key-`slot` unit: its name is the one learnt for
        that key, or (not learnt yet) not another key's."""
        w, h = self.size()
        lines = self.read()
        name = ms.panel_name(lines, w, h)
        # A panel is open when its name or both switches read (live: Batman's "Dark Knight"
        # panel read its switches badly - "Auto" alone, the second one not at all).
        if not name and len(self.panel_toggles()) < 2:
            if not quiet:
                self._why(slot, "no unit panel opened")
            return False                                         # no panel: nothing standing there
        if not name:
            return not self.names
        known = self.names.get(slot)
        if not known and getattr(self, "fixed_names", None):
            if not quiet:
                self._why(slot, f"key {slot} has no name in the plan's 'units' line")
            return False                               # the plan names its units: never guess
        if known:
            if ss.name_score(name, known) >= 0.8 or any(ss.name_score(name, a) >= 0.8
                                                        for a in getattr(self, "aliases", {}).get(slot, [])):
                return True
            others = [n for k, n in self.names.items() if k != slot]
            if getattr(self, "_own", False) and not any(ss.name_score(name, n) >= 0.8 for n in others):
                # MAACRO put this unit on this very spot and the name is no other key's: it was
                # renamed by an upgrade (live: Batman "Dark Knight" became "Dark Invader").
                self.aliases.setdefault(slot, []).append(name)
                self.log.emit(f"Key {slot}'s panel now says '{name}' (was '{known}') — same unit, renamed by "
                              "an upgrade.", "Info")
                return True
            if not quiet:
                self._why(slot, f"the panel says '{name}', not '{known}'")
            return False
        if any(ss.name_score(name, other) >= 0.8 for other in self.names.values()):
            return False
        self.names[slot] = name
        return True

    def _why(self, slot: str, reason: str) -> None:
        """Say once a while why a key's unit wasn't found (so a stuck Auto has a reason in the log)."""
        told = getattr(self, "_why_told", {})
        self._why_told = told
        if self._clock() - told.get(slot, -1e9) > 30:
            told[slot] = self._clock()
            self.log.emit(f"Key {slot} unit not found at its spot yet: {reason}.", "Info")

    def switch_auto(self, row: int) -> bool:
        """Turn the panel's Auto switch on (row 0 = top upgrade, 1 = bottom).

        A switch is clicked only when a close read of it says Off, and once per call: live
        2026-12-03 08:18 a second "to be sure" click after an unconfirmed first one switched
        Bulma's Auto back off, every retry, for three minutes - and the match was lost."""
        target = None
        for _ in range(3):
            toggles = self.panel_toggles()
            if len(toggles) >= 2:
                target = toggles[row][0]
            elif len(toggles) == 1:
                target = toggles[0][0]               # the other path is locked (it shows no switch)
            if target is not None:
                break
            self._sleep(0.4)                         # a banner over it, or still opening
        if target is None:
            self.log.emit("The unit's Auto switch didn't read — not clicked, trying again later.", "Warn")
            return False
        state = self.read_switch(target)
        if state is True:
            return True
        if state is None:
            self.log.emit("The Auto switch didn't read clearly — not clicked, trying again later.", "Warn")
            return False
        label = f"Auto ({'top' if row == 0 else 'bottom'})"
        self.click(ss.Point(*ms.toggle_point(target)), label)
        for _ in range(4):                           # the switch slides: give it a moment
            self._sleep(0.4)
            if self.read_switch(target) is True:
                return True
        self.log.emit(f"Clicked {label} but couldn't see it On — not clicking again now; it's read fresh "
                      "on the next try.", "Warn")
        return False

    def read_switch(self, line) -> bool | None:
        """On / Off of one switch, read up close at 2x (None = unreadable)."""
        word = next((wd for wd in line.words if ms.norm(wd.text) in ("auto", "alto")), None)
        boxes = []
        if word is not None:
            # the whole switch ("Auto On O": the knob reads as an O), then just right of "Auto"
            boxes.append((word.x - 4, word.y - 0.6 * word.h, 4.2 * word.w, 2.2 * word.h))
            boxes.append((word.x + 0.85 * word.w, word.y - 0.7 * word.h, 3.0 * word.w, 2.6 * word.h))
        else:                                        # only "Off" / "On" read: around it
            boxes.append((line.x - 0.6 * line.w, line.y - 0.7 * line.h, 2.4 * line.w, 2.6 * line.h))
        for box in boxes:
            for scale in (3.0, 2.0):
                for read in self.read(scale, box):
                    state = switch_word(read.text)
                    if state is not None:
                        return state
        return None

    def panel_toggles(self):
        w, h = self.size()
        toggles = ms.panel_toggles(self.read(), w, h)
        if len(toggles) < 2 or any(on is None for _, on in toggles[:2]):
            toggles = ms.panel_toggles(self.read(2.0, (0, int(h * 0.2), int(w * 0.3), int(h * 0.6))), w, h)
        return [self.switch_state(line) if on is None else (line, on) for line, on in toggles]

    def switch_state(self, auto):
        """Only "Auto" read (live: Goku's "Gi Weights Off" swallowed the switch's "Off"):
        read the switch itself, right of the word, at 2x."""
        word = next((wd for wd in auto.words if ms.norm(wd.text) in ("auto", "alto")), auto)
        box = (word.x + 0.85 * word.w, word.y - 0.7 * word.h, 3.0 * word.w, 2.6 * word.h)
        for line in self.read(2.0, box):
            t = ms.norm(line.text)
            if t.endswith(("off", "of")):
                return line, False
            if t.endswith(("on", "one")):
                return line, True
        return auto, None

    # --- the end ------------------------------------------------------------------
    def record_run(self, won: bool) -> str:
        """The match into runs/runs.csv (with its drops and a picture of the end screen).
        Returns the drops as text."""
        from datetime import datetime
        from . import history, rewards
        from .plan import container, container_label
        folder = getattr(self, "runs_dir", None) or history.RUNS_DIR
        try:
            frame, frames = self.settled_rewards(won)
            drops = rewards.as_text(rewards.read_rewards(frames or [frame], self._reader_for_rewards()))
            frame = frames[-1] if frames else frame
            shot = f"{datetime.now():%Y%m%d_%H%M%S}_{'win' if won else 'loss'}.jpg"
            folder.mkdir(parents=True, exist_ok=True)
            import cv2
            cv2.imwrite(str(folder / shot), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        except Exception as error:                     # never lose the result over the picture
            drops, shot = "", ""
            self.log.emit(f"Drops not read: {error!r}", "Warn")
        started = getattr(self, "match_started", None)
        seconds = int(self._clock() - started) if started is not None else None
        s = self.settings
        difficulty = s.difficulty if s.mode == "story" else s.cavern_difficulty if s.mode == "caverns" else ""
        history.record(won, container_label(container(s)), difficulty, seconds, drops, shot, folder)
        self.match_started = None
        return drops

    def settled_rewards(self, won: bool):
        """The end screen once its reward cards have all popped in (live 2026-12-03: read
        straight away, one win had no cards yet and another was caught mid-animation).
        Returns (the last frame, the frames showing the same cards twice in a row or more)."""
        from . import rewards
        frame = self._frame()
        if not won:                                   # a loss shows no rewards: nothing to wait for
            return frame, []
        frames, last = [], None
        deadline = self._clock() + REWARDS_WAIT
        while True:
            names = [n for n, _ in rewards.read_rewards(frame, self._reader_for_rewards())]
            if names and names == last:
                frames.append(frame)
                if len(frames) >= 3:
                    break
            else:
                frames = [frame] if names else []
            last = names
            if self._clock() >= deadline:
                break
            self._sleep(0.6)
            frame = self._frame()
        return frame, frames if len(frames) >= 2 else ([frame] if last else [])

    def _reader_for_rewards(self):
        if self._reader is None:
            from .shared import OcrReader
            self._reader = OcrReader()
        return self._reader

    def finish(self, lines) -> None:
        result = ms.won(lines)
        if result is None:
            result = ms.won(self.read(0.8))
        if result is not None:
            if result:
                self.wins += 1
            else:
                self.losses += 1
            self.finished_run.emit(result)
        word = {True: "Won", False: "Lost", None: "Match over"}[result]
        drops = self.record_run(result) if result is not None else ""
        self.log.emit(f"{word}. ({self.wins} won, {self.losses} lost this session)"
                      + (f" Drops: {drops}." if drops else ""), "Success" if result else "Info")
        choice = self.settings.end_action
        buttons = ms.end_buttons(lines)
        button = buttons.get(choice)
        if button is None and choice != "Replay":
            self.log.emit(f"No {choice} button — pressing Replay.", "Warn")
            choice, button = "Replay", buttons.get("Replay")
        if button is None:
            self._sleep(1.5)
            return
        self.click(button, choice)
        deadline = self._clock() + LOBBY_WAIT
        while self._clock() < deadline:
            self._sleep(1.5)
            if ms.screen(self.read()) != "end":
                return
        self._fail(f"Still on the end screen {LOBBY_WAIT} s after {choice}.")

