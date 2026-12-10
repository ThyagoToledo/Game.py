from __future__ import annotations

import configparser
import json
import os
from pathlib import Path

import pygame
import pytest

from src.scenes import cave_probe_data as probe_main
from src.scenes.probe_scene import CaveProbeScene

GAMEPY_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = GAMEPY_ROOT / "assets"
DATA_DIR = GAMEPY_ROOT / "data"


def _exists_case_sensitive(base_dir: Path, rel_path: str) -> bool:
    current = base_dir
    for part in rel_path.split("/"):
        if not part or part == ".":
            continue
        if not current.is_dir():
            return False
        if part not in os.listdir(current):
            return False
        current = current / part
    return current.exists()


def _collect_runtime_asset_refs(data_dir: Path) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []

    def walk(value: object, fname: str) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item, fname)
        elif isinstance(value, list):
            for item in value:
                walk(item, fname)
        elif isinstance(value, str):
            normalized = value.replace("\\", "/")
            if normalized.startswith("assets/source/"):
                return
            if normalized.startswith(("assets/", "sounds/", "music/")):
                if not normalized.startswith("assets/"):
                    normalized = f"assets/{normalized}"
                if normalized.lower().endswith(".wav"):
                    normalized = normalized[:-4] + ".ogg"
                refs.append((fname, normalized))

    for json_path in sorted(data_dir.glob("*.json")):
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        walk(payload, json_path.name)
    return refs


def test_pygame_ce_active() -> None:
    assert bool(getattr(pygame, "IS_CE", False)) is True


def test_ptbr_font_present() -> None:
    font_path = ASSETS_DIR / "fonts" / "freesansbold.ttf"
    assert font_path.is_file()
    assert font_path.stat().st_size > 0


def test_no_source_or_wav_in_runtime_assets() -> None:
    assert not (ASSETS_DIR / "source").exists()
    wavs = list(ASSETS_DIR.rglob("*.wav"))
    assert wavs == [], f"Residual WAV files found in assets/: {wavs}"


def test_ogg_audio_integrity_and_counts() -> None:
    music_oggs = list((ASSETS_DIR / "music").glob("*.ogg"))
    sound_oggs = list((ASSETS_DIR / "sounds").glob("*.ogg"))
    assert len(music_oggs) == 3
    assert len(sound_oggs) == 30
    for ogg_file in music_oggs + sound_oggs:
        assert ogg_file.stat().st_size > 0
        assert ogg_file.read_bytes()[:4] == b"OggS", f"Invalid OGG header: {ogg_file}"


def test_case_sensitive_helper_rejects_mismatch(tmp_path: Path) -> None:
    target_dir = tmp_path / "Sprites"
    target_dir.mkdir()
    (target_dir / "Slime.png").write_bytes(b"PNG")
    assert _exists_case_sensitive(tmp_path, "Sprites/Slime.png") is True
    assert _exists_case_sensitive(tmp_path, "sprites/Slime.png") is False
    assert _exists_case_sensitive(tmp_path, "Sprites/slime.png") is False


def test_all_json_runtime_assets_exist_case_sensitive() -> None:
    json_files = list(DATA_DIR.glob("*.json"))
    assert len(json_files) == 23
    refs = _collect_runtime_asset_refs(DATA_DIR)
    assert len(refs) > 0
    missing = [
        (fname, ref)
        for fname, ref in refs
        if not _exists_case_sensitive(GAMEPY_ROOT, ref)
    ]
    assert missing == [], f"Missing or case-mismatched runtime assets: {missing}"


def test_pygbag_config_excludes_non_runtime() -> None:
    ini_path = GAMEPY_ROOT / "pygbag.ini"
    assert ini_path.is_file()
    parser = configparser.ConfigParser()
    parser.read(ini_path, encoding="utf-8")
    ignore_dirs = set(json.loads(parser.get("DEPENDENCIES", "ignoreDirs")))
    ignore_files = set(json.loads(parser.get("DEPENDENCIES", "ignoreFiles")))
    for required_dir in (
        "/.venv",
        "/.github",
        "/.ruff_cache",
        "/.pytest_cache",
        "/tests",
        "/tools",
        "/api",
        "/site",
        "/saves",
        "/static",
        "/docs",
    ):
        assert required_dir in ignore_dirs
    for required_file in ("iniciar_jogo.bat", "requirements.txt", "pyproject.toml", "README.md"):
        assert required_file in ignore_files


