from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import pygame

from src.config import DATA_DIR, SAVES_DIR, write_json_atomic

LOGGER = logging.getLogger("gamepy.cave_probe_data")

PLAYER_SIZE = 32
PROBE_SAVE_PATH = SAVES_DIR / "probe_save.json"


@dataclass(frozen=True)
class AreaMapLayout:
    """Collision and spawn contract loaded from cave-seal-map.json."""

    width: int
    height: int
    spawn: tuple[int, int]
    walls: tuple[pygame.Rect, ...]


@dataclass
class ProbeSaveState:
    """Persistent save state verified across reloads via IndexedDB on web."""

    visits: int
    x: int
    y: int

    def to_dict(self) -> dict[str, int]:
        return {"visits": self.visits, "x": self.x, "y": self.y}


def _parse_wall_rect(wall_entry: dict[str, int], cell: int) -> pygame.Rect:
    return pygame.Rect(
        int(wall_entry["col0"]) * cell,
        int(wall_entry["row0"]) * cell,
        (int(wall_entry["col1"]) - int(wall_entry["col0"]) + 1) * cell,
        (int(wall_entry["row1"]) - int(wall_entry["row0"]) + 1) * cell,
    )


def load_cave_awakening(data_dir: Path | None = None) -> AreaMapLayout:
    """Load cave_awakening dimensions, spawn coordinates, and wall colliders."""
    resolved_dir = data_dir or DATA_DIR
    map_path = resolved_dir / "cave-seal-map.json"
    if not map_path.is_file():
        raise FileNotFoundError(
            f"Map file not found: {map_path}. Run tools/sync_assets.py before launching."
        )

    payload = json.loads(map_path.read_text(encoding="utf-8"))
    for area in payload.get("areas", []):
        if area.get("id") != "cave_awakening":
            continue
        cell = int(area["cellSize"])
        walls = tuple(_parse_wall_rect(entry, cell) for entry in area.get("walls", []))
        return AreaMapLayout(
            width=int(area["cols"]) * cell,
            height=int(area["rows"]) * cell,
            spawn=(int(area["spawnX"]), int(area["spawnY"])),
            walls=walls,
        )
    raise ValueError(f"Area 'cave_awakening' missing from {map_path}.")


def _strict_int(value: object, fallback: int) -> int:
    # Reject booleans explicitly because bool subclasses int in Python.
    if isinstance(value, bool):
        raise TypeError("Boolean value is not valid where integer is expected.")
    if value is None:
        return fallback
    if not isinstance(value, (int, float, str)):
        raise TypeError(f"Unsupported integer field type: {type(value).__name__}")
    return int(value)


def load_probe_save(
    default_spawn: tuple[int, int],
    save_path: Path | None = None,
) -> ProbeSaveState:
    """Load save JSON, falling back to spawn if absent or corrupted."""
    resolved = save_path or PROBE_SAVE_PATH
    if not resolved.is_file():
        return ProbeSaveState(visits=0, x=default_spawn[0], y=default_spawn[1])
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise TypeError("Save JSON root must be an object.")
        return ProbeSaveState(
            visits=_strict_int(raw.get("visits"), 0),
            x=_strict_int(raw.get("x"), default_spawn[0]),
            y=_strict_int(raw.get("y"), default_spawn[1]),
        )
    except (OSError, ValueError, TypeError) as exc:
        LOGGER.warning("Corrupted or unreadable save at %s (%s); resetting.", resolved, exc)
        return ProbeSaveState(visits=0, x=default_spawn[0], y=default_spawn[1])


def write_probe_save(state: ProbeSaveState, save_path: Path | None = None) -> None:
    """Atomically write save JSON and sync browser IndexedDB when running on Pygbag."""
    resolved = save_path or PROBE_SAVE_PATH
    write_json_atomic(resolved, state.to_dict())


def move_with_walls(
    x: float,
    y: float,
    dx: float,
    dy: float,
    layout: AreaMapLayout,
) -> tuple[float, float]:
    """Resolve axis-separated AABB movement against map bounds and wall colliders."""
    rect = pygame.Rect(int(round(x)), int(round(y)), PLAYER_SIZE, PLAYER_SIZE)
    if dx != 0.0:
        next_x = max(0.0, min(float(layout.width - PLAYER_SIZE), x + dx))
        candidate = pygame.Rect(int(round(next_x)), rect.y, PLAYER_SIZE, PLAYER_SIZE)
        if not any(candidate.colliderect(wall_rect) for wall_rect in layout.walls):
            x = next_x
            rect.x = int(round(x))
    if dy != 0.0:
        next_y = max(0.0, min(float(layout.height - PLAYER_SIZE), y + dy))
        candidate = pygame.Rect(rect.x, int(round(next_y)), PLAYER_SIZE, PLAYER_SIZE)
        if not any(candidate.colliderect(wall_rect) for wall_rect in layout.walls):
            y = next_y
    return x, y
