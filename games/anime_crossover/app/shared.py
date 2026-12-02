"""Game-neutral helpers Anime Crossover borrows: finding and capturing the
Roblox window, clicks / keys / wheel, and Windows text recognition.

They still live in the Anime Adventures code (whose files stay as they are);
importing them only through here keeps that one place to change if they
move to maacro/ later.
"""
from games.anime_adventures.app.capture import capture_window, find_roblox_window, window_state  # noqa: F401
from games.anime_adventures.app.control import input as inp  # noqa: F401
from games.anime_adventures.app.vision.ocr import OcrLine, OcrReader, OcrWord  # noqa: F401
from games.anime_adventures.app.vision.screens import _norm as norm, fuzzy_in  # noqa: F401
from games.anime_adventures.app.lobby_start import parse_steps as parse_walk  # noqa: F401,E402
from games.anime_adventures.app.walk_record import WalkRecorder  # noqa: F401,E402
from games.anime_adventures.app.app_settings import AppSettings, hotkey_vk  # noqa: F401,E402
