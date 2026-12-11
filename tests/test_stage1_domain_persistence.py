from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from src.domain.battle import (
    BattleCommand,
    BattleOutcome,
    BattleSimulation,
    EnemyEncounter,
    load_cave_encounters,
)
from src.domain.campaign import ArcStage, CampaignState
from src.domain.cutscene import load_cutscene_timeline
from src.domain.exploration import InteractVerb, load_cave_seal_world
from src.domain.inventory import InventoryState, load_item_catalog
from src.domain.reaction import ReactionGrade, ReactionWindow, TimingMode
from src.domain.town import ProjectStatus, build_tempest_town_from_contract
from src.persistence.migrations import (
    CURRENT_SCHEMA_VERSION,
    SaveCorruptedError,
    migrate_save_payload,
)
from src.persistence.save_store import SaveStore

GAMEPY_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = GAMEPY_ROOT / "data"


def test_domain_and_persistence_are_pure_python_and_under_350_lines() -> None:
    forbidden = {"pygame", "pygbag"}
    checked_modules = 0
    for package in ("domain", "persistence"):
        for py_file in (GAMEPY_ROOT / "src" / package).glob("*.py"):
            source = py_file.read_text(encoding="utf-8")
            assert len(source.splitlines()) < 350, f"{py_file.name} exceeds 350 lines"
            if py_file.name != "__init__.py":
                checked_modules += 1
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert not any(alias.name.split(".")[0] in forbidden for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    assert node.module.split(".")[0] not in forbidden
    assert checked_modules >= 9


def test_campaign_arc_gates_and_roundtrip() -> None:
    state = CampaignState()
    assert state.can_advance_to(ArcStage.CAVE_SEAL) is False
    assert state.advance_to(ArcStage.CAVE_SEAL) is False

    state.flags.set("awakening_complete")
    assert state.advance_to(ArcStage.CAVE_SEAL, next_area_id="cave_gallery") is True
    assert state.arc == ArcStage.CAVE_SEAL
    assert state.area_id == "cave_gallery"
    state.record_checkpoint("veldora_chamber")
    state.play_seconds = 142.5

    restored = CampaignState.from_dict(state.to_dict())
    assert restored.arc == ArcStage.CAVE_SEAL
    assert restored.flags.has("awakening_complete")
    assert restored.checkpoints_reached == ["veldora_chamber"]
    assert restored.play_seconds == 142.5


def test_exploration_world_contracts_walls_and_portals() -> None:
    world = load_cave_seal_world(DATA_DIR / "cave-seal-map.json")
    assert world.start_area == "cave_awakening"
    expected_areas = {
        "cave_awakening",
        "cave_gallery",
        "jura_forest_approach",
        "goblin_village_pre_naming",
        "dire_wolf_clearing",
    }
    assert expected_areas <= set(world.areas)

    awakening = world.get_area("cave_awakening")
    assert awakening.collides_with_walls(awakening.spawn_x, awakening.spawn_y, 24) is False
    portal = awakening.interactables["cave_gallery_exit"]
    assert portal.verb == InteractVerb.ENTER
    assert portal.target_area_id == "cave_gallery"
    assert portal.target_spawn_x == 208.0 and portal.target_spawn_y == 80.0

    nx, ny = awakening.move_with_walls(awakening.spawn_x, awakening.spawn_y, 0.0, -500.0, 24)
    assert ny >= 128

    gallery = world.get_area("cave_gallery")
    exit_spot = gallery.interactables["cave_forest_exit"]
    assert gallery.nearest_interactable(exit_spot.x, exit_spot.y) == exit_spot
    exit_spot.collected = True
    assert gallery.nearest_interactable(exit_spot.x, exit_spot.y) is None


def test_inventory_catalog_alchemy_and_skills() -> None:
    catalog = load_item_catalog(DATA_DIR / "cave-items.json")
    assert len(catalog.items) == 8
    item_id, qty = catalog.resolve_node("cave_hipokute_patch")
    assert item_id == "hipokute_herb" and qty == 3

    inv = InventoryState()
    inv.add_item(item_id, qty)
    assert inv.synthesize_hipokute_potion() is True
    assert inv.count_of("hipokute_herb") == 2 and inv.potions == 1
    assert inv.absorb_skill("sonic_waves") is True
    assert inv.absorb_skill("sonic_waves") is False
    assert inv.spend_magicules(40) is False
    assert inv.spend_magicules(10) is True

    with pytest.raises(ValueError):
        inv.add_item("", 1)

    restored = InventoryState.from_dict(inv.to_dict())
    assert restored.to_dict() == inv.to_dict()


def test_reaction_window_presets_strategic_wide_story() -> None:
    strategic = ReactionWindow(telegraph_seconds=1.1, mode=TimingMode.STRATEGIC)
    wide = ReactionWindow(telegraph_seconds=1.1, mode=TimingMode.WIDE)
    assert wide.duration_seconds > strategic.duration_seconds

    strategic.start()
    strategic.advance(strategic.target_seconds)
    assert strategic.submit() == ReactionGrade.PERFECT

    story = ReactionWindow(telegraph_seconds=1.1, mode=TimingMode.STORY)
    story.start()
    assert story.advance(1.0) == ReactionGrade.GOOD


def test_battle_commands_predator_and_wolf_surrender() -> None:
    encounters = load_cave_encounters(DATA_DIR / "cave-encounters.json")
    assert len(encounters) == 5
    cave_sim = BattleSimulation(encounter=encounters["cave_bat"])
    assert BattleCommand.GOBLIN_SUPPORT not in cave_sim.available_commands()
    assert BattleCommand.NEGOTIATE not in cave_sim.available_commands()
    with pytest.raises(ValueError):
        cave_sim.execute_command(BattleCommand.NEGOTIATE)

    cave_sim.execute_command(BattleCommand.ANALYZE)
    assert cave_sim.analyzed is True and cave_sim.turn_count == 0
    cave_sim.execute_command(BattleCommand.WATER_BLADE)
    cave_sim.execute_command(BattleCommand.DEFEND, ReactionGrade.PERFECT)
    cave_sim.execute_command(BattleCommand.WATER_BLADE)
    res = cave_sim.execute_command(BattleCommand.PREDATOR)
    assert cave_sim.outcome == BattleOutcome.VICTORY_PREDATOR
    assert "ondassupersonicas" in res.message.lower().replace(" ", "")

    wolf = EnemyEncounter(
        encounter_id="dire_wolf_leader",
        name="Lider da Matilha",
        intention_name="Investida Alfa",
        intention_hint="Salto.",
        analysis_reveal="Moral fragil.",
        skill_id="coercion",
        skill_name="Coercao",
        item_id="wolf_fang",
        item_name="Presa Alfa",
        max_hp=120,
        max_morale=70,
        supports_goblin_command=True,
        supports_negotiation=True,
    )
    wolf_sim = BattleSimulation(encounter=wolf, goblin_defense_level=2)
    assert BattleCommand.NEGOTIATE in wolf_sim.available_commands()
    wolf_sim.execute_command(BattleCommand.GOBLIN_SUPPORT, ReactionGrade.GOOD)
    wolf_sim.execute_command(BattleCommand.WATER_BLADE, ReactionGrade.PERFECT)
    wolf_sim.execute_command(BattleCommand.NEGOTIATE)
    assert wolf_sim.outcome == BattleOutcome.VICTORY_SURRENDER


def test_cutscene_timelines_awakening_and_veldora_beats() -> None:
    timeline = load_cutscene_timeline(DATA_DIR / "cutscene-awakening.json")
    assert timeline.sequence_id == "cave_awakening"
    assert timeline.can_skip() is False

    timeline.advance(4.75)
    assert timeline.gate is not None and timeline.gate.active is True
    assert timeline.dismiss_gate() is False  # minimumReadSeconds = 1.0

    timeline.advance(1.05)
    assert timeline.dismiss_gate() is True
    post_cues = [c.cue_id for c in timeline.advance(0.6)]
    assert "veldora_foreshadow" in post_cues and "control_handoff" in post_cues
    assert timeline.finished is True

    veldora = load_cutscene_timeline(DATA_DIR / "cutscene-veldora-first-meeting.json")
    assert veldora.sequence_id == "veldora_first_meeting"
    assert any(cue.speaker == "Veldora" and "tempestade" in cue.text for cue in veldora.cues)
    veldora.advance(1.1)
    assert veldora.skip() is True and veldora.finished is True


def test_town_council_priority_expedition_and_hydrate() -> None:
    town = build_tempest_town_from_contract(DATA_DIR / "town-council-copy.json")
    assert "town_project_shelter" in town.projects
    assert town.choose_priority("town_project_shelter") is True
    assert town.projects["town_project_shelter"].status == ProjectStatus.IN_PROGRESS
    assert town.choose_priority("town_project_workshop") is False

    town.dispatch_expedition("exp_wood", "wood", turns=2, reward_amount=10)
    assert town.advance_turn() == []
    events = town.advance_turn()
    assert "project:town_project_shelter" in events
    assert "expedition:exp_wood" in events
    assert "town_benefit_recovery" in town.active_benefits

    rehydrated = build_tempest_town_from_contract(DATA_DIR / "town-council-copy.json")
    rehydrated.hydrate_from_dict(town.to_dict())
    assert rehydrated.projects["town_project_shelter"].status == ProjectStatus.COMPLETED
    assert "town_benefit_recovery" in rehydrated.active_benefits


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        None,
        {"schemaVersion": 99},
        {"schemaVersion": True},
        {"visits": True, "x": 10, "y": 10},
        {"visits": 1, "x": float("nan"), "y": 10},
        {"schemaVersion": 2, "position": "bad"},
        {"schemaVersion": 3, "position": {}, "inventory": {}, "campaign": {}, "town": {}},
    ],
)
def test_migrations_reject_malformed_payloads(bad_payload: object) -> None:
    with pytest.raises(SaveCorruptedError):
        migrate_save_payload(bad_payload)


