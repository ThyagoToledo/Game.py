from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("gamepy.domain.exploration")


class InteractVerb(StrEnum):
    """Supported player interaction prompts loaded from map contracts."""

    EXAMINE = "EXAMINE"
    COLLECT = "COLLECT"
    TALK = "TALK"
    ENTER = "ENTER"


@dataclass(frozen=True)
class RectBox:
    """Framework-independent axis-aligned bounding box (top-left origin)."""

    x: int
    y: int
    width: int
    height: int

    def intersects(self, other: RectBox) -> bool:
        return (
            self.x < other.x + other.width
            and self.x + self.width > other.x
            and self.y < other.y + other.height
            and self.y + self.height > other.y
        )


@dataclass
class Interactable:
    """Interactive world spot (prop, seal, herb node, NPC, or area portal)."""

    id: str
    x: float
    y: float
    radius: float
    verb: InteractVerb
    dialogue_id: str
    collectible: bool = False
    collected: bool = False
    target_area_id: str | None = None
    target_spawn_x: float | None = None
    target_spawn_y: float | None = None

    def is_in_range(self, px: float, py: float) -> bool:
        if self.collected:
            return False
        return math.hypot(px - self.x, py - self.y) <= self.radius


@dataclass
class ExplorationMap:
    """Grid-backed exploration area using top-left Pygame pixel coordinates."""

    area_id: str
    cols: int
    rows: int
    cell_size: int
    spawn_x: float
    spawn_y: float
    walls: tuple[RectBox, ...] = ()
    interactables: dict[str, Interactable] = field(default_factory=dict)

    @property
    def width(self) -> int:
        return self.cols * self.cell_size

    @property
    def height(self) -> int:
        return self.rows * self.cell_size

    def collides_with_walls(self, x: float, y: float, size: int) -> bool:
        probe = RectBox(int(round(x)), int(round(y)), size, size)
        return any(probe.intersects(wall) for wall in self.walls)

    def move_with_walls(
        self,
        x: float,
        y: float,
        dx: float,
        dy: float,
        entity_size: int,
    ) -> tuple[float, float]:
        max_x = float(max(0, self.width - entity_size))
        max_y = float(max(0, self.height - entity_size))

        cand_x = max(0.0, min(max_x, x + dx))
        if not self.collides_with_walls(cand_x, y, entity_size):
            x = cand_x

        cand_y = max(0.0, min(max_y, y + dy))
        if not self.collides_with_walls(x, cand_y, entity_size):
            y = cand_y

        return x, y

    def nearest_interactable(self, px: float, py: float) -> Interactable | None:
        in_range = [item for item in self.interactables.values() if item.is_in_range(px, py)]
        if not in_range:
            return None
        return min(in_range, key=lambda item: math.hypot(px - item.x, py - item.y))


@dataclass
class ExplorationWorld:
    """Multi-area world graph parsed from cave-seal-map.json."""

    start_area: str
    areas: dict[str, ExplorationMap]

    def get_area(self, area_id: str) -> ExplorationMap:
        if area_id not in self.areas:
            raise KeyError(f"Unknown exploration area: {area_id}")
        return self.areas[area_id]


def _parse_interactable(raw: dict[str, Any]) -> Interactable:
    verb_raw = str(raw.get("verb", InteractVerb.EXAMINE.value)).upper()
    try:
        verb = InteractVerb(verb_raw)
    except ValueError:
        LOGGER.warning(
            "Unknown interactable verb %r for %r; falling back to EXAMINE.",
            verb_raw,
            raw.get("id"),
        )
        verb = InteractVerb.EXAMINE

    target_area = raw.get("targetAreaId")
    tx = raw.get("targetSpawnX")
    ty = raw.get("targetSpawnY")
    return Interactable(
        id=str(raw["id"]),
        x=float(raw["x"]),
        y=float(raw["y"]),
        radius=float(raw.get("radius", 28)),
        verb=verb,
        dialogue_id=str(raw.get("dialogueId", "")),
        collectible=bool(raw.get("collectible", False)),
        target_area_id=str(target_area) if isinstance(target_area, str) and target_area else None,
        target_spawn_x=_opt_float(tx),
        target_spawn_y=_opt_float(ty),
    )


def _opt_float(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return None


def load_cave_seal_world(map_path: Path) -> ExplorationWorld:
    """Parse cave-seal-map.json into pure Python ExplorationMap instances."""
    raw = json.loads(map_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("areas"), list):
        raise ValueError(f"Invalid exploration map contract at {map_path}")

    areas: dict[str, ExplorationMap] = {}
    for entry in raw["areas"]:
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid area entry in {map_path}")
        area_id = str(entry["id"])
        cell = int(entry["cellSize"])
        walls = tuple(
            RectBox(
                x=int(w["col0"]) * cell,
                y=int(w["row0"]) * cell,
                width=(int(w["col1"]) - int(w["col0"]) + 1) * cell,
                height=(int(w["row1"]) - int(w["row0"]) + 1) * cell,
            )
            for w in entry.get("walls", [])
        )
        interactables = {
            item.id: item
            for item in (_parse_interactable(obj) for obj in entry.get("interactables", []))
        }
        areas[area_id] = ExplorationMap(
            area_id=area_id,
            cols=int(entry["cols"]),
            rows=int(entry["rows"]),
            cell_size=cell,
            spawn_x=float(entry["spawnX"]),
            spawn_y=float(entry["spawnY"]),
            walls=walls,
            interactables=interactables,
        )

    start_area = str(raw.get("startArea", "cave_awakening"))
    if start_area not in areas:
        raise ValueError(f"Start area '{start_area}' missing from {map_path}")
    return ExplorationWorld(start_area=start_area, areas=areas)
