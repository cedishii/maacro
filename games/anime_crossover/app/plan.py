"""A match plan: what to do from the spawn to the end, one step per line.

    walk a 0.8, w 1.6          walk from the spawn (keys + seconds; "walk sprint ..." holds Shift;
                               "turn 300" / "wait 0.5" work too - the Record button writes it)
    place 1 at 0.55 0.44       hotbar key 1, at that spot (0-1 across / down the Roblox window)
    place 1 x2 at 0.55 0.44 r 0.03 0.05
                               two of them, anywhere inside that oval (r = half width, half height)
    place 3 x2 at 0.39 0.78 auto top
                               ... and switch each one's top upgrade to Auto as soon as it stands
                               there (a unit queued for coins gets it when it appears)
    ready                      press Ready on the "Start Game" vote
    auto 7 bot                 every key-7 unit placed so far: switch its bottom upgrade to Auto
    auto 1 top                 ... its top upgrade
    auto 3 top at 0.41 0.77    only the key-3 unit at that spot (waits for it if it's still queued)
    units 1 Modoro, 7 Boulmi   the unit on each hotbar key, by the name on its panel: a unit
                               only counts as that key's when its panel shows this name
    wait maxed 7               wait until the key-7 unit's panel says MAXED (its upgrades are done);
                               the Auto steps after it switch the other units on only then
    wait for 1 7               wait until the key-1 and key-7 units placed so far are really
                               standing there (not only queued for coins); then the rest can be
                               pre-placed ("phantom": the game places them itself when there's money)
    wave 5                     wait until wave 5
    wait 2                     wait 2 seconds
    key o                      press a key

Lines starting with # are notes. Each mode / map / act has its own plan: games/anime_crossover/
plans/story/<map>/<act>/plan.txt (caverns/<cavern>/..., raid/<map>/..., rifts/<rift>/...).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .shared import inp, parse_walk

PLANS_DIR = Path(__file__).resolve().parents[1] / "plans"
DEFAULT_RADIUS = (0.025, 0.04)
SLOTS = tuple("1234567890")

DEFAULT_PLAN_NAME = "story/Hidden Village/Stage 3"   # the act the walk and spots were made for
# From the player's screenshots (2026-12-02), camera zoomed out before starting:
# spawn → left, then forward to the crossroads in front of the gate.
DEFAULT_PLAN = """\
# Hidden Village (Story). Zoom out before you press Start; the zoom is kept.
# Keys: 1 Madara, 3 Goku, 4 Batman, 7 Bulma (2, 5, 6 not used). Names as on their panels:
units 1 Modoro, 3 Ca-Carrot, 4 Dark Knight, 7 Boulmi
# Walk timed live 2026-12-02 (A 1.15 s, W 2.7 s); "Record walk" redoes it.
walk a 1.15, w 2.7
# Spots: the player's picture of 2026-12-02; they follow the view (plans/<name>.png).
place 1 at 0.554 0.425 r 0.025 0.040      # Madara, right of the crossroads
ready
place 7 at 0.459 0.368 r 0.020 0.035      # Bulma, on the platform left of the road
wait for 1 7                              # Madara and Bulma really down before the rest
auto 7 bot                                # Bulma first
auto 1 top                                # then the first Madara
# Everything after Bulma: Auto on as soon as each unit stands (Goku above all - without it, it's lost).
place 1 x2 at 0.554 0.425 r 0.025 0.040 auto top   # 2 more Madaras, same spot
place 3 x2 at 0.408 0.772 r 0.035 0.045 auto top   # 2 Gokus, on the roof bottom left
# 4 Batmans along the road going down-left (the player's winning round, 2026-12-02 13:56).
place 4 at 0.326 0.535 r 0.012 0.020 auto bot
place 4 at 0.294 0.595 r 0.012 0.020 auto bot
place 4 at 0.273 0.631 r 0.012 0.020 auto bot
place 4 at 0.245 0.666 r 0.012 0.020 auto bot
"""


@dataclass(frozen=True)
class Step:
    kind: str                       # walk / place / ready / auto / wave / wait / key
    line: int
    text: str
    slot: str = ""
    count: int = 1
    x: float = 0.0
    y: float = 0.0
    rx: float = DEFAULT_RADIUS[0]
    ry: float = DEFAULT_RADIUS[1]
    path: str = ""                  # auto: "top" / "bot"
    slots: tuple = ()               # wait for: hotbar keys; units: ((key, name), ...)
    spot: tuple = ()                # auto ... at x y: only the unit standing there
    number: float = 0.0             # wave / wait
    walk: tuple = ()                # parsed walk steps
    sprint: bool = False

    def describe(self) -> str:
        if self.kind == "place":
            return (f"place key {self.slot}" + (f" ×{self.count}" if self.count > 1 else "")
                    + (f", auto {self.path}" if self.path else ""))
        if self.kind == "auto":
            return f"auto {self.path} for key {self.slot}"
        if self.kind == "waitmax":
            return f"wait until key {self.slot} is maxed"
        if self.kind == "waitfor":
            return f"wait until key {', '.join(self.slots)} units are down"
        return self.text


_NUM = r"(\d*\.?\d+)"


def parse_plan(text: str) -> list[Step]:
    """Steps from the plan text. Raises ValueError naming the line."""
    steps: list[Step] = []
    for number, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        low = " ".join(line.lower().split())
        try:
            step = _parse_line(low, number)
            if step.kind == "units":                       # the names as written (capitals)
                step = _parse_line("units " + " ".join(line.split()[1:]), number)
            steps.append(step)
        except ValueError as error:
            raise ValueError(f"line {number} ('{line}'): {error}") from None
    return steps


def _parse_line(low: str, number: int) -> Step:
    word, _, rest = low.partition(" ")
    if word == "walk":
        sprint = rest.startswith("sprint ")
        route = rest[len("sprint "):] if sprint else rest
        walk = tuple(parse_walk(route))
        if not walk:
            raise ValueError("a walk needs steps, e.g. 'walk a 0.8, w 1.6'")
        if any(getattr(s, "until", "") for s in walk):
            raise ValueError("'until' isn't supported in a match walk")
        return Step("walk", number, low, walk=walk, sprint=sprint)
    if word == "place":
        m = re.fullmatch(rf"(\w)(?:\s+x(\d+))?\s+at\s+{_NUM}\s+{_NUM}(?:\s+r\s+{_NUM}(?:\s+{_NUM})?)?"
                         r"(?:\s+auto\s+(top|bot|bottom))?", rest)
        if not m:
            raise ValueError("should look like 'place 1 at 0.55 0.44' or "
                             "'place 1 x2 at 0.55 0.44 r 0.03 0.05 auto top'")
        slot, count = m.group(1), int(m.group(2) or 1)
        x, y = float(m.group(3)), float(m.group(4))
        rx = float(m.group(5)) if m.group(5) else DEFAULT_RADIUS[0]
        ry = float(m.group(6)) if m.group(6) else (rx * DEFAULT_RADIUS[1] / DEFAULT_RADIUS[0]
                                                   if m.group(5) else DEFAULT_RADIUS[1])
        if slot not in SLOTS:
            raise ValueError("the key is a hotbar number 1-9 or 0")
        if not (1 <= count <= 20):
            raise ValueError("x1 to x20")
        if not (0 < x < 1 and 0 < y < 1):
            raise ValueError("the spot is two numbers between 0 and 1 (across, down)")
        if not (0 < rx <= 0.2 and 0 < ry <= 0.2):
            raise ValueError("r is at most 0.2")
        path = {"top": "top", "bot": "bot", "bottom": "bot"}.get(m.group(7) or "", "")
        return Step("place", number, low, slot=slot, count=count, x=x, y=y, rx=rx, ry=ry, path=path)
    if word == "auto":
        m = re.fullmatch(rf"(\w)\s+(top|bot|bottom)(?:\s+at\s+{_NUM}\s+{_NUM})?", rest)
        if not m or m.group(1) not in SLOTS:
            raise ValueError("should look like 'auto 1 top', 'auto 7 bot' or 'auto 3 top at 0.41 0.77'")
        spot = (float(m.group(3)), float(m.group(4))) if m.group(3) else ()
        return Step("auto", number, low, slot=m.group(1), path="top" if m.group(2) == "top" else "bot",
                    spot=spot)
    if word == "ready" and not rest:
        return Step("ready", number, low)
    if word == "units":
        pairs = []
        for part in re.split(r"\s*,\s*", rest.strip()):
            m = re.fullmatch(r"(\w)\s+(.+)", part.strip())
            if not m or m.group(1) not in SLOTS:
                raise ValueError("should look like 'units 1 Modoro, 3 Ca-Carrot, 7 Boulmi'")
            pairs.append((m.group(1), m.group(2).strip()))
        return Step("units", number, low, slots=tuple(pairs))
    if word == "wait" and rest.startswith("maxed"):
        key = rest[5:].strip()
        if key not in SLOTS:
            raise ValueError("should look like 'wait maxed 7' (a hotbar key)")
        return Step("waitmax", number, low, slot=key)
    if word == "wait" and rest.startswith("for"):
        keys = tuple(re.split(r"[\s,]+", rest[3:].strip())) if rest[3:].strip() else ()
        if not keys or any(k not in SLOTS for k in keys):
            raise ValueError("should look like 'wait for 1 7' (hotbar keys)")
        return Step("waitfor", number, low, slots=keys)
    if word in ("wave", "wait"):
        m = re.fullmatch(_NUM + r"\s*s?", rest)
        if not m:
            raise ValueError(f"'{word}' needs a number")
        value = float(m.group(1))
        if word == "wave" and not (1 <= value <= 1000 and value == int(value)):
            raise ValueError("a wave number")
        if word == "wait" and not (0 < value <= 600):
            raise ValueError("0.1 to 600 seconds")
        return Step(word, number, low, number=value)
    if word == "key":
        if rest not in inp.SCAN_CODES:
            raise ValueError(f"unknown key '{rest}'")
        return Step("key", number, low, slot=rest)
    raise ValueError("unknown step (walk, units, place, ready, auto, wait for, wave, wait, key)")


def spot_candidates(step: Step, taken: list[tuple[float, float]], spacing: float = 0.016) -> list[tuple[float, float]]:
    """Places to try inside the step's oval, nearest the centre first, away
    from units already put there."""
    points = []
    n = 6
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            dx, dy = i / n, j / n
            if dx * dx + dy * dy <= 1.0001:
                points.append((dx * dx + dy * dy, step.x + dx * step.rx, step.y + dy * step.ry))
    points.sort()
    out = []
    for _, x, y in points:
        if all(abs(x - tx) >= spacing or abs(y - ty) >= spacing * 1.9 for tx, ty in taken):
            out.append((x, y))
    return out


# --- saved plans: one container (folder) per mode / map / act -----------------------
# plans/story/Hidden Village/Stage 1/{plan.txt, view.png, layout.json}, plans/caverns/Fire Cavern/...
# Nothing is shared between containers: one act's walk, pins and screenshot can't leak into another.
PLAN_FILE, VIEW_FILE, LAYOUT_FILE = "plan.txt", "view.png", "layout.json"

TEMPLATE = """\
# A new plan for this act. Pin units on the Placement page (it writes the steps), or write them here.
# units 1 Modoro, 7 Boulmi         (the names on the units' panels, per hotbar key)
# walk a 1, w 2                    (from the spawn; "Record walk" writes it)
"""


def container(settings) -> str:
    """The container of what's picked on the Main page: mode / map / act."""
    mode = getattr(settings, "mode", "story")
    if mode == "story":
        return f"story/{settings.story_map}/{settings.story_stage}"
    if mode == "caverns":
        return f"caverns/{settings.cavern}"
    if mode == "raid":
        return f"raid/{settings.raid_map}"
    return f"rifts/{settings.rift}"


