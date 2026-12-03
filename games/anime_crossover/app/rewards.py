"""The drops on Anime Crossover's end screen ("Rewards": a row of item cards, each with
its name at the bottom and "x642" at the top right).

The text is white with a dark outline on colourful pictures; reading only the white
(as dark on light) at 2x and 3x reads it well: names reliably, counts mostly (a digit
can still come out wrong - the run's end screen is saved next to it to check).
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

import cv2
import numpy as np

BAND = (0.25, 0.425, 0.75, 0.60)    # x0, y0, x1, y1 (window fractions): the cards, under the "Rewards" title
KNOWN = ("EXP", "Gems", "Rough Topaz", "Topaz Fragment", "Topaz Shard", "Sushi Roll", "Crystal Helix", "Ramen",
         "Rift Orb", "Truth-Seeking Orb")
_COUNT = re.compile(r"^[x×X\"'*%]\s*([0-9OoIlSsBZz|q'\",.]+)$")
_DIGITS = str.maketrans("OoIl|qSsBZz\"", "001119558224")   # a 4 often reads as "
SCALES = (2.0, 2.5, 3.0, 4.0)
CARD = 15                           # px (window): two reads closer than this are the same card


def _white_text(band: np.ndarray, value: int = 190, sat: int = 70) -> np.ndarray:
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    white = ((hsv[..., 2] > value) & (hsv[..., 1] < sat)).astype(np.uint8) * 255
    return cv2.cvtColor(255 - white, cv2.COLOR_GRAY2BGR)


def _number(text: str) -> int | None:
    """"x642" → 642. The x reads as x, X, ×, a quote or *; digits as S (5), l (1), O (0)..."""
    text = text.strip()
    m = _COUNT.match(text)
    if m:
        digits = m.group(1).translate(_DIGITS)
    elif text.isdigit():
        digits = text
    else:
        return None
    digits = digits.replace("'", "").replace(",", "").replace(".", "")
    return int(digits) if digits.isdigit() else None


def _name(text: str) -> str:
    """The closest known item ("Sushi ROIL" → "Sushi Roll"), else the text as read."""
    cleaned = re.sub(r"[^A-Za-z ]+", "", text).strip()
    if not cleaned:
        return ""
    best = max(KNOWN, key=lambda k: SequenceMatcher(None, k.lower(), cleaned.lower()).ratio())
    if SequenceMatcher(None, best.lower(), cleaned.lower()).ratio() >= 0.7:
        return best
    return cleaned.title()


def _pieces(line, scale: float):
    """A read line cut into its counts and names: [(x in the band, text)]. Windows OCR can
    put two cards' text on one line ("x1 x436", "Kewa x216"): words far apart are split,
    and every count is a piece of its own."""
    words = list(getattr(line, "words", ()) or ())
    if not words:
        return [(line.x / scale, line.text)]
    out, group = [], []
    for word in words:
        if _number(word.text) is not None:
            if group:
                out.append(group)
                group = []
            out.append([word])
            continue
        if group and word.x - (group[-1].x + group[-1].w) > max(group[-1].h, word.h) * 1.2:
            out.append(group)
            group = []
        group.append(word)
    if group:
        out.append(group)
    return [(g[0].x / scale, " ".join(w.text for w in g)) for g in out]


def read_rewards(frames, reader) -> list[tuple[str, int | None]]:
    """[(item, count or None)] left to right, from one end-screen frame or a few (every
    read votes: a count misread once is outvoted by the others)."""
    if isinstance(frames, np.ndarray):
        frames = [frames]
    names: list[tuple[float, str]] = []
    counts: list[tuple[float, int]] = []
    for frame in frames:
        h, w = frame.shape[:2]
        x0, y0, x1, y1 = (int(BAND[0] * w), int(BAND[1] * h), int(BAND[2] * w), int(BAND[3] * h))
        band = np.ascontiguousarray(frame[y0:y1, x0:x1, :3])
        for picture in (_white_text(band), _white_text(band, 165, 95)):
            for scale in SCALES:
                big = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                for line in reader.read(big):
                    for x, text in _pieces(line, scale):
                        number = _number(text)
                        if number is not None:
                            counts.append((x, number))
                            continue
                        name = _name(text)
                        if len(name) < 3:
                            continue
                        same = [i for i, (nx, _) in enumerate(names) if abs(nx - x) < CARD]
                        if not same:
                            names.append((x, name))
                        elif name in KNOWN and names[same[0]][1] not in KNOWN:
                            names[same[0]] = (names[same[0]][0], name)     # a known item beats a misread
    names.sort()
    out = []
    for i, (x, name) in enumerate(names):
        right = names[i + 1][0] if i + 1 < len(names) else 1e9
        # The count sits at the card's top right: right of its name, left of the next name.
        mine = [c for cx, c in counts if x < cx < right]
        out.append((name, Counter(mine).most_common(1)[0][0] if mine else None))
    return out


def as_text(rewards: list[tuple[str, int | None]]) -> str:
    return "; ".join(f"{name} x{count}" if count is not None else name for name, count in rewards)


def from_text(text: str) -> list[tuple[str, int | None]]:
    out = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(.*?)\s+x(\d+)$", part)
        out.append((m.group(1), int(m.group(2))) if m else (part, None))
    return out
