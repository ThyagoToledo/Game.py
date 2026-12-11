from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from src.domain.campaign import DEFAULT_OBJECTIVES, ArcStage
from src.domain.town import DEFAULT_TOWN_RESOURCES

CURRENT_SCHEMA_VERSION = 3
MAX_WORLD_COORD = 100_000.0


class SaveCorruptedError(ValueError):
    """Raised when a save payload cannot be parsed or safely migrated."""


def migrate_save_payload(raw: Any) -> dict[str, Any]:
    """Migrate a V1/V2/V3 save payload sequentially into the canonical V3 structure."""
    if not isinstance(raw, dict):
        raise SaveCorruptedError("Save payload must be a JSON object.")

    version = _detect_schema_version(raw)
    try:
        data = deepcopy(raw)
    except RecursionError as exc:
        raise SaveCorruptedError("Save payload exceeds maximum nesting depth.") from exc

    if version == 1:
        data = _migrate_v1_to_v2(data)
        version = 2
    if version == 2:
        data = _migrate_v2_to_v3(data)
        version = 3
    if version != CURRENT_SCHEMA_VERSION:
        raise SaveCorruptedError(f"Unsupported save schema version: {version}")
    return _normalize_v3(data)


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, int | float) and not isinstance(val, bool) and math.isfinite(val)


def _is_nonneg_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def _is_str_list(val: Any) -> bool:
    return isinstance(val, list) and all(isinstance(item, str) for item in val)


def _detect_schema_version(raw: dict[str, Any]) -> int:
    ver = raw.get("schemaVersion")
    if ver is None:
        return 1
    if isinstance(ver, bool) or not isinstance(ver, int):
        raise SaveCorruptedError(f"Invalid schemaVersion type: {type(ver).__name__}")
    if ver < 1 or ver > CURRENT_SCHEMA_VERSION:
        raise SaveCorruptedError(f"Unsupported save schemaVersion: {ver}")
    return ver


def _migrate_v1_to_v2(v1: dict[str, Any]) -> dict[str, Any]:
    """V1 (minimal probe or early pos/visits) -> V2 (adds inventory and story flags)."""
    x = v1.get("x", 176)
    y = v1.get("y", 176)
    visits = v1.get("visits", 1)
    if not _is_finite_number(x) or abs(x) > MAX_WORLD_COORD:
        raise SaveCorruptedError("Invalid V1 x coordinate.")
    if not _is_finite_number(y) or abs(y) > MAX_WORLD_COORD:
        raise SaveCorruptedError("Invalid V1 y coordinate.")
    if not _is_nonneg_int(visits):
        raise SaveCorruptedError("Invalid V1 visits counter.")

    area_id = v1.get("area_id", "cave_awakening")
    if not isinstance(area_id, str) or not area_id.strip():
        raise SaveCorruptedError("Invalid V1 area_id.")
    slot_label = v1.get("slotLabel", "Caverna do Selo")
    if not isinstance(slot_label, str):
        raise SaveCorruptedError("Invalid V1 slotLabel.")
    flags = v1.get("flags", [])
    if not _is_str_list(flags):
        raise SaveCorruptedError("Invalid V1 flags list.")

    return {
        "schemaVersion": 2,
        "slotLabel": slot_label or "Caverna do Selo",
        "visits": int(visits),
        "position": {"area_id": area_id, "x": int(round(x)), "y": int(round(y))},
        "inventory": {
            "items": {},
            "absorbed_skills": [],
            "magicules": 30,
            "max_magicules": 100,
            "potions": 0,
        },
        "flags": list(flags),
    }


def _migrate_v2_to_v3(v2: dict[str, Any]) -> dict[str, Any]:
    """V2 -> V3 (adds canonical campaign, town, and telemetry stats blocks)."""
    pos = v2.get("position")
    if not isinstance(pos, dict):
        raise SaveCorruptedError("V2 save missing position dictionary.")
    _validate_position(pos)

    flags = v2.get("flags", [])
    if not _is_str_list(flags):
        raise SaveCorruptedError("V2 save contains invalid flags.")
    _validate_inventory(v2.get("inventory"))

    out = deepcopy(v2)
    out.pop("flags", None)
    out["schemaVersion"] = 3
    out.setdefault(
        "campaign",
        {
            "arc": ArcStage.AWAKENING.value,
            "area_id": pos["area_id"],
            "flags": list(flags),
            "quests": {
                "active_objective": DEFAULT_OBJECTIVES[ArcStage.AWAKENING],
                "completed_quests": [],
            },
            "checkpoints_reached": [],
            "play_seconds": 0.0,
        },
    )
    out.setdefault(
        "town",
        {
            "resources": dict(DEFAULT_TOWN_RESOURCES),
            "active_project_id": None,
            "active_benefits": [],
            "milestones": [],
            "projects": {},
            "expeditions": [],
        },
    )
    out.setdefault("stats", {"battles_won": 0, "skills_absorbed": 0})
    return out


