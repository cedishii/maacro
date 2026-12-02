"""What Anime Crossover has to play (from the player's screenshots, 2026-12).

Story: 7 maps, each Stage 1-3 + Infinity, 4 difficulties. Elemental Caverns:
10 caverns. Raid: Double Dungeon. Rifts: Challenger and Artifact.
"""
from __future__ import annotations

from dataclasses import dataclass

STORY_MAPS = ("Hidden Village", "Marine Lobby", "Entertainment District", "Soul City",
              "Shibuya City", "Streets of Rome", "Flame City")
STORY_STAGES = ("Stage 1", "Stage 2", "Stage 3", "Infinity")
DIFFICULTIES = ("Normal", "Hard", "Extreme", "Nightmare")
CAVERNS = ("Fire Cavern", "Water Cavern", "Nature Cavern", "Wind Cavern", "Steel Cavern",
           "Dark Cavern", "Light Cavern", "Ice Cavern", "Lightning Cavern", "Spirit Cavern")
RAID_MAPS = ("Double Dungeon",)
RIFTS = ("Challenger Rift", "Artifact Rift")
JOIN = ("Select", "Matchmaking")          # the stage window's two start buttons
END_ACTIONS = ("Replay", "Next Level", "Back to Lobby")   # the end screen's buttons


@dataclass(frozen=True)
class Mode:
    key: str
    name: str
    ready: bool          # MAACRO can pick its stage in the stage window
    note: str


MODES = (
    Mode("story", "Story", True, "Picks the map, stage, difficulty and Select / Matchmaking "
         "in the Story window."),
    Mode("caverns", "Elemental Caverns", True, "Picks the cavern, difficulty and Select / "
         "Matchmaking in the Elemental Caverns window."),
    Mode("raid", "Raid", False, "Double Dungeon. Waiting for screenshots of the Raid window."),
    Mode("rifts", "Rifts", False, "Challenger Rift and Artifact Rift. Waiting for screenshots of "
         "the Rifts window."),
)
BY_KEY = {mode.key: mode for mode in MODES}
