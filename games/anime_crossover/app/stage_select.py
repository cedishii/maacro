"""Reading Anime Crossover's stage windows (Story, Elemental Caverns).

Pure functions over text-recognition lines, so they can be checked on
screenshots. Measured on the player's screenshots (2026-12, 1920x991 Roblox):

Story window
    "STORY" title, "Friends Only  [Off]" top right, map cards on the left,
    the picked map on the right (big title, e.g. "Hidden Village"), then
    "Difficulty / Normal▾", the tiles "Stage 1  Stage 2  Stage 3  Infinity" and
    "Select  Matchmaking  Leave" at the bottom. The map titles on the cards are
    pink on a picture and often don't read, but the big title on the right
    does, so a card is found by clicking it and reading that title.
    The difficulty list opens upwards: Normal, Hard, Extreme, Nightmare
    (locked ones have a padlock and don't change the value).

Elemental Caverns window
    "ELEMENTAL CAVERNS" title, the caverns as a list on the left (read well),
    scrolls; the right side has the cavern's title and "Difficulty" like Story.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import NamedTuple

from .catalogue import DIFFICULTIES
from .shared import OcrLine, fuzzy_in, norm


class Point(NamedTuple):
    x: float
    y: float


def center(line: OcrLine) -> Point:
    return Point(line.x + line.w / 2, line.y + line.h / 2)


# --- matching -----------------------------------------------------------------
def same_label(text: str, label: str) -> bool:
    """A short button label, letter for letter ("Stage 1" is not "Stage 3")."""
    return norm(text) == norm(label)


def starts_label(text: str, label: str, letters: int = 5) -> bool:
    """A label that may be cut off or have a symbol stuck on ("Nightma",
    "Normal▾" → "NormalL")."""
    t, l = norm(text), norm(label)
    n = min(len(l), max(letters, len(t) - 2))
    return len(t) >= min(letters, len(l)) and t[:n] == l[:n]


def name_score(text: str, name: str) -> float:
    """How well a line reads as a name (1 = exactly). Extra letters after the
    name (an icon read as "g" or "4") don't count against it, but a longer
    word does: "Lightning Cavern" is not "Light Cavern"."""
    t, n = norm(text), norm(name)
    if not t or not n:
        return 0.0
    if t.startswith(n) and len(t) - len(n) <= 2:
        return 1.0
    return SequenceMatcher(None, n, t[:len(n) + 1]).ratio()


def best_line(lines: list[OcrLine], name: str, threshold: float = 0.85) -> OcrLine | None:
    scored = [(name_score(line.text, name), line) for line in lines]
    scored = [(s, line) for s, line in scored if s >= threshold]
    return max(scored, key=lambda pair: pair[0])[1] if scored else None


def find_label(lines: list[OcrLine], label: str) -> OcrLine | None:
    """A button by its label: the whole line, or one word of it (Stage tiles
    sit on one line: "Stage 1 Stage 2 ...")."""
    for line in lines:
        if same_label(line.text, label):
            return line
    words = norm(label)
    for line in lines:
        # Two-word labels ("Stage 1") as a pair of words on a longer line.
        ws = line.words
        for i in range(len(ws)):
            for j in (i + 1, i + 2):
                if j > len(ws):
                    break
                part = ws[i:j]
                if norm("".join(w.text for w in part)) == words:
                    left, top = part[0].x, min(w.y for w in part)
                    right = max(w.x + w.w for w in part)
                    bottom = max(w.y + w.h for w in part)
                    return OcrLine(" ".join(w.text for w in part), left, top, right - left, bottom - top, part)
    return None


def find_word(lines: list[OcrLine], word: str) -> OcrLine | None:
    """A label that may have a stray mark stuck to it ("4Select")."""
    exact = find_label(lines, word)
    if exact is not None:
        return exact
    key = norm(word)
    for line in lines:
        t = norm(line.text)
        if key in t and len(t) - len(key) <= 2:
            return line
    return None


# --- which window --------------------------------------------------------------
def window_kind(lines: list[OcrLine]) -> str | None:
    """'story', 'caverns' or None (another screen)."""
    if any(fuzzy_in("elemental caverns", line.text, 0.85) for line in lines) or \
            sum(name_score(line.text, "Fire Cavern") >= 0.85 or "cavern" in norm(line.text)
                for line in lines) >= 3:
        return "caverns"
    story = StoryLayout.find(lines)
    if story is not None:
        return "story"
    return None


# --- the Story window ---------------------------------------------------------
# Measured on the screenshot (offsets in units of u = Matchmaking.y - Friends Only.y).
CARD_X = -0.829          # card column centre, from Matchmaking's left edge
CARD_Y = (0.234, 0.504, 0.769)  # fully visible card centres, from Friends Only
PANEL_X = (-0.60, -0.25)  # the picked map's title: its left edge, from Matchmaking's left edge
PANEL_Y = (0.05, 0.45)   # ... and its top, from Friends Only


class StoryLayout(NamedTuple):
    friends: OcrLine      # "Friends Only"
    matchmaking: OcrLine  # "Matchmaking"

    @classmethod
    def find(cls, lines: list[OcrLine]) -> "StoryLayout | None":
        friends = next((line for line in lines if fuzzy_in("friends only", line.text, 0.85)), None)
        mm = find_word(lines, "Matchmaking")
        if friends is None or mm is None or mm.y <= friends.y:
            return None
        has_stages = find_label(lines, "Stage 1") or find_word(lines, "Infinity")
        if not has_stages:
            return None
        return cls(friends, mm)

    @property
    def unit(self) -> float:
        return float(self.matchmaking.y - self.friends.y)

    def card_slots(self) -> list[Point]:
        """Where the fully visible map cards are (top to bottom)."""
        u = self.unit
        x = self.matchmaking.x + CARD_X * u
        return [Point(x, self.friends.y + dy * u) for dy in CARD_Y]

    def list_point(self) -> Point:
        """Over the card list (for the wheel)."""
        return self.card_slots()[1]

    def panel_lines(self, lines: list[OcrLine]) -> list[OcrLine]:
        """The text at the top of the right side: the picked map's title and its subtitle."""
        u, mm, fr = self.unit, self.matchmaking, self.friends
        return [line for line in lines
                if mm.x + PANEL_X[0] * u <= line.x <= mm.x + PANEL_X[1] * u
                and fr.y + PANEL_Y[0] * u <= line.y <= fr.y + PANEL_Y[1] * u]

    def shows_map(self, lines: list[OcrLine], name: str) -> bool:
        return best_line(self.panel_lines(lines), name, 0.8) is not None

    def panel_title(self, lines: list[OcrLine]) -> str:
        panel = sorted(self.panel_lines(lines), key=lambda line: line.y)
        return panel[0].text if panel else ""


