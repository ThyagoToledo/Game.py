from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class ProjectStatus(StrEnum):
    """Lifecycle states of Tempest council construction projects."""

    LOCKED = "LOCKED"
    AVAILABLE = "AVAILABLE"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


DEFAULT_TOWN_RESOURCES: dict[str, int] = {
    "wood": 16,
    "stone": 12,
    "food": 10,
    "cloth": 6,
    "metal": 8,
    "magicules": 20,
}

DEFAULT_PROJECT_COSTS: dict[str, dict[str, int]] = {
    "town_project_shelter": {"wood": 12, "stone": 6, "cloth": 4},
    "town_project_workshop": {"wood": 10, "stone": 8, "metal": 6},
    "town_project_palisade": {"wood": 14, "stone": 10, "magicules": 10},
}

DEFAULT_PROJECT_BENEFITS: dict[str, str] = {
    "town_project_shelter": "town_benefit_recovery",
    "town_project_workshop": "town_benefit_field_repairs",
    "town_project_palisade": "town_benefit_defense",
}


@dataclass
class TownProject:
    """Single buildable project selectable in the Tempest Council."""

    project_id: str
    name: str
    summary: str
    costs: dict[str, int]
    benefit_id: str
    status: ProjectStatus = ProjectStatus.AVAILABLE
    progress_turns: int = 0
    required_turns: int = 2

    def to_dict(self) -> dict[str, Any]:
        # Only mutable progress fields are saved; names/costs hydrate from town-council-copy.json.
        return {
            "status": self.status.value,
            "progress_turns": int(self.progress_turns),
            "required_turns": int(self.required_turns),
        }


@dataclass
class DelegatedExpedition:
    """Goblin/wolf gathering expedition resolving over council turns."""

    expedition_id: str
    target_resource: str
    turns_remaining: int
    reward_amount: int
    completed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "expedition_id": self.expedition_id,
            "target_resource": self.target_resource,
            "turns_remaining": int(self.turns_remaining),
            "reward_amount": int(self.reward_amount),
            "completed": bool(self.completed),
        }


@dataclass
class TownState:
    """Domain state for Tempest settlement resources, council priority, and expeditions."""

    resources: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_TOWN_RESOURCES))
    projects: dict[str, TownProject] = field(default_factory=dict)
    active_project_id: str | None = None
    active_benefits: set[str] = field(default_factory=set)
    expeditions: list[DelegatedExpedition] = field(default_factory=list)
    milestones: set[str] = field(default_factory=set)

    def missing_resources(self, project_id: str) -> dict[str, int]:
        if project_id not in self.projects:
            raise KeyError(f"Unknown town project: {project_id}")
        project = self.projects[project_id]
        return {
            res: need - self.resources.get(res, 0)
            for res, need in project.costs.items()
            if self.resources.get(res, 0) < need
        }

    def choose_priority(self, project_id: str) -> bool:
        if project_id not in self.projects or self.active_project_id is not None:
            return False
        project = self.projects[project_id]
        if project.status != ProjectStatus.AVAILABLE or self.missing_resources(project_id):
            return False

        for res, cost in project.costs.items():
            self.resources[res] = self.resources.get(res, 0) - cost
        project.status = ProjectStatus.IN_PROGRESS
        project.progress_turns = 0
        self.active_project_id = project_id
        self.milestones.add("council_priority_chosen")
        return True

    def dispatch_expedition(
        self,
        expedition_id: str,
        target_resource: str,
        turns: int = 1,
        reward_amount: int = 8,
    ) -> DelegatedExpedition:
        if turns <= 0 or reward_amount <= 0:
            raise ValueError("Expedition duration and reward must be positive.")
        exp = DelegatedExpedition(
            expedition_id=expedition_id,
            target_resource=target_resource,
            turns_remaining=turns,
            reward_amount=reward_amount,
        )
        self.expeditions.append(exp)
        return exp

    def advance_turn(self) -> list[str]:
        completed_events: list[str] = []
        if self.active_project_id and self.active_project_id in self.projects:
            proj = self.projects[self.active_project_id]
            proj.progress_turns += 1
            if proj.progress_turns >= proj.required_turns:
                proj.status = ProjectStatus.COMPLETED
                self.active_benefits.add(proj.benefit_id)
                self.active_project_id = None
                completed_events.append(f"project:{proj.project_id}")

        for exp in self.expeditions:
            if exp.completed:
                continue
            exp.turns_remaining = max(0, exp.turns_remaining - 1)
            if exp.turns_remaining == 0:
                exp.completed = True
                self.resources[exp.target_resource] = (
                    self.resources.get(exp.target_resource, 0) + exp.reward_amount
                )
                completed_events.append(f"expedition:{exp.expedition_id}")
        return completed_events

    def to_dict(self) -> dict[str, Any]:
        return {
            "resources": dict(self.resources),
            "active_project_id": self.active_project_id,
            "active_benefits": sorted(self.active_benefits),
            "milestones": sorted(self.milestones),
            "projects": {pid: proj.to_dict() for pid, proj in self.projects.items()},
            "expeditions": [exp.to_dict() for exp in self.expeditions],
        }

    def hydrate_from_dict(self, raw: Any) -> None:
        """Apply persisted V3 town progress onto contract-initialized TownState."""
        if not isinstance(raw, dict):
            return
        raw_res = raw.get("resources")
        if isinstance(raw_res, dict):
            for key, value in raw_res.items():
                if (
                    key in self.resources
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                ):
                    self.resources[key] = value
        active = raw.get("active_project_id")
        self.active_project_id = (
            active if isinstance(active, str) and active in self.projects else None
        )
        raw_benefits = raw.get("active_benefits", [])
        if isinstance(raw_benefits, list):
            self.active_benefits = {item for item in raw_benefits if isinstance(item, str) and item}
        raw_milestones = raw.get("milestones", [])
        if isinstance(raw_milestones, list):
            self.milestones = {item for item in raw_milestones if isinstance(item, str) and item}
        raw_projs = raw.get("projects", {})
        if isinstance(raw_projs, dict):
            for pid, pdata in raw_projs.items():
                if pid in self.projects and isinstance(pdata, dict):
                    status_str = pdata.get("status")
                    valid_statuses = {s.value for s in ProjectStatus}
                    if isinstance(status_str, str) and status_str in valid_statuses:
                        self.projects[pid].status = ProjectStatus(status_str)
                    pt = pdata.get("progress_turns")
                    if isinstance(pt, int) and not isinstance(pt, bool) and pt >= 0:
                        self.projects[pid].progress_turns = pt


def build_tempest_town_from_contract(contract_path: Path) -> TownState:
    """Initialize TownState projects directly from data/town-council-copy.json."""
    raw = json.loads(contract_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("projects"), dict):
        raise ValueError(f"Invalid town contract at {contract_path}")

    projects: dict[str, TownProject] = {}
    for pid, meta in raw["projects"].items():
        projects[pid] = TownProject(
            project_id=pid,
            name=str(meta["name"]),
            summary=str(meta.get("summary", "")),
            costs=dict(DEFAULT_PROJECT_COSTS.get(pid, {"wood": 10, "stone": 8})),
            benefit_id=DEFAULT_PROJECT_BENEFITS.get(pid, f"benefit_{pid}"),
        )
    return TownState(projects=projects)
