"""Moving the old layout (one game, everything at the top) into the
Anime Adventures container, once.

Before games/ existed, MAACRO kept its settings, maps, recordings, runs and
logs next to main.py. They now live in games/anime_adventures/. On the first
start after the update they are moved there; settings, profiles, recordings
and maps are copied to old_layout_backup/<time>/ first (logs, runs and
screenshots are only moved: they're big and only history). moves.txt there
lists every move, so it can be undone by hand.

A file that's already in the container is never overwritten: the old copy
goes to the backup instead.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TARGET = REPO / "games" / "anime_adventures"
MARKER = ".migrated"
BACKUP_DIR = "old_layout_backup"

SETTINGS = ("config.json", "general_config.json", "infinite_config.json", "misty_config.json",
            "story_config.json", "challenge_config.json", "ic_config.json",
            "sky_portal_config.json", "mode.json", "webhook.json", "app_settings.json",
            "running.json")
COPIED_DIRS = ("profiles", "recordings", "maps")       # backed up, then moved
MOVED_DIRS = ("logs", "runs", "screens")              # moved only


def old_items(repo: Path = REPO) -> list[Path]:
    """What of the old layout is still at the top."""
    names = (*SETTINGS, *COPIED_DIRS, *MOVED_DIRS)
    return [repo / name for name in names if (repo / name).exists()]


def needed(repo: Path = REPO, target: Path | None = None) -> bool:
    target = target or repo / "games" / "anime_adventures"
    return not (target / MARKER).exists() and bool(old_items(repo))


def migrate(repo: Path = REPO, target: Path | None = None) -> list[str]:
    """Move the old layout into the container. Returns what was done (one
    line each); never raises for a single file that can't be moved."""
    target = target or repo / "games" / "anime_adventures"
    done: list[str] = []
    if (target / MARKER).exists():
        return done
    items = old_items(repo)
    backup = repo / BACKUP_DIR / time.strftime("%Y%m%d_%H%M%S")
    target.mkdir(parents=True, exist_ok=True)

    def copy(path: Path) -> None:
        dest = backup / path.relative_to(repo)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(path, dest)

    def move(path: Path, dest: Path) -> None:
        try:
            if dest.exists():
                # Keep what's already in the container; park the old copy.
                parked = backup / "not_moved" / path.relative_to(repo)
                parked.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(parked))
                done.append(f"kept {dest.relative_to(repo)}; old copy → {parked.relative_to(repo)}")
                return
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest))
            done.append(f"{path.relative_to(repo)} → {dest.relative_to(repo)}")
        except OSError as error:
            done.append(f"couldn't move {path.relative_to(repo)}: {error}")

    for path in items:
        try:
            if path.name in SETTINGS or path.name in COPIED_DIRS:
                copy(path)
        except OSError as error:
            done.append(f"couldn't back up {path.relative_to(repo)}: {error}")
            continue                    # no backup → leave it where it is
        dest = target / path.name
        if path.is_dir() and dest.exists():
            # Merge: file by file (e.g. maps/ already has the shipped maps).
            for file in sorted(p for p in path.rglob("*") if p.is_file()):
                move(file, dest / file.relative_to(path))
            if not any(p.is_file() for p in path.rglob("*")):
                shutil.rmtree(path, ignore_errors=True)       # only empty folders left
        else:
            move(path, dest)

    if backup.exists():
        (backup / "moves.txt").write_text("\n".join(done) + "\n", encoding="utf-8")
    try:
        (target / MARKER).write_text(time.strftime("%Y-%m-%d %H:%M:%S") + "\n", encoding="utf-8")
    except OSError:
        pass
    return done
