"""Reading Anime Crossover's match screens (from the player's screenshots, 2026-12-02).

    before the start   "Wave 0 / 25", a "Start Game  0/1 Votes  [Ready]  296s" box
    in the match       "Wave 13 / 25", "Enemies 59 / 150", hearts; hotbar 1-7 at the bottom
    placing a unit     the ground you can place on turns bright green (a third of the
                       picture; under 2 % otherwise)
    holding a unit     a preview with its range follows the mouse; where it can go turns
                       green (the ground for most units, only roofs for some), the rest red.
                       Not enough coins: "Not enough Coins - Unit queued and will place itself
                       once you can afford it!" (the game places it later by itself).
                       Pressing the unit's key again puts it away (Q doesn't).
    a unit's panel     left side: Lvl, name, two upgrades each with "Auto [ ] Off", Sell / Info
    the end            won: "Stage Completed!" + "Next Level", "Replay", "Back to Lobby";
                       lost: "Defeat!" + only "Replay", "Back to Lobby" (the title doesn't
                       read; no Next Level means lost). Both read best at 80 % size.
"""
from __future__ import annotations

import re

import cv2
import numpy as np

from .shared import OcrLine, fuzzy_in, norm  # noqa: F401  (norm used by the runner too)

END_BUTTONS = ("Next Level", "Replay", "Back to Lobby")
PLACING_GREEN = 0.12          # share of vivid green ground while placing (0.33-0.36 seen, < 0.02 not)


