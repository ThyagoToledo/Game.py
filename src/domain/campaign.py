from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

LOGGER = logging.getLogger("gamepy.domain.campaign")


class ArcStage(StrEnum):
    """Canonical narrative progression arcs across TensuraGame."""

    AWAKENING = "arc1_awakening"
    CAVE_SEAL = "arc2_cave_seal"
    JURA_FOREST = "arc3_jura_forest"
    GOBLIN_VILLAGE = "arc4_goblin_village"
    DIRE_WOLF_DUEL = "arc5_dire_wolf_duel"
    TEMPEST_COUNCIL = "arc6_tempest_council"
    DWARGON = "arc6_dwargon"


ARC_ORDER: tuple[ArcStage, ...] = tuple(ArcStage)

ARC_PREREQUISITES: dict[ArcStage, tuple[str, ...]] = {
    ArcStage.AWAKENING: (),
    ArcStage.CAVE_SEAL: ("awakening_complete",),
    ArcStage.JURA_FOREST: ("veldora_absorbed",),
    ArcStage.GOBLIN_VILLAGE: ("goblin_first_contact",),
    ArcStage.DIRE_WOLF_DUEL: ("village_defense_ready",),
    ArcStage.TEMPEST_COUNCIL: ("ranga_named",),
    ArcStage.DWARGON: ("council_priority_chosen",),
}

DEFAULT_OBJECTIVES: dict[ArcStage, str] = {
    ArcStage.AWAKENING: "Estabilizar o corpo de slime e seguir os cristais da caverna.",
    ArcStage.CAVE_SEAL: "Explorar a galeria e encontrar Veldora junto ao selo.",
    ArcStage.JURA_FOREST: "Avaliar rastros dos lobos e fazer contato com os goblins.",
    ArcStage.GOBLIN_VILLAGE: "Preparar as defesas da aldeia contra a matilha.",
    ArcStage.DIRE_WOLF_DUEL: "Enfrentar o Lider da Matilha e decidir o destino dos lobos.",
    ArcStage.TEMPEST_COUNCIL: "Reunir o Conselho de Tempest e definir a prioridade da vila.",
    ArcStage.DWARGON: "Viajar ate Dwargon e recrutar Kaijin e os artesaos.",
}


@dataclass
class NarrativeFlags:
    """Boolean story-gate flag registry."""

    values: set[str] = field(default_factory=set)

    def has(self, flag: str) -> bool:
        return flag in self.values

    def set(self, flag: str) -> None:
        normalized = flag.strip()
        if not normalized:
            raise ValueError("Narrative flag cannot be blank.")
        self.values.add(normalized)

    def clear(self, flag: str) -> None:
        self.values.discard(flag.strip())

    def to_list(self) -> list[str]:
        return sorted(self.values)

    @classmethod
    def from_iterable(cls, raw: Any) -> NarrativeFlags:
        if not isinstance(raw, list | set | tuple):
            return cls()
        cleaned = {item.strip() for item in raw if isinstance(item, str) and item.strip()}
        return cls(values=cleaned)


@dataclass
class CampaignQuests:
    """Tracks current quest objectives and completed milestones."""

    active_objective: str = DEFAULT_OBJECTIVES[ArcStage.AWAKENING]
    completed_quests: set[str] = field(default_factory=set)

    def complete(self, quest_id: str) -> None:
        normalized = quest_id.strip()
        if not normalized:
            raise ValueError("Quest identifier cannot be blank.")
        self.completed_quests.add(normalized)

    def is_completed(self, quest_id: str) -> bool:
        return quest_id in self.completed_quests

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_objective": self.active_objective,
            "completed_quests": sorted(self.completed_quests),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CampaignQuests:
        if not isinstance(raw, dict):
            return cls()
        raw_obj = raw.get("active_objective")
        objective = (
            raw_obj
            if isinstance(raw_obj, str) and raw_obj.strip()
            else DEFAULT_OBJECTIVES[ArcStage.AWAKENING]
        )
        raw_completed = raw.get("completed_quests", [])
        completed = (
            {item.strip() for item in raw_completed if isinstance(item, str) and item.strip()}
            if isinstance(raw_completed, list)
            else set()
        )
        return cls(active_objective=objective, completed_quests=completed)


@dataclass
class CampaignState:
    """Authoritative progression state for player arc, area, flags, and checkpoints."""

    arc: ArcStage = ArcStage.AWAKENING
    area_id: str = "cave_awakening"
    flags: NarrativeFlags = field(default_factory=NarrativeFlags)
    quests: CampaignQuests = field(default_factory=CampaignQuests)
    checkpoints_reached: list[str] = field(default_factory=list)
    play_seconds: float = 0.0

    def can_advance_to(self, target: ArcStage) -> bool:
        required = ARC_PREREQUISITES.get(target, ())
        return all(self.flags.has(flag) for flag in required)

    def advance_to(self, target: ArcStage, next_area_id: str | None = None) -> bool:
        if not self.can_advance_to(target):
            return False
        self.arc = target
        self.quests.active_objective = DEFAULT_OBJECTIVES[target]
        if next_area_id:
            self.area_id = next_area_id
        return True

    def record_checkpoint(self, checkpoint_id: str) -> None:
        normalized = checkpoint_id.strip()
        if normalized and normalized not in self.checkpoints_reached:
            self.checkpoints_reached.append(normalized)

    def to_dict(self) -> dict[str, Any]:
        return {
            "arc": self.arc.value,
            "area_id": self.area_id,
            "flags": self.flags.to_list(),
            "quests": self.quests.to_dict(),
            "checkpoints_reached": list(self.checkpoints_reached),
            "play_seconds": round(max(0.0, float(self.play_seconds)), 2),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CampaignState:
        if not isinstance(raw, dict):
            return cls()
        raw_arc = raw.get("arc")
        if isinstance(raw_arc, str) and raw_arc in {stage.value for stage in ArcStage}:
            arc = ArcStage(raw_arc)
        else:
            if raw_arc is not None:
                LOGGER.warning(
                    "Unknown campaign arc %r; defaulting to %s.", raw_arc, ArcStage.AWAKENING.value
                )
            arc = ArcStage.AWAKENING

        raw_area = raw.get("area_id")
        area_id = raw_area if isinstance(raw_area, str) and raw_area.strip() else "cave_awakening"
        flags = NarrativeFlags.from_iterable(raw.get("flags"))
        quests = CampaignQuests.from_dict(raw.get("quests"))
        raw_cp = raw.get("checkpoints_reached", [])
        checkpoints = (
            [item for item in raw_cp if isinstance(item, str) and item.strip()]
            if isinstance(raw_cp, list)
            else []
        )
        raw_time = raw.get("play_seconds", 0.0)
        play_seconds = (
            max(0.0, float(raw_time))
            if isinstance(raw_time, int | float) and not isinstance(raw_time, bool)
            else 0.0
        )
        return cls(
            arc=arc,
            area_id=area_id,
            flags=flags,
            quests=quests,
            checkpoints_reached=checkpoints,
            play_seconds=play_seconds,
        )