def test_save_store_atomic_failures_traversal_and_corrupted_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SaveStore(tmp_path)
    for bad_slot in ("../evil", "slot_4", "", "probe_save", "slot_1\x00"):
        with pytest.raises(ValueError):
            store.slot_path(bad_slot)

    v1 = {"visits": 2, "x": 200, "y": 192}
    migrated = store.save_slot("slot_1", v1)
    assert migrated["schemaVersion"] == CURRENT_SCHEMA_VERSION

    # Atomic replace failure must preserve prior slot_1.json and clean temp file.
    def fail_replace(_src: Path, _dst: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail_replace)
    v_update = dict(migrated)
    v_update["visits"] = 9
    with pytest.raises(OSError):
        store.save_slot("slot_1", v_update)
    monkeypatch.undo()
    assert store.load_slot("slot_1")[0]["visits"] == 2  # type: ignore[index]
    assert not store.slot_path("slot_1").with_name("slot_1.json.tmp").exists()

    # Overwrite creates .bak; corrupting primary with invalid UTF-8 bytes recovers from .bak.
    store.save_slot("slot_1", v_update)
    store.slot_path("slot_1").write_bytes(b"\xff\xfe\x00bad")
    recovered_payload, recovered = store.load_slot("slot_1")
    assert recovered is True and recovered_payload is not None and recovered_payload["visits"] == 2

    # V3 save with corrupted nested play_seconds must fail cleanly without crashing list_slots().
    bad_v3 = json.loads(store.slot_path("slot_1").read_text(encoding="utf-8"))
    bad_v3["campaign"]["play_seconds"] = "not-a-number"
    store.slot_path("slot_1").write_text(json.dumps(bad_v3), encoding="utf-8")
    store.backup_path("slot_1").write_text("{corrupt bak", encoding="utf-8")
    summaries = {s.slot_name: s for s in store.list_slots()}
    assert summaries["slot_1"].corrupted is True
    assert store.load_slot("slot_1") == (None, False)
