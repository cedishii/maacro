"""Anime Crossover's run history: games/anime_crossover/runs/runs.csv, one row per match
(time, result, the act, difficulty, how long, the drops, the end screen's picture)."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .rewards import from_text

RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"
FIELDS = ("time", "result", "act", "difficulty", "seconds", "drops", "screenshot")


@dataclass
class Run:
    time: datetime
    won: bool
    act: str
    difficulty: str
    seconds: int | None
    drops: list = field(default_factory=list)
    screenshot: str = ""


def record(won: bool, act: str, difficulty: str, seconds: int | None, drops: str, screenshot: str = "",
           folder: Path | None = None, when: datetime | None = None) -> None:
    folder = folder or RUNS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "runs.csv"
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if new:
            writer.writerow(FIELDS)
        writer.writerow([(when or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"), "win" if won else "loss",
                         act, difficulty, "" if seconds is None else int(seconds), drops, screenshot])


def load(folder: Path | None = None) -> list[Run]:
    path = (folder or RUNS_DIR) / "runs.csv"
    runs = []
    try:
        with open(path, newline="", encoding="utf-8") as file:
            for row in csv.DictReader(file):
                try:
                    runs.append(Run(datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S"), row["result"] == "win",
                                    row.get("act", ""), row.get("difficulty", ""),
                                    int(row["seconds"]) if (row.get("seconds") or "").isdigit() else None,
                                    from_text(row.get("drops", "")), row.get("screenshot", "")))
                except (KeyError, ValueError):
                    continue
    except OSError:
        pass
    return runs


@dataclass
class Totals:
    runs: int = 0
    wins: int = 0
    seconds: list = field(default_factory=list)
    drops: dict = field(default_factory=dict)        # item → total of the counts read
    times: dict = field(default_factory=dict)        # item → matches it dropped in
    unread: dict = field(default_factory=dict)       # item → matches its count couldn't be read

    @property
    def losses(self) -> int:
        return self.runs - self.wins

    @property
    def rate(self) -> float:
        return self.wins / self.runs if self.runs else 0.0

    @property
    def avg_seconds(self) -> int | None:
        return int(sum(self.seconds) / len(self.seconds)) if self.seconds else None

    def add(self, run: Run) -> None:
        self.runs += 1
        self.wins += run.won
        if run.seconds:
            self.seconds.append(run.seconds)
        for name, count in run.drops:
            self.times[name] = self.times.get(name, 0) + 1
            if count is None:                     # not read (or a unit card, which has no count)
                self.unread[name] = self.unread.get(name, 0) + 1
            else:
                self.drops[name] = self.drops.get(name, 0) + count


def totals(runs: list[Run], since: datetime | None = None) -> Totals:
    t = Totals()
    for run in runs:
        if since is None or run.time >= since:
            t.add(run)
    return t


def per_act(runs: list[Run]) -> dict[str, Totals]:
    out: dict[str, Totals] = {}
    for run in runs:
        out.setdefault(run.act or "?", Totals()).add(run)
    return out


def daily(runs: list[Run], days: int = 14, today: date | None = None) -> list[tuple[date, int, int]]:
    """(day, wins, losses) for the last `days` days (the AA Stats chart takes this)."""
    today = today or date.today()
    out = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        mine = [r for r in runs if r.time.date() == day]
        wins = sum(r.won for r in mine)
        out.append((day, wins, len(mine) - wins))
    return out


def hms(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"