def green_share(frame: np.ndarray) -> float:
    """How much of the play area is the bright "you can place here" green."""
    h, w = frame.shape[:2]
    body = frame[int(h * 0.12):int(h * 0.78), int(w * 0.05):int(w * 0.66), :3]
    if body.size == 0:
        return 0.0
    hsv = cv2.cvtColor(np.ascontiguousarray(body), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float(((hue > 40) & (hue < 75) & (sat > 170) & (val > 170)).mean())


def placing(frame: np.ndarray) -> bool:
    return green_share(frame) >= PLACING_GREEN


def wave(lines: list[OcrLine]) -> tuple[int, int] | None:
    """(wave, last wave) from "Wave 13 / 25" ("O" read for 0, "I" for 1 too)."""
    digits = str.maketrans("OoIiLl|", "0011111")
    for line in lines:
        m = re.search(r"wave\s*([0-9OoIiLl|]+)\s*/\s*([0-9OoIiLl|]+)", line.text, re.IGNORECASE)
        if m:
            now, last = m.group(1).translate(digits), m.group(2).translate(digits)
            # A misread must never stop the run (live 2026-12-04: "1L1"); a wave past the last is a misread too.
            if now.isdigit() and last.isdigit() and int(now) <= int(last):
                return int(now), int(last)
    return None


def find(lines: list[OcrLine], words: str, threshold: float = 0.85) -> OcrLine | None:
    key = norm(words)
    for line in lines:
        t = norm(line.text)
        if t == key or (len(t) <= len(key) + 4 and fuzzy_in(words, line.text, threshold)):
            return line
    return None


def end_buttons(lines: list[OcrLine]) -> dict[str, OcrLine]:
    out = {}
    for name in END_BUTTONS:
        line = find(lines, name)
        if line is not None:
            out[name] = line
    return out


def screen(lines: list[OcrLine]) -> str | None:
    """'end', 'prestart', 'match' or None."""
    if len(end_buttons(lines)) >= 2:
        return "end"
    if find(lines, "Start Game") is not None and find(lines, "Ready") is not None:
        return "prestart"
    w = wave(lines)
    if w is not None:
        # "Wave 0 / 25" is before the start even when the vote box doesn't read
        # (live: right after Replay it was taken for a match and nothing was placed).
        return "prestart" if w[0] == 0 else "match"
    return None


def won(lines: list[OcrLine]) -> bool | None:
    """True for "Stage Completed!" (or a Next Level button), False for "Defeat!"
    (or an end screen without Next Level), None if it isn't an end screen."""
    if any(fuzzy_in("stage completed", line.text, 0.8) for line in lines):
        return True
    if any(fuzzy_in(word, line.text, 0.85) for line in lines for word in ("defeat", "failed", "game over")):
        return False
    buttons = end_buttons(lines)
    if len(buttons) >= 2:
        return "Next Level" in buttons
    return None


def change(before: np.ndarray, after: np.ndarray) -> float:
    """How much of the play area looks different (0-1). Holding a unit (its
    range, green / red ground) changed 4 % (a roof-only unit) to 50 %; nothing
    happening 0.2 %. The unit panel (left) and the manager (right) are left out."""
    def body(frame):
        h, w = frame.shape[:2]
        part = frame[int(h * 0.1):int(h * 0.82), int(w * 0.28):int(w * 0.92), :3]
        small = cv2.resize(np.ascontiguousarray(part), None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(small, (5, 5), 0).astype(np.int16)
    a, b = body(before), body(after)
    if a.shape != b.shape:
        return 1.0
    return float((np.abs(a - b).max(axis=2) > 45).mean())


def queued(lines: list[OcrLine]) -> bool:
    """The "Not enough Coins - Unit queued ..." message."""
    return any(fuzzy_in("not enough coins", line.text, 0.8) or fuzzy_in("unit queued", line.text, 0.8)
               for line in lines)


def panel_name(lines: list[OcrLine], width: int, height: int) -> str:
    """The unit's name on its panel ("Boulmi", "Modoro", "Dark Knight"): the
    line above the first Auto switch, right of the picture."""
    toggles = panel_toggles(lines, width, height)
    sells = [line for line in lines if norm(line.text).startswith(("sell", "seu")) and line.x < width * 0.15]
    # The top of the upgrade area: a switch, or "Upgrade Path Locked" / "MAXED OUT" where a path
    # has no switch any more (live: Bulma's top path locks once her bottom one is on Auto).
    marks = [line.y for line, _ in toggles] + [
        line.y for line in lines
        if line.x < width * 0.3 and height * 0.2 < line.y < height * 0.8
        and any(word in norm(line.text) for word in ("locked", "maxed", "upgrade"))]
    if marks:
        top = min(marks)
    elif sells:                                     # no switch read: the name sits ~0.26 h above Sell
        top = sells[0].y - height * 0.17
    else:
        return ""
    names = [line for line in lines
             if width * 0.13 < line.x + line.w / 2 < width * 0.28 and top - height * 0.09 < line.y < top - 4
             and len(norm(line.text)) >= 3 and not norm(line.text).startswith(("auto", "stats", "lvl"))
             and sum(c.isalpha() for c in line.text) >= 3]          # not a price like "300"
    return max(names, key=lambda line: line.h).text.strip() if names else ""


def panel_toggles(lines: list[OcrLine], width: int, height: int) -> list[tuple[OcrLine, bool | None]]:
    """A unit panel's two Auto switches (top upgrade first): (line, on?) with
    on None when only "Auto" was read."""
    found = []
    for line in lines:
        if line.x > width * 0.3 or not (height * 0.2 < line.y < height * 0.8):
            continue
        t = norm(line.text)
        autoish = t[:2] in ("au", "al", "an")            # "Auto", read "Alto" too
        if t.endswith(("off", "of")) and len(t) <= 8 and (autoish or len(t) <= 3):
            found.append((line, False))
        elif t.endswith(("on", "one")) and len(t) <= 8 and (autoish or len(t) <= 3):
            found.append((line, True))                   # "Auto On", "Alto On", "Auto One"
        elif t in ("auto", "alto"):
            found.append((line, None))
    found.sort(key=lambda pair: pair[0].y)
    # One per row: two reads of the same switch ("Auto" and "Off") count once.
    rows: list[tuple[OcrLine, bool | None]] = []
    for line, state in found:
        if rows and abs(rows[-1][0].y - line.y) < line.h * 1.5:
            if rows[-1][1] is None:
                rows[-1] = (line, state)
            continue
        rows.append((line, state))
    return rows


def toggle_point(line: OcrLine) -> tuple[float, float]:
    """Where to click a switch: on its "Off" / "On" word (inside the switch)."""
    for word in reversed(line.words):
        if norm(word.text) in ("off", "on", "one", "of"):
            return word.x + word.w / 2, word.y + word.h / 2
    if norm(line.text) in ("auto", "alto"):
        return line.x + 2.75 * line.w, line.y + line.h / 2      # the switch sits right of "Auto"
    return line.x + line.w - 10, line.y + line.h / 2