def test_total_packaged_runtime_under_25mb() -> None:
    parser = configparser.ConfigParser()
    parser.read(GAMEPY_ROOT / "pygbag.ini", encoding="utf-8")
    ignore_dirs = {d.strip("/") for d in json.loads(parser.get("DEPENDENCIES", "ignoreDirs"))}
    ignore_files = set(json.loads(parser.get("DEPENDENCIES", "ignoreFiles")))

    total_bytes = 0
    for root, dirs, files in os.walk(GAMEPY_ROOT):
        rel_root = Path(root).relative_to(GAMEPY_ROOT)
        dirs[:] = [
            d
            for d in dirs
            if d not in ignore_dirs and not d.startswith(".") and d != "__pycache__"
        ]
        if rel_root.parts and rel_root.parts[0] in ignore_dirs:
            continue
        for fname in files:
            if fname in ignore_files or fname.startswith("."):
                continue
            total_bytes += (Path(root) / fname).stat().st_size

    total_mb = total_bytes / (1024 * 1024)
    assert total_mb < 25.0, f"Packaged runtime exceeds 25 MB target: {total_mb:.2f} MB"


def test_cave_awakening_wall_collision_and_axis_sliding() -> None:
    layout = probe_main.load_cave_awakening(DATA_DIR)
    assert layout.width == 960
    assert layout.height == 640
    assert len(layout.walls) > 0

    spawn_x, spawn_y = layout.spawn
    nx, ny = probe_main.move_with_walls(float(spawn_x), float(spawn_y), 8.0, 0.0, layout)
    assert nx == float(spawn_x + 8)
    assert ny == float(spawn_y)

    # Top wall sits directly above spawn; moving up 500 px must stop before crossing any wall.
    blocked_x, blocked_y = probe_main.move_with_walls(
        float(spawn_x), float(spawn_y), 0.0, -500.0, layout
    )
    assert blocked_x == float(spawn_x)
    assert blocked_y == float(spawn_y)
    assert not any(
        pygame.Rect(
            int(blocked_x), int(blocked_y), probe_main.PLAYER_SIZE, probe_main.PLAYER_SIZE
        ).colliderect(wall_rect)
        for wall_rect in layout.walls
    )

    # Diagonal move into top wall must still slide horizontally along X.
    slide_x, slide_y = probe_main.move_with_walls(
        float(spawn_x), float(spawn_y), 12.0, -500.0, layout
    )
    assert slide_x == float(spawn_x + 12)
    assert slide_y == float(spawn_y)

    # Bottom/right bounds clamp inside an unobstructed synthetic layout.
    open_layout = probe_main.AreaMapLayout(width=200, height=150, spawn=(50, 50), walls=())
    edge_x, edge_y = probe_main.move_with_walls(100.0, 100.0, 500.0, 500.0, open_layout)
    assert edge_x == float(200 - probe_main.PLAYER_SIZE)
    assert edge_y == float(150 - probe_main.PLAYER_SIZE)


@pytest.mark.parametrize(
    "raw_content",
    [
        "{broken json",
        "[]",
        "null",
        '{"visits": true, "x": 10, "y": 10}',
        '{"visits": "invalid", "x": 10, "y": 10}',
    ],
)
def test_probe_save_recovers_from_invalid_inputs(tmp_path: Path, raw_content: str) -> None:
    save_file = tmp_path / "probe_save.json"
    save_file.write_text(raw_content, encoding="utf-8")
    recovered = probe_main.load_probe_save((176, 176), save_file)
    assert recovered == probe_main.ProbeSaveState(visits=0, x=176, y=176)


def test_probe_save_missing_and_atomic_failure_preserves_prior(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    save_file = tmp_path / "probe_save.json"
    assert probe_main.load_probe_save((176, 176), save_file) == probe_main.ProbeSaveState(
        visits=0, x=176, y=176
    )

    first = probe_main.ProbeSaveState(visits=2, x=224, y=176)
    probe_main.write_probe_save(first, save_file)
    assert probe_main.load_probe_save((176, 176), save_file) == first

    def fail_replace(_src: Path, _dst: Path) -> None:
        raise OSError("Simulated disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="Simulated disk failure"):
        probe_main.write_probe_save(probe_main.ProbeSaveState(visits=99, x=0, y=0), save_file)

    assert probe_main.load_probe_save((176, 176), save_file) == first


def test_cave_probe_scene_headless_smoke(tmp_path: Path) -> None:
    from src.engine.app import GameApp

    pygame.init()
    try:
        app = GameApp(headless=True)
        save_file = tmp_path / "probe_save.json"
        scene = CaveProbeScene(app, save_path=save_file)
        app.push_scene(scene)
        app.audio.unlock()
        app.update(0.016)
        app.render()
        assert scene.save_state.visits == 1
        assert save_file.is_file()
        app.pop_scene()
    finally:
        pygame.quit()
