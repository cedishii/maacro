"""The game containers and which one was open last.

Each game lives in games/<key>/: its code in app/, its own settings, maps,
recordings, runs and logs in the folder itself. The window shows one game at
a time (the bar at the top switches).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GAMES_DIR = REPO / "games"
GAME_PATH = REPO / "game.json"          # {"game": "<key>"}: the one open last


@dataclass(frozen=True)
class Game:
    key: str        # folder name under games/
    name: str       # shown in the window
    view: str       # "module:Class" - the QWidget holding the game's pages

    @property
    def folder(self) -> Path:
        return GAMES_DIR / self.key

    @property
    def logs(self) -> Path:
        return self.folder / "logs"

    def build(self, parent=None):
        """The game's widget (its code is only loaded now)."""
        module, _, name = self.view.partition(":")
        return getattr(import_module(module), name)(parent)


GAMES: tuple[Game, ...] = (
    Game("anime_adventures", "Anime Adventures",
         "games.anime_adventures.app.ui.main_window:AnimeAdventuresView"),
    Game("anime_crossover", "Anime Crossover",
         "games.anime_crossover.app.view:AnimeCrossoverView"),
)
BY_KEY = {game.key: game for game in GAMES}
DEFAULT = GAMES[0]


def last_game(path: Path | None = None) -> Game:
    try:
        key = json.loads((path or GAME_PATH).read_text(encoding="utf-8")).get("game")
    except (OSError, ValueError, AttributeError):
        key = None
    return BY_KEY.get(key, DEFAULT)


def save_game(key: str, path: Path | None = None) -> None:
    if key not in BY_KEY:
        return
    try:
        (path or GAME_PATH).write_text(json.dumps({"game": key}), encoding="utf-8")
    except OSError:
        pass