def container_label(name: str) -> str:
    return " › ".join(part.title() if i == 0 else part for i, part in enumerate(name.split("/")))


def _safe(name: str) -> str:
    """A container name, made safe for folders ("story/Hidden Village/Stage 1")."""
    parts = [re.sub(r"[^\w\- ]+", "", part).strip() for part in str(name).replace("\\", "/").split("/")]
    parts = [p for p in parts if p]
    if not parts:
        raise ValueError("a plan needs a name")
    return "/".join(parts)


def plan_dir(name: str, folder: Path | None = None) -> Path:
    return (folder or PLANS_DIR) / _safe(name)


def plan_names(folder: Path | None = None) -> list[str]:
    """Every container that has a plan."""
    folder = folder or PLANS_DIR
    ensure_default(folder)
    return sorted((p.parent.relative_to(folder).as_posix() for p in folder.rglob(PLAN_FILE)), key=str.lower)


def ensure_default(folder: Path | None = None) -> None:
    """Move the old flat files (one plan for everything) into their container, and write the
    Hidden Village Stage 3 plan the first time."""
    folder = folder or PLANS_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for old in list(folder.glob("*.txt")):
            name = old.stem
            target = plan_dir(DEFAULT_PLAN_NAME if name == "Hidden Village" else f"story/{name}/Stage 1", folder)
            if (target / PLAN_FILE).exists():
                continue
            target.mkdir(parents=True, exist_ok=True)
            old.replace(target / PLAN_FILE)
            for suffix, new in ((".png", VIEW_FILE), (".layout.json", LAYOUT_FILE)):
                extra = folder / f"{name}{suffix}"
                if extra.exists():
                    extra.replace(target / new)
        if not any(folder.rglob(PLAN_FILE)):
            target = plan_dir(DEFAULT_PLAN_NAME, folder)
            target.mkdir(parents=True, exist_ok=True)
            (target / PLAN_FILE).write_text(DEFAULT_PLAN, encoding="utf-8")
    except OSError:
        pass


