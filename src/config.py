from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import pygame

LOGGER = logging.getLogger("gamepy.config")

VIRTUAL_WIDTH = 960
VIRTUAL_HEIGHT = 540
DESKTOP_WINDOW_SIZE = (1280, 720)
TARGET_FPS = 60

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
DATA_DIR = BASE_DIR / "data"
SAVES_DIR = BASE_DIR / "saves"
SETTINGS_PATH = SAVES_DIR / "settings.json"
FONT_REL_PATH = "assets/fonts/freesansbold.ttf"

MOVE_UP_KEYS = (pygame.K_UP, pygame.K_w)
MOVE_DOWN_KEYS = (pygame.K_DOWN, pygame.K_s)
MOVE_LEFT_KEYS = (pygame.K_LEFT, pygame.K_a)
MOVE_RIGHT_KEYS = (pygame.K_RIGHT, pygame.K_d)
CONFIRM_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE, pygame.K_e)
INTERACT_KEYS = (pygame.K_SPACE, pygame.K_e)
CANCEL_KEYS = (pygame.K_ESCAPE, pygame.K_BACKSPACE)
PAUSE_KEYS = (pygame.K_ESCAPE, pygame.K_p)
FULLSCREEN_KEY = pygame.K_F11


class TimingMode(StrEnum):
    """Reaction window difficulty presets matching battle-dire-wolf-leader.json."""

    STRATEGIC = "strategic"
    WIDE = "wide"
    STORY = "story"

    @property
    def display_label(self) -> str:
        labels = {
            TimingMode.STRATEGIC: "Normal",
            TimingMode.WIDE: "Amplo",
            TimingMode.STORY: "Historia",
        }
        return labels[self]

    def next_mode(self) -> TimingMode:
        order = (TimingMode.STRATEGIC, TimingMode.WIDE, TimingMode.STORY)
        idx = order.index(self)
        return order[(idx + 1) % len(order)]


@dataclass
class GameSettings:
    """User preferences persisted in saves/settings.json."""

    music_volume: float = 0.65
    sfx_volume: float = 0.75
    fullscreen: bool = False
    timing_mode: TimingMode = TimingMode.STRATEGIC

    def normalized(self) -> GameSettings:
        return GameSettings(
            music_volume=max(0.0, min(1.0, float(self.music_volume))),
            sfx_volume=max(0.0, min(1.0, float(self.sfx_volume))),
            fullscreen=bool(self.fullscreen),
            timing_mode=TimingMode(self.timing_mode),
        )


def sync_web_saves_dir(saves_dir: Path | None = None) -> None:
    """Sync volatile Emscripten MEMFS saves to IndexedDB via tools/pygbag_default.tmpl bridge."""
    if sys.platform != "emscripten":
        return
    target = saves_dir or SAVES_DIR
    try:
        import platform

        platform.window.tensuraIdbSync(target.as_posix())
        platform.window.tensuraRequestPersist()
    except (AttributeError, ImportError, RuntimeError) as exc:
        LOGGER.warning("IndexedDB sync callback unavailable: %s", exc)


def write_json_atomic(target_path: Path, payload: dict[str, Any]) -> None:
    """Write JSON atomically via temp file + os.replace, cleaning temp file on error."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".tmp.json")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    sync_web_saves_dir(target_path.parent)


def load_settings(settings_path: Path | None = None) -> GameSettings:
    """Load persisted settings, falling back to defaults if absent or invalid."""
    resolved = settings_path or SETTINGS_PATH
    if not resolved.is_file():
        return GameSettings()
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise TypeError("Settings JSON root must be an object.")
        music = raw.get("music_volume", 0.65)
        sfx = raw.get("sfx_volume", 0.75)
        if isinstance(music, bool) or isinstance(sfx, bool):
            raise TypeError("Volume values cannot be booleans.")
        return GameSettings(
            music_volume=float(music),
            sfx_volume=float(sfx),
            fullscreen=bool(raw.get("fullscreen", False)),
            timing_mode=TimingMode(raw.get("timing_mode", TimingMode.STRATEGIC.value)),
        ).normalized()
    except (OSError, ValueError, TypeError) as exc:
        LOGGER.warning("Invalid settings file at %s (%s); using defaults.", resolved, exc)
        return GameSettings()


def save_settings(settings: GameSettings, settings_path: Path | None = None) -> None:
    """Persist settings atomically via temp file + os.replace."""
    resolved = settings_path or SETTINGS_PATH
    clean = settings.normalized()
    payload = asdict(clean)
    payload["timing_mode"] = clean.timing_mode.value
    write_json_atomic(resolved, payload)
