# MAACRO

[![Latest release](https://img.shields.io/github/v/release/cedishii/maacro)](https://github.com/cedishii/maacro/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A free, open-source macro for **Anime Adventures** (Roblox) on Windows. It watches the
Roblox window, plays for you — placing and upgrading units, picking cards, moving on to
the next match — recovers by itself when something gets stuck, and posts results and
drops to Discord.

## Download

1. Install **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/)
   (tick *Add python.exe to PATH*).
2. Download **`MAACRO-v*.zip`** from the
   [latest release](https://github.com/cedishii/maacro/releases/latest) and extract it.
3. Double-click **`run.bat`**. The first time it installs what it needs (a few minutes),
   then MAACRO opens.

Keep Roblox open (behind other windows is fine, not minimized). Press **F1** to start,
**F3** to stop.

Or by hand:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Features

- Modes for **Story** (through the acts, or farm one), **Infinite** (Replay after each run),
  **Challenge**, **any other stage** (legend, raids, portals), **Summer Event**,
  **Infinity Castle** and **Sky Portal**.
- Places and upgrades units by your per-unit settings, using circled placement zones per
  map (and walks to a better spot first on some maps).
- Picks cards (Star Golem first, buffs over debuffs, the mildest debuff when all are red,
  never enemy regen).
- Recovers on its own: retries, other ways past a stuck screen, Reconnect after a
  disconnect, restarts its own parts if one stops — and alerts you if it truly can't.
- **Session goals:** stop by itself after N runs, after so long, or after too many losses
  in a row — then a Discord summary, and optionally close Roblox.
- **Auto-rejoin:** opens Roblox again on your private server link (or a public server)
  when it closes, crashes or stays disconnected.
- **Stats page:** every run ever recorded — totals, today, streaks, runs per hour, insights
  (best map per hour, card styles compared, where the losses are), a 14-day chart, and results
  per map, per stage kind and per day (misread map names are matched up).
- **Time to goal:** how long until the session goal at this session's pace.
- **Overnight:** keeps the PC awake, carries on after a crash or a Windows restart, opens with
  Windows, starts at a clock time, and restarts Roblox every few hours between matches.
- **Loss replays:** a short video of the minutes before each defeat (`!replay` on Discord).
- **Your own play:** record how you play a map once (Record button, or say yes when a new map
  is loading) and MAACRO plays that map the same way, in step with the waves.
- **Profiles and share codes:** keep a setup per stage or team, switch in one click, and
  share a setup as one line of text (`MAACRO1:…`).
- **Per-unit plans:** upgrade a unit only up to N, place or upgrade it only from wave N.
- **Setup check:** finds window, screen-reading and unit-setup problems before they cost runs.
- **Profiles by map:** a profile named after a map is used by itself on that map.
- **Discord remote control:** `!status`, `!stats`, `!ss`, `!start`, `!stop`, `!rejoin`,
  `!mode story`, `!goal 50`, `!replay` from your phone, through a Discord bot of your own.
- **Actions:** click text, press or hold keys on any screen (Any Stage) — e.g. walk a lobby
  route and press Play.
- Changeable start/stop hotkeys (F1/F3 by default).
- Discord updates: run results, drops with pictures, stuck and rejoin alerts.

## Modes

Pick the mode on the Main page (stop the macro to switch). Each mode has its own
controller and its own settings tab on the Configs page; only one runs at a time.

- **Summer Event** — the original macro: lobby → ring → matchmaking → match → back to the lobby.
- **Story** — start the first act; a win → Next Stage, a defeat → Retry, or farm one act. After
  the last act it replays it or stops.
- **Infinite** — plays each run until the defeat that ends it, then Replay; logs the wave reached.
- **Challenge** — plays the challenge, then Replay if offered, otherwise Return to lobby.

Story, Infinite and Challenge can also **start from the lobby by itself** (their Configs tab):
Areas → Play Area / Challenges → walk into a door → (map → act / Infinite → difficulty →
Select) → play. **Record** the walk once by walking it yourself (camera turns included); a
failed step saves what MAACRO saw in `games/anime_adventures/logs/lobby/`. A walk is steps separated by commas, timed
to the millisecond:

| Step | Does |
|---|---|
| `w+d 2` | hold W and D for 2 s |
| `w until select world 6` | hold W until that text shows (at most 6 s) |
| `turn 240` / `turn -150` | turn the camera right / left (mouse counts, right button held) |
| `wait 0.5` | pause |
- **Any Stage** — for everything else (legend stages, raids, portals, someone else's lobby). Start a stage yourself; MAACRO places, upgrades and waits. Set
  *After the match* on its Configs tab to **Replay** (farm the stage) or **Next Stage**
  (go on through the acts), and it keeps going by itself. It never clicks Play or Return
  to lobby; the Actions page can add those.
- **Infinity Castle** (Infinity Mansion) — start it inside the castle. It plays a room, then
  presses Next Room (or Retry after a defeat), forever, until you stop it. No lobby,
  matchmaking or captcha. Damage units (ticked on their unit card) go in the circled path
  zones of `games/anime_adventures/maps/infinity_mansion/`; the other units are kept out of them.

All modes recover by themselves when a screen gets stuck (retries, then other ways
to get past it, then a beep after 10 minutes) and click Reconnect after a disconnect.

## Layout

MAACRO holds one container per game. The bar at the top of the window picks the game.

- `main.py`, `maacro/` — the shared shell: the window and game bar (`maacro/ui/window.py`), theme,
  updates, and moving the old one-game layout into its container (`maacro/migrate.py`)
- `games/registry.py` — the list of games
- `games/anime_adventures/` — **Anime Adventures**: code in `app/`, and next to it its settings
  (`config.json`, `misty_config.json`, …), `maps/`, `recordings/`, `profiles/`, `runs/` and `logs/`
- `games/anime_crossover/` — **Anime Crossover** (new, nothing to play yet)

Inside `games/anime_adventures/`:

- `app/capture.py` — finds the Roblox window and captures it
- `app/vision/ocr.py` — reads text off the screen (Windows built-in text recognition)
- `app/vision/screens.py` — decides which game screen is showing
- `app/game_state.py` — steadies detection, counts each win/loss once
- `app/detector.py` — background thread tying capture + detection together
- `app/stats.py` — wins, losses, win rate, session time
- `app/history.py` — all-time results from `runs/runs.csv` (Stats page), map-name matching
- `app/goals.py`, `app/app_settings.py` — session goals and app-wide settings
- `app/relaunch.py` — server links and auto-rejoin
- `app/profiles.py` — saved setups and share codes; `app/auto_profile.py` — picked by map
- `app/remote.py` — Discord remote control (bot commands)
- `app/lobby_start.py` — starting a stage from the lobby; `app/walk_record.py` — recording the walk
- `app/play_record.py` — recording your play per map and playing it back;
  `app/raw_input.py` — reading the real keyboard and mouse (read only)
- `app/night_guard.py` — overnight: keep awake, resume, start with Windows, fresh Roblox;
  `app/loss_replay.py` — loss replay videos
- `app/unit_plan.py` — per-unit upgrade limits and wave timing; `app/setup_check.py` — setup check
- `app/macro.py` — the Summer Event controller (run loop, placing, upgrading, cards)
- `app/infinity_castle/` — the Infinity Castle controller, settings and map zones
- `app/modes.py` — the list of modes (controller + settings per mode)
- `app/ui/` — the Anime Adventures pages
- `FLOW.md` (in `games/anime_adventures/`) — how one run works, step by step

## Progress

1. [x] App shell: live view, overview, process log
2. [x] Detect screens (lobby, win, loss…) and count results automatically
3. [x] Run loop: Play → walk to ring → Find Match → (captcha: player) → vote Yes → Next → Return to lobby
   - F1 = start, F3 = stop (changeable in Settings). Uses the real mouse/keyboard while running.
4. [x] In the match: place units (order on the Configs page), upgrade to Max via the unit manager, pick cards
   - Numbers (card votes, yen) go through `games/anime_adventures/app/vision/numbers.py` (`NumberReader`); providers are
     registered in `PROVIDERS`, so another reader can be added later. The verification screen is
     read only by the optional captcha helper (`screen-number-typer`).
5. [x] Drop tracking, Discord updates, settings
6. [x] Modes: Summer Event and Infinity Castle; per-unit settings; self-recovery
7. [x] General AA: Any Stage with Replay / Next Stage, session goals, auto-rejoin, Stats page,
   profiles and share codes, hotkeys

## License and credits

MIT — see [LICENSE](LICENSE). You're free to copy, change and share MAACRO; keep the
license file. Libraries used and thanks: [CREDITS.md](CREDITS.md). Want to improve it or
add maps/modes? See [CONTRIBUTING.md](CONTRIBUTING.md). What changed: [CHANGELOG.md](CHANGELOG.md).

MAACRO is fan-made and not affiliated with Roblox or Anime Adventures. Using macros may go
against a game's rules — use it at your own risk.
