from __future__ import annotations

import os
from pathlib import Path

import pygame
import pytest

import src.config as config_mod
from src.config import (
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    GameSettings,
    TimingMode,
    load_settings,
    save_settings,
)
from src.engine.app import GameApp
from src.engine.assets import AssetStore, normalize_asset_path
from src.engine.camera import CameraController
from src.engine.particles import ParticleSystem
from src.engine.ui_widgets import ButtonTextures, NineSlicePanel, TexturedButton, fit_to_box
from src.scenes.pause_overlay import PauseOverlay, step_volume
from src.scenes.probe_scene import CaveProbeScene
from src.scenes.title_scene import TitleScene


def test_game_settings_atomic_roundtrip_and_failure_preserves_prior(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = tmp_path / "settings.json"
    assert load_settings(cfg) == GameSettings()

    cfg.write_text('["not", "an", "object"]', encoding="utf-8")
    assert load_settings(cfg) == GameSettings()

    cfg.write_text('{"music_volume": true, "timing_mode": "invalid"}', encoding="utf-8")
    assert load_settings(cfg) == GameSettings()

    updated = GameSettings(
        music_volume=1.5,
        sfx_volume=-0.2,
        fullscreen=True,
        timing_mode=TimingMode.WIDE,
    )
    save_settings(updated, cfg)
    expected = GameSettings(
        music_volume=1.0,
        sfx_volume=0.0,
        fullscreen=True,
        timing_mode=TimingMode.WIDE,
    )
    assert load_settings(cfg) == expected

    def fail_replace(_src: Path, _dst: Path) -> None:
        raise OSError("Simulated disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="Simulated disk failure"):
        save_settings(GameSettings(music_volume=0.1), cfg)
    assert not cfg.with_suffix(".tmp.json").exists()
    assert load_settings(cfg) == expected


def test_asset_store_and_font_cache_key(tmp_path: Path) -> None:
    pygame.init()
    try:
        pygame.display.set_mode((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        store = AssetStore()
        assert normalize_asset_path(r"ui\btn_gold_normal.png") == "assets/ui/btn_gold_normal.png"
        img = store.get_image("assets/ui/btn_gold_normal.png")
        assert img.get_size() == (96, 40)

        f1 = store.get_font(16, "assets/fonts/freesansbold.ttf")
        f2 = store.get_font(16, "fonts/freesansbold.ttf")
        assert f1 is f2

        # Two distinct font paths at the same size must NOT collide in cache
        alt_font = tmp_path / "assets" / "fonts" / "alt.ttf"
        alt_font.parent.mkdir(parents=True)
        alt_font.write_bytes((Path("assets/fonts/freesansbold.ttf")).read_bytes())
        alt_store = AssetStore(root_dir=tmp_path)
        a1 = alt_store.get_font(16, "assets/fonts/alt.ttf")
        alt2 = tmp_path / "assets" / "fonts" / "alt2.ttf"
        alt2.write_bytes(alt_font.read_bytes())
        a2 = alt_store.get_font(16, "assets/fonts/alt2.ttf")
        assert a1 is not a2

        with pytest.raises(FileNotFoundError):
            store.get_image("assets/sprites/does_not_exist.png")
    finally:
        pygame.quit()


def test_camera_follow_clamp_and_shake() -> None:
    cam = CameraController(960, 540, world_width=1400, world_height=900)
    cam.snap_to(0.0, 0.0)
    assert (cam.x, cam.y) == (0.0, 0.0)

    cam.follow(1000.0, 700.0, dt=0.1, smoothing=8.0)
    assert 0.0 < cam.x < 440.0
    assert 0.0 < cam.y < 360.0

    cam.snap_to(2000.0, 2000.0)
    assert (cam.x, cam.y) == (440.0, 360.0)

    cam.trigger_shake(6.0, 0.2)
    cam.update(0.1)
    assert cam._shake_remaining == pytest.approx(0.1)
    cam.update(0.2)
    assert cam._shake_remaining == 0.0


def test_ui_widgets_fit_to_box_nineslice_and_drag_cancel() -> None:
    pygame.init()
    try:
        pygame.display.set_mode((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        store = AssetStore()
        assert fit_to_box("   ", store.get_font, 120, 40) == []

        long_word = "Pneumonoultramicroscopicsilicovolcanoconiosis"
        lines = fit_to_box(
            long_word, store.get_font, max_width=110, max_height=40, start_size=22, min_size=10
        )
        assert len(lines) == 1
        assert lines[0].get_width() <= 110

        panel = NineSlicePanel(store.get_image("assets/ui/panel_dialogue_9slice.png"), border=16)
        rendered = panel.render(220, 84)
        assert rendered.get_size() == (220, 84)

        btn_panel = NineSlicePanel(store.get_image("assets/ui/btn_gold_normal.png"), border=12)
        textures = ButtonTextures(
            normal=btn_panel, hover=btn_panel, pressed=btn_panel, disabled=btn_panel
        )
        clicks: list[str] = []
        btn = TexturedButton(
            pygame.Rect(100, 100, 200, 44),
            "Confirmar",
            textures,
            store.get_font,
            on_click=lambda: clicks.append("clicked"),
        )
        down_inside = pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, {"pos": (150, 120), "button": 1}
        )
        up_inside = pygame.event.Event(pygame.MOUSEBUTTONUP, {"pos": (150, 120), "button": 1})
        up_outside = pygame.event.Event(pygame.MOUSEBUTTONUP, {"pos": (10, 10), "button": 1})

        # Press inside, release outside -> must cancel click
        btn.handle_event(down_inside)
        btn.handle_event(up_outside)
        assert clicks == []

        # Press inside, release inside -> triggers click
        btn.handle_event(down_inside)
        btn.handle_event(up_inside)
        assert clicks == ["clicked"]

        # Disabled button ignores click
        btn.enabled = False
        btn.handle_event(down_inside)
        btn.handle_event(up_inside)
        assert clicks == ["clicked"]
    finally:
        pygame.quit()


def test_particle_system_lifecycle() -> None:
    pygame.init()
    try:
        store = AssetStore()
        ps = ParticleSystem(store.get_font)
        ps.emit_burst(100.0, 100.0, count=8, lifetime=0.3)
        ps.emit_text(100.0, 100.0, "Magiaule +1", lifetime=0.4)
        assert len(ps.particles) == 8
        assert len(ps.texts) == 1
        ps.update(0.35)
        assert len(ps.particles) == 0
        assert len(ps.texts) == 1
        ps.update(0.1)
        assert len(ps.texts) == 0
    finally:
        pygame.quit()


def test_screen_to_virtual_letterbox_mapping() -> None:
    pygame.init()
    try:
        app = GameApp(headless=True)
        app._viewport_rect = pygame.Rect(0, 119, 1000, 562)
        assert app.screen_to_virtual((0, 0)) == (0, 0)
        assert app.screen_to_virtual((500, 400)) == (480, 270)
        assert app.screen_to_virtual((999, 799)) == (959, 539)
    finally:
        pygame.quit()


def test_step_volume_hits_exact_bounds() -> None:
    v = 0.65
    for _ in range(4):
        v = step_volume(v, 0.1)
    assert v == 1.0
    assert step_volume(1.0, 0.1) == 0.0
    assert step_volume(0.0, -0.1) == 1.0
    assert step_volume(0.05, -0.1) == 0.0


def test_event_driven_title_pause_and_hover_does_not_hijack_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_mod, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(config_mod, "SAVES_DIR", tmp_path)
    pygame.init()
    try:
        app = GameApp(initial_scene_factory=TitleScene, headless=True)
        title = app._stack[-1]
        assert isinstance(title, TitleScene)
        # No save in tmp_path -> Continuar disabled, initial focus on Novo Jogo (index 1)
        assert title.btn_continue.enabled is False
        assert title.focus_index == 1

        # Park mouse cursor over "Novo Jogo" via MOUSEMOTION, then press Down to select "Opcoes"
        novo_center = title.btn_new.rect.center
        title.handle_event(pygame.event.Event(pygame.MOUSEMOTION, {"pos": novo_center}))
        assert title.focus_index == 1

        title.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_DOWN}))
        assert title.focus_index == 2
        # Pressing Enter must open Opcoes (NOT be hijacked back to Novo Jogo by parked hover)
        title.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RETURN}))
        assert isinstance(app._stack[-1], PauseOverlay)

        pause = app._stack[-1]
        pause.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_DOWN}))
        assert pause.focus_index == 1
        old_music = app.settings.music_volume
        pause.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_RIGHT}))
        assert app.settings.music_volume != old_music
        assert (tmp_path / "settings.json").is_file()

        pause.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_p}))
        assert isinstance(app._stack[-1], TitleScene)

        # Enter CaveProbeScene and verify on_exit persists save when popping
        probe_file = tmp_path / "probe_save.json"
        probe = CaveProbeScene(app, save_path=probe_file)
        app.replace_scene(probe, fade=False)
        assert probe.save_state.visits == 1
        app.pop_scene()
        assert probe_file.is_file()
    finally:
        pygame.quit()
