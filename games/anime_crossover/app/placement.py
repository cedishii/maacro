"""Placements pinned on a screenshot: the data behind the Placement page.

The player takes a screenshot of the view they'll play from (standing where the
walk ends, camera as they play), clicks where each unit goes (keys 1-7, one
colour each) and puts the actions in order: each unit has the wave it goes
down on (0 = before the start), its upgrade (Auto top / bottom) and the wave
that starts; a Ready row sits among the before-start units. This becomes the
plan text the runner plays (plan.py), next to the plan's walk and unit names.

Saved as plans/<name>.layout.json; the screenshot is plans/<name>.png (the same
picture the runner matches the view against).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .plan import PLANS_DIR, _safe

KEYS = "1234567"
KEY_COLOURS = {          # distinct on the game's greens and browns
    "1": "#ff3b3b", "2": "#ff9f1a", "3": "#ffe11a", "4": "#3bdc5a",
    "5": "#1ad9ff", "6": "#4d6bff", "7": "#ff3bd5",
}
SPOT_R = (0.008, 0.012)  # how far from the pin a unit may go (the player pin-points it)
# A new pin's Auto: every unit upgrades unless told otherwise (live 2026-12-03 a layout saved with
# "no auto" everywhere lost: nothing upgraded). Changing a unit's Auto makes it that key's default.
DEFAULT_AUTO = {"1": "top", "2": "top", "3": "top", "4": "bot", "5": "top", "6": "top", "7": "bot"}


@dataclass
class Item:
    kind: str                     # "unit" or "ready"
    key: str = ""
    x: float = 0.0
    y: float = 0.0
    wave: int = 0                 # placed from this wave (0 = before the start)
    auto: str = ""                # "", "top", "bot"
    auto_wave: int = 0            # Auto switched on from this wave (≤ wave = right after placing)

    def label(self, items: list["Item"]) -> str:
        if self.kind == "ready":
            return "Ready (start the match)"
        same = [i for i in items if i.kind == "unit" and i.key == self.key]
        return f"Key {self.key} · {same.index(self) + 1}"


@dataclass
class Layout:
    items: list[Item] = field(default_factory=lambda: [Item("ready")])
    key_auto: dict = field(default_factory=lambda: dict(DEFAULT_AUTO))
    max_first: str = "7"          # other units' Auto waits until this key's unit is maxed ("" = off)

    # --- editing -----------------------------------------------------------------
    def units(self) -> list[Item]:
        return [i for i in self.items if i.kind == "unit"]

    def add_unit(self, key: str, x: float, y: float) -> Item:
        """A new unit: before the start goes before Ready, otherwise at the end."""
        unit = Item("unit", key, round(x, 4), round(y, 4), auto=self.key_auto.get(key, "top"))
        ready = self.ready_index()
        self.items.insert(ready if ready is not None else len(self.items), unit)
        return unit

    def remove(self, item: Item) -> None:
        if item.kind == "unit":
            self.items.remove(item)

    def move(self, item: Item, step: int) -> None:
        i = self.items.index(item)
        j = max(0, min(len(self.items) - 1, i + step))
        self.items.insert(j, self.items.pop(i))

    def ready_index(self) -> int | None:
        return next((n for n, i in enumerate(self.items) if i.kind == "ready"), None)

    def problems(self) -> list[str]:
        """Things that can't work as ordered."""
        out = []
        ready = self.ready_index()
        if ready is None:
            out.append("There's no Ready row.")
            return out
        for item in self.items[:ready]:
            if item.kind == "unit" and item.wave > 0:
                out.append(f"{item.label(self.items)} is set for wave {item.wave} but sits before Ready "
                           "(waves only come after the start) - it's played after Ready.")
        none = self.without_auto()
        if none:
            out.append("No Auto (won't upgrade): " + ", ".join(u.label(self.items) for u in none) + ".")
        return out

    def without_auto(self) -> list[Item]:
        return [u for u in self.units() if not u.auto]

    def give_auto(self) -> None:
        """Units without Auto get their key's default."""
        for unit in self.without_auto():
            unit.auto = self.key_auto.get(unit.key, "top")

    # --- the plan ------------------------------------------------------------------
    def plan_lines(self) -> list[str]:
        """The steps (without the walk / units lines)."""
        ready = self.ready_index()
        before = [i for i in self.items[:ready] if i.kind == "unit" and i.wave == 0] if ready is not None else []
        after = [i for i in self.items if i.kind == "unit" and i not in before]
        after.sort(key=lambda i: i.wave)                     # stable: same wave keeps the list order
        lines: list[str] = []
        pending: list[tuple[int, str]] = []                  # (wave, "auto ...") switched on later

        gate = self.max_first if any(u.key == self.max_first for u in self.units()) else ""
        held: list[tuple[int, str]] = []                     # Auto lines waiting for the gate unit's max

        def place(unit: Item) -> None:
            spot = f"at {unit.x:.4f} {unit.y:.4f} r {SPOT_R[0]} {SPOT_R[1]}"
            if gate and unit.key != gate and unit.auto:
                lines.append(f"place {unit.key} {spot}   # {unit.label(self.items)} (Auto once key {gate} is maxed)")
                held.append((unit.auto_wave, f"auto {unit.key} {unit.auto} at {unit.x:.4f} {unit.y:.4f}"))
                return
            if unit.auto and unit.auto_wave <= unit.wave:
                lines.append(f"place {unit.key} {spot} auto {unit.auto}   # {unit.label(self.items)}")
            else:
                lines.append(f"place {unit.key} {spot}   # {unit.label(self.items)}")
                if unit.auto:
                    pending.append((unit.auto_wave, f"auto {unit.key} {unit.auto} at {unit.x:.4f} {unit.y:.4f}"))

        def flush(up_to: int) -> None:
            nonlocal current
            for wave, line in sorted((p for p in pending if p[0] <= up_to), key=lambda p: p[0]):
                if wave > current:
                    lines.append(f"wave {wave}")
                    current = wave
                lines.append(line)
                pending.remove((wave, line))

        current = 0
        for unit in before:
            place(unit)
        lines.append("ready")
        if before:
            # After Ready: before the start no coins come in, so a unit queued for coins
            # (Bulma after Madara: 650 + 950 > 750) only goes down once the match runs.
            keys = " ".join(dict.fromkeys(u.key for u in before))
            lines.append(f"wait for {keys}")
        for unit in after:
            flush(unit.wave)
            if unit.wave > current:
                lines.append(f"wave {unit.wave}")
                current = unit.wave
            place(unit)
        flush(10 ** 6)
        if held:
            lines.append(f"wait maxed {gate}")
            for wave, line in sorted(held, key=lambda p: p[0]):
                if wave > current:
                    lines.append(f"wave {wave}")
                    current = wave
                lines.append(line)
        return lines

    def plan_text(self, header: str) -> str:
        """The whole plan: the header lines kept from the old plan (units, walk, notes),
        then the steps from the pins."""
        return header.rstrip() + "\n# --- from the Placement page (screenshot pins) ---\n" + \
            "\n".join(self.plan_lines()) + "\n"

    # --- files -----------------------------------------------------------------------
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"items": [asdict(i) for i in self.items], "key_auto": self.key_auto,
                                    "max_first": self.max_first}, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Layout":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items = [Item(**{k: v for k, v in raw.items() if k in Item.__dataclass_fields__})
                     for raw in data.get("items", [])]
        except (OSError, ValueError, TypeError):
            return cls()
        key_auto = dict(DEFAULT_AUTO)
        key_auto.update({k: v for k, v in (data.get("key_auto") or {}).items() if v in ("", "top", "bot")})
        max_first = data.get("max_first", "7")
        layout = cls(items or [Item("ready")], key_auto, max_first if max_first in ("", *KEYS) else "7")
        if layout.ready_index() is None:
            layout.items.append(Item("ready"))
        return layout


def layout_path(name: str, folder: Path | None = None) -> Path:
    return (folder or PLANS_DIR) / _safe(name) / "layout.json"


def plan_header(plan_text: str) -> str:
    """The lines of a plan the Placement page keeps: notes, units, walk, key (zoom etc.) -
    everything before the first place / ready / wait / auto step."""
    keep = []
    for line in plan_text.splitlines():
        word = line.split("#", 1)[0].strip().lower().split(" ", 1)[0]
        if word in ("place", "ready", "wave", "auto") or (word == "wait"):
            break
        if line.strip().startswith("# --- from the Placement page"):
            break
        keep.append(line)
    return "\n".join(keep)