def _validate_position(pos: Any) -> None:
    if not isinstance(pos, dict):
        raise SaveCorruptedError("Save missing position dictionary.")
    area_id = pos.get("area_id")
    if not isinstance(area_id, str) or not area_id.strip():
        raise SaveCorruptedError("Save position missing valid area_id.")
    x, y = pos.get("x"), pos.get("y")
    if not _is_finite_number(x) or abs(x) > MAX_WORLD_COORD:
        raise SaveCorruptedError("Save position has invalid x coordinate.")
    if not _is_finite_number(y) or abs(y) > MAX_WORLD_COORD:
        raise SaveCorruptedError("Save position has invalid y coordinate.")


def _validate_inventory(inv: Any) -> None:
    if not isinstance(inv, dict):
        raise SaveCorruptedError("Save missing inventory dictionary.")
    items = inv.get("items")
    if not isinstance(items, dict) or not all(
        isinstance(k, str) and _is_nonneg_int(v) and v > 0 for k, v in items.items()
    ):
        raise SaveCorruptedError("Save inventory has invalid items map.")
    if not _is_str_list(inv.get("absorbed_skills")):
        raise SaveCorruptedError("Save inventory has invalid absorbed_skills.")
    if not _is_nonneg_int(inv.get("magicules")):
        raise SaveCorruptedError("Save inventory has invalid magicules.")
    max_mag = inv.get("max_magicules")
    if not _is_nonneg_int(max_mag) or max_mag == 0:
        raise SaveCorruptedError("Save inventory has invalid max_magicules.")
    if not _is_nonneg_int(inv.get("potions")):
        raise SaveCorruptedError("Save inventory has invalid potions.")


def _validate_campaign(camp: Any) -> None:
    if not isinstance(camp, dict):
        raise SaveCorruptedError("Save missing campaign dictionary.")
    arc = camp.get("arc")
    if not isinstance(arc, str) or arc not in {stage.value for stage in ArcStage}:
        raise SaveCorruptedError("Save campaign has invalid arc.")
    if not isinstance(camp.get("area_id"), str) or not camp["area_id"].strip():
        raise SaveCorruptedError("Save campaign has invalid area_id.")
    if not _is_str_list(camp.get("flags")) or not _is_str_list(camp.get("checkpoints_reached")):
        raise SaveCorruptedError("Save campaign has invalid flags/checkpoints.")
    quests = camp.get("quests")
    if (
        not isinstance(quests, dict)
        or not isinstance(quests.get("active_objective"), str)
        or not _is_str_list(quests.get("completed_quests"))
    ):
        raise SaveCorruptedError("Save campaign has invalid quests.")
    play_sec = camp.get("play_seconds")
    if not _is_finite_number(play_sec) or play_sec < 0:
        raise SaveCorruptedError("Save campaign has invalid play_seconds.")


def _validate_town(town: Any) -> None:
    if not isinstance(town, dict):
        raise SaveCorruptedError("Save missing town dictionary.")
    resources = town.get("resources")
    if not isinstance(resources, dict) or not all(
        isinstance(k, str) and _is_nonneg_int(v) for k, v in resources.items()
    ):
        raise SaveCorruptedError("Save town has invalid resources.")
    active = town.get("active_project_id")
    if active is not None and not isinstance(active, str):
        raise SaveCorruptedError("Save town has invalid active_project_id.")
    if not _is_str_list(town.get("active_benefits")) or not _is_str_list(town.get("milestones")):
        raise SaveCorruptedError("Save town has invalid benefits/milestones.")
    if not isinstance(town.get("projects"), dict) or not isinstance(town.get("expeditions"), list):
        raise SaveCorruptedError("Save town has invalid projects/expeditions.")


def _normalize_v3(v3: dict[str, Any]) -> dict[str, Any]:
    visits = v3.get("visits", 0)
    if not _is_nonneg_int(visits):
        raise SaveCorruptedError("Save has invalid visits counter.")
    _validate_position(v3.get("position"))
    _validate_inventory(v3.get("inventory"))
    _validate_campaign(v3.get("campaign"))
    _validate_town(v3.get("town"))
    stats = v3.get("stats")
    if stats is not None and not isinstance(stats, dict):
        raise SaveCorruptedError("Save stats must be a dictionary.")
    v3["schemaVersion"] = CURRENT_SCHEMA_VERSION
    return v3
