"""Anime Crossover settings: games/anime_crossover/settings.json."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .catalogue import BY_KEY, CAVERNS, DIFFICULTIES, END_ACTIONS, JOIN, RAID_MAPS, RIFTS, STORY_MAPS, STORY_STAGES

SETTINGS_PATH = Path(__file__).resolve().parents[1] / "settings.json"


@dataclass
class CrossoverSettings:
    mode: str = "story"
    story_map: str = STORY_MAPS[0]
    story_stage: str = STORY_STAGES[0]
    difficulty: str = DIFFICULTIES[0]
    cavern: str = CAVERNS[0]
    cavern_difficulty: str = DIFFICULTIES[0]
    raid_map: str = RAID_MAPS[0]
    rift: str = RIFTS[0]
    join: str = JOIN[0]
    end_action: str = END_ACTIONS[0]
    plan: str = "Hidden Village"      # plans/<name>.txt
    stop_on_switch: bool = True       # stop as soon as another window comes in front of Roblox

    def clean(self) -> "CrossoverSettings":
        """Unknown values (an edited file, a renamed map) fall back to the defaults."""
        default = CrossoverSettings()
        allowed = {"mode": BY_KEY, "story_map": STORY_MAPS, "story_stage": STORY_STAGES,
                   "difficulty": DIFFICULTIES, "cavern": CAVERNS, "cavern_difficulty": DIFFICULTIES,
                   "raid_map": RAID_MAPS, "rift": RIFTS, "join": JOIN,
                   "end_action": END_ACTIONS}
        for name, values in allowed.items():
            if getattr(self, name) not in values:
                setattr(self, name, getattr(default, name))
        return self

    @classmethod
    def load(cls, path: Path | None = None) -> "CrossoverSettings":
        try:
            data = json.loads((path or SETTINGS_PATH).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        names = {f.name for f in fields(cls)}
        if not isinstance(data, dict):
            return cls()
        kinds = {f.name: type(getattr(cls(), f.name)) for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names and isinstance(v, kinds[k])}).clean()

    def save(self, path: Path | None = None) -> None:
        (path or SETTINGS_PATH).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