def load_plan(name: str, folder: Path | None = None) -> str:
    try:
        return (plan_dir(name, folder) / PLAN_FILE).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return DEFAULT_PLAN if name == DEFAULT_PLAN_NAME else TEMPLATE


def save_plan(name: str, text: str, folder: Path | None = None) -> str:
    """Save (after checking it parses). Returns the name used. Raises ValueError."""
    parse_plan(text)
    name = _safe(name)
    target = plan_dir(name, folder)
    target.mkdir(parents=True, exist_ok=True)
    (target / PLAN_FILE).write_text(text, encoding="utf-8")
    return name


def delete_plan(name: str, folder: Path | None = None) -> None:
    target = plan_dir(name, folder)
    for file in (PLAN_FILE, VIEW_FILE, LAYOUT_FILE):
        (target / file).unlink(missing_ok=True)


def copy_plan(source: str, target: str, folder: Path | None = None) -> None:
    """Copy one container's plan, view and pins into another (replacing what's there)."""
    import shutil
    src, dst = plan_dir(source, folder), plan_dir(target, folder)
    dst.mkdir(parents=True, exist_ok=True)
    for file in (PLAN_FILE, VIEW_FILE, LAYOUT_FILE):
        if (src / file).exists():
            shutil.copy2(src / file, dst / file)
        else:
            (dst / file).unlink(missing_ok=True)


def reference_path(name: str, folder: Path | None = None) -> Path:
    """The plan's view after the walk (see align.py)."""
    return plan_dir(name, folder) / VIEW_FILE
