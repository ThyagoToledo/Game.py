from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ItemDefinition:
    """Immutable metadata for an item loaded from data/cave-items.json."""

    item_id: str
    name: str
    category: str
    icon_path: str
    consumable: bool
    use_label: str
    use_feedback: str


@dataclass(frozen=True)
class ItemCatalog:
    """Catalog of valid items and collection-node yields."""

    items: dict[str, ItemDefinition]
    nodes: dict[str, tuple[str, int]]

    def resolve_node(self, node_id: str) -> tuple[str, int]:
        if node_id not in self.nodes:
            raise KeyError(f"Unknown collection node: {node_id}")
        return self.nodes[node_id]


@dataclass
class InventoryState:
    """Tracks Stomach items, absorbed Predator skills, potions, and magicules."""

    items: dict[str, int] = field(default_factory=dict)
    absorbed_skills: list[str] = field(default_factory=list)
    magicules: int = 30
    max_magicules: int = 100
    potions: int = 0

    def add_item(self, item_id: str, quantity: int = 1) -> int:
        if quantity <= 0:
            raise ValueError("Item quantity must be positive.")
        normalized = item_id.strip()
        if not normalized:
            raise ValueError("Item identifier cannot be blank.")
        self.items[normalized] = self.items.get(normalized, 0) + quantity
        return self.items[normalized]

    def count_of(self, item_id: str) -> int:
        return self.items.get(item_id, 0)

    def consume_item(self, item_id: str, quantity: int = 1) -> bool:
        if quantity <= 0:
            raise ValueError("Consume quantity must be positive.")
        current = self.items.get(item_id, 0)
        if current < quantity:
            return False
        remaining = current - quantity
        if remaining == 0:
            self.items.pop(item_id, None)
        else:
            self.items[item_id] = remaining
        return True

    def absorb_skill(self, skill_id: str) -> bool:
        normalized = skill_id.strip()
        if not normalized:
            raise ValueError("Skill identifier cannot be blank.")
        if normalized in self.absorbed_skills:
            return False
        self.absorbed_skills.append(normalized)
        return True

    def has_skill(self, skill_id: str) -> bool:
        return skill_id in self.absorbed_skills

    def add_magicules(self, amount: int) -> int:
        if amount < 0:
            raise ValueError("Magicule gain cannot be negative.")
        self.magicules = min(self.max_magicules, self.magicules + amount)
        return self.magicules

    def spend_magicules(self, cost: int) -> bool:
        if cost < 0:
            raise ValueError("Magicule cost cannot be negative.")
        if self.magicules < cost:
            return False
        self.magicules -= cost
        return True

    def synthesize_hipokute_potion(self) -> bool:
        if not self.consume_item("hipokute_herb", 1):
            return False
        self.potions += 1
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": dict(sorted(self.items.items())),
            "absorbed_skills": list(self.absorbed_skills),
            "magicules": int(self.magicules),
            "max_magicules": int(self.max_magicules),
            "potions": int(self.potions),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> InventoryState:
        if not isinstance(raw, dict):
            return cls()
        raw_items = raw.get("items", {})
        items: dict[str, int] = {}
        if isinstance(raw_items, dict):
            for key, value in raw_items.items():
                if (
                    isinstance(key, str)
                    and isinstance(value, int)
                    and not isinstance(value, bool)
                    and value > 0
                ):
                    items[key] = value
        raw_skills = raw.get("absorbed_skills", [])
        skills = (
            [str(item) for item in raw_skills if isinstance(item, str) and item.strip()]
            if isinstance(raw_skills, list)
            else []
        )
        max_mag = _safe_nonneg_int(raw.get("max_magicules"), 100) or 100
        magicules = min(max_mag, _safe_nonneg_int(raw.get("magicules"), 30))
        potions = _safe_nonneg_int(raw.get("potions"), 0)
        return cls(
            items=items,
            absorbed_skills=skills,
            magicules=magicules,
            max_magicules=max_mag,
            potions=potions,
        )


def _safe_nonneg_int(value: Any, default: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return default


def load_item_catalog(items_path: Path) -> ItemCatalog:
    """Parse data/cave-items.json into immutable item and node definitions."""
    raw = json.loads(items_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), dict):
        raise ValueError(f"Invalid item catalog at {items_path}")

    items: dict[str, ItemDefinition] = {}
    for item_id, entry in raw["items"].items():
        items[item_id] = ItemDefinition(
            item_id=str(entry.get("id", item_id)),
            name=str(entry["name"]),
            category=str(entry.get("category", "")),
            icon_path=str(entry.get("icon", "")),
            consumable=bool(entry.get("consumable", False)),
            use_label=str(entry.get("useLabel", "")),
            use_feedback=str(entry.get("useFeedback", "")),
        )

    nodes: dict[str, tuple[str, int]] = {}
    for node_id, node_entry in raw.get("nodes", {}).items():
        if isinstance(node_entry, dict) and "itemId" in node_entry:
            nodes[node_id] = (str(node_entry["itemId"]), max(1, int(node_entry.get("quantity", 1))))

    return ItemCatalog(items=items, nodes=nodes)
