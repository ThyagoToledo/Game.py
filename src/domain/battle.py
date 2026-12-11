from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from src.domain.reaction import ReactionGrade

WATER_BLADE_COST = 10
WATER_BLADE_BASE_DAMAGE = 22
WATER_BLADE_ANALYZED_DAMAGE = 28
WATER_BLADE_MORALE_DROP = 28
GOBLIN_BASE_DAMAGE = 14
GOBLIN_BASE_MORALE_DROP = 18
GOBLIN_DEFENSE_BONUS_PER_LEVEL = 5
MORALE_RUPTURE_THRESHOLD = 25
PREDATOR_HP_RATIO_THRESHOLD = 0.30
PREDATOR_FAIL_DAMAGE = 10
PREDATOR_FAIL_MORALE_DROP = 12
NEGOTIATE_FAIL_MORALE_DROP = 10


class BattleCommand(StrEnum):
    """Tactical battle actions mirroring battle-dire-wolf-leader.json."""

    ANALYZE = "ANALYZE"
    WATER_BLADE = "WATER_BLADE"
    DEFEND = "DEFEND"
    GOBLIN_SUPPORT = "GOBLIN_SUPPORT"
    PREDATOR = "PREDATOR"
    NEGOTIATE = "NEGOTIATE"


class BattleOutcome(StrEnum):
    """Resolution outcomes of a tactical encounter."""

    IN_PROGRESS = "IN_PROGRESS"
    VICTORY_PREDATOR = "VICTORY_PREDATOR"
    VICTORY_SUBDUED = "VICTORY_SUBDUED"
    VICTORY_SURRENDER = "VICTORY_SURRENDER"
    DEFEAT = "DEFEAT"


@dataclass(frozen=True)
class EnemyEncounter:
    """Encounter profile for cave creatures or the Dire Wolf leader."""

    encounter_id: str
    name: str
    intention_name: str
    intention_hint: str
    analysis_reveal: str
    skill_id: str
    skill_name: str
    item_id: str
    item_name: str
    max_hp: int = 80
    max_morale: int = 100
    attack_damage: int = 18
    supports_goblin_command: bool = False
    supports_negotiation: bool = False


@dataclass
class BattleTurnFeedback:
    """Deterministic log entry describing one resolved player/enemy exchange."""

    command: BattleCommand
    damage_dealt: int
    damage_taken: int
    morale_delta: int
    reaction_grade: ReactionGrade
    message: str