# --- difficulty (both windows) -------------------------------------------------
def read_difficulty(lines: list[OcrLine]) -> tuple[OcrLine | None, str | None]:
    """(the shown value's line, its name) under the "Difficulty" label."""
    label = next((line for line in lines if starts_label(line.text, "Difficulty", 6)), None)
    if label is None:
        return None, None
    below = [line for line in lines
             if label.y < line.y <= label.y + 3 * label.h + 10
             and abs(center(line).x - center(label).x) <= 2 * label.w]
    for line in sorted(below, key=lambda line: line.y):
        for name in DIFFICULTIES:
            if starts_label(line.text, name):
                return line, name
    return None, None


def difficulty_option(lines: list[OcrLine], value: OcrLine, name: str) -> OcrLine | None:
    """An option of the open difficulty list (it opens above the value)."""
    options = [line for line in lines
               if line.y < value.y - value.h / 2
               and abs(center(line).x - center(value).x) <= 1.5 * value.w
               and starts_label(line.text, name)]
    return max(options, key=lambda line: line.y) if options else None


# --- the Elemental Caverns window ---------------------------------------------
def cavern_lines(lines: list[OcrLine]) -> list[OcrLine]:
    return [line for line in lines if "cavern" in norm(line.text) and "elemental" not in norm(line.text)]


def find_cavern(lines: list[OcrLine], cavern: str) -> OcrLine | None:
    return best_line(cavern_lines(lines), cavern, 0.85)