@dataclass
class BattleSimulation:
    """Pure tactical turn-based duel engine with morale rupture and Predator."""

    encounter: EnemyEncounter
    player_hp: int = 100
    player_max_hp: int = 100
    player_magicules: int = 40
    enemy_hp: int = field(init=False)
    enemy_morale: int = field(init=False)
    analyzed: bool = False
    goblin_defense_level: int = 0
    outcome: BattleOutcome = BattleOutcome.IN_PROGRESS
    turn_count: int = 0
    log: list[BattleTurnFeedback] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.enemy_hp = self.encounter.max_hp
        self.enemy_morale = self.encounter.max_morale

    @property
    def morale_broken(self) -> bool:
        return self.enemy_morale <= MORALE_RUPTURE_THRESHOLD

    @property
    def predator_ready(self) -> bool:
        hp_ratio = self.enemy_hp / max(1, self.encounter.max_hp)
        return self.morale_broken or hp_ratio <= PREDATOR_HP_RATIO_THRESHOLD

    def available_commands(self) -> list[BattleCommand]:
        commands = [
            BattleCommand.ANALYZE,
            BattleCommand.WATER_BLADE,
            BattleCommand.DEFEND,
        ]
        if self.encounter.supports_goblin_command:
            commands.append(BattleCommand.GOBLIN_SUPPORT)
        commands.append(BattleCommand.PREDATOR)
        if self.encounter.supports_negotiation:
            commands.append(BattleCommand.NEGOTIATE)
        return commands

    def execute_command(
        self,
        command: BattleCommand,
        reaction_grade: ReactionGrade = ReactionGrade.NONE,
    ) -> BattleTurnFeedback:
        if self.outcome != BattleOutcome.IN_PROGRESS:
            raise RuntimeError(f"Battle already finished with {self.outcome.value}.")
        if command not in self.available_commands():
            raise ValueError(f"Command {command.value} unavailable in this encounter.")

        if command == BattleCommand.ANALYZE:
            return self._execute_analyze()

        self.turn_count += 1
        dmg_dealt, morale_drop, msg, enemy_acts = self._resolve_player_action(
            command, reaction_grade
        )

        dmg_taken = 0
        if self.enemy_hp <= 0 and self.outcome == BattleOutcome.IN_PROGRESS:
            self.outcome = BattleOutcome.VICTORY_SUBDUED
            enemy_acts = False
        if enemy_acts and self.outcome == BattleOutcome.IN_PROGRESS:
            dmg_taken = self._apply_enemy_attack(reaction_grade)
            if command == BattleCommand.DEFEND:
                msg = f"Defesa ({reaction_grade.value}): recebeu {dmg_taken} de dano."
            self._check_terminal_state()

        feedback = BattleTurnFeedback(
            command=command,
            damage_dealt=dmg_dealt,
            damage_taken=dmg_taken,
            morale_delta=-morale_drop,
            reaction_grade=reaction_grade,
            message=msg,
        )
        self.log.append(feedback)
        return feedback

    def _execute_analyze(self) -> BattleTurnFeedback:
        self.analyzed = True
        feedback = BattleTurnFeedback(
            command=BattleCommand.ANALYZE,
            damage_dealt=0,
            damage_taken=0,
            morale_delta=0,
            reaction_grade=ReactionGrade.NONE,
            message=self.encounter.analysis_reveal,
        )
        self.log.append(feedback)
        return feedback

    def _resolve_player_action(
        self,
        command: BattleCommand,
        reaction_grade: ReactionGrade,
    ) -> tuple[int, int, str, bool]:
        if command == BattleCommand.WATER_BLADE:
            return self._execute_water_blade()
        if command == BattleCommand.DEFEND:
            shock = reaction_grade.morale_shock
            self.enemy_morale = max(0, self.enemy_morale - shock)
            return 0, shock, "", True
        if command == BattleCommand.GOBLIN_SUPPORT:
            bonus = max(0, self.goblin_defense_level) * GOBLIN_DEFENSE_BONUS_PER_LEVEL
            dmg = GOBLIN_BASE_DAMAGE + bonus
            drop = GOBLIN_BASE_MORALE_DROP + bonus
            self.enemy_hp = max(0, self.enemy_hp - dmg)
            self.enemy_morale = max(0, self.enemy_morale - drop)
            return dmg, drop, f"Apoio dos Goblins causou {dmg} de dano e abalou a matilha.", True
        if command == BattleCommand.PREDATOR:
            return self._execute_predator()
        return self._execute_negotiate()

    def _execute_water_blade(self) -> tuple[int, int, str, bool]:
        if self.player_magicules < WATER_BLADE_COST:
            return 0, 0, "Magiaules insuficientes para Hidrolamina!", True
        self.player_magicules -= WATER_BLADE_COST
        dmg = WATER_BLADE_ANALYZED_DAMAGE if self.analyzed else WATER_BLADE_BASE_DAMAGE
        self.enemy_hp = max(0, self.enemy_hp - dmg)
        self.enemy_morale = max(0, self.enemy_morale - WATER_BLADE_MORALE_DROP)
        return dmg, WATER_BLADE_MORALE_DROP, f"Hidrolamina causou {dmg} de dano.", True

    def _execute_predator(self) -> tuple[int, int, str, bool]:
        if self.predator_ready:
            self.outcome = BattleOutcome.VICTORY_PREDATOR
            msg = (
                f"Predador absorveu {self.encounter.name}! "
                f"{self.encounter.skill_name} adquirida."
            )
            return 0, 0, msg, False
        self.enemy_hp = max(0, self.enemy_hp - PREDATOR_FAIL_DAMAGE)
        self.enemy_morale = max(0, self.enemy_morale - PREDATOR_FAIL_MORALE_DROP)
        return (
            PREDATOR_FAIL_DAMAGE,
            PREDATOR_FAIL_MORALE_DROP,
            "Inimigo resistiu ao Predador; reduza mais a moral ou HP.",
            True,
        )

    def _execute_negotiate(self) -> tuple[int, int, str, bool]:
        if self.morale_broken:
            self.outcome = BattleOutcome.VICTORY_SURRENDER
            return 0, 0, f"{self.encounter.name} baixou as armas e jurou lealdade!", False
        self.enemy_morale = max(0, self.enemy_morale - NEGOTIATE_FAIL_MORALE_DROP)
        return (
            0,
            NEGOTIATE_FAIL_MORALE_DROP,
            "Moral inimiga ainda firme demais para negociar.",
            True,
        )

    def _apply_enemy_attack(self, grade: ReactionGrade) -> int:
        raw = self.encounter.attack_damage
        mitigated = int(round(raw * (1.0 - grade.damage_reduction)))
        dmg = max(1, mitigated) if grade != ReactionGrade.PERFECT else max(0, mitigated)
        self.player_hp = max(0, self.player_hp - dmg)
        return dmg

    def _check_terminal_state(self) -> None:
        if self.player_hp <= 0:
            self.outcome = BattleOutcome.DEFEAT


def load_cave_encounters(encounters_path: Path) -> dict[str, EnemyEncounter]:
    """Parse data/cave-encounters.json into EnemyEncounter specifications."""
    raw = json.loads(encounters_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("encounters"), list):
        raise ValueError(f"Invalid encounters contract at {encounters_path}")

    result: dict[str, EnemyEncounter] = {}
    # cave-encounters.json orders gallery corridor creatures from south entrance to north exit,
    # so optional JSON stat overrides fall back to corridor order scaling.
    for idx, entry in enumerate(raw["encounters"]):
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid encounter object in {encounters_path}")
        enc_id = str(entry["id"])
        result[enc_id] = EnemyEncounter(
            encounter_id=enc_id,
            name=str(entry["name"]),
            intention_name=str(entry["intentionName"]),
            intention_hint=str(entry["intentionHint"]),
            analysis_reveal=str(entry["analysisReveal"]),
            skill_id=str(entry["skillId"]),
            skill_name=str(entry["skillName"]),
            item_id=str(entry["itemId"]),
            item_name=str(entry["itemName"]),
            max_hp=int(entry.get("maxHp", 65 + idx * 10)),
            max_morale=int(entry.get("maxMorale", 90 + idx * 5)),
            attack_damage=int(entry.get("attackDamage", 12 + idx * 2)),
            supports_goblin_command=bool(entry.get("supportsGoblinCommand", False)),
            supports_negotiation=bool(entry.get("supportsNegotiation", False)),
        )
    return result
