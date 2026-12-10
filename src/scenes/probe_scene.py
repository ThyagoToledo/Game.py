from __future__ import annotations

import logging
import math
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pygame

from src.config import (
    INTERACT_KEYS,
    MOVE_DOWN_KEYS,
    MOVE_LEFT_KEYS,
    MOVE_RIGHT_KEYS,
    MOVE_UP_KEYS,
    PAUSE_KEYS,
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
)
from src.engine.app import Scene
from src.engine.camera import CameraController
from src.engine.particles import ParticleSystem
from src.engine.ui_widgets import NineSlicePanel
from src.scenes.cave_probe_data import (
    PLAYER_SIZE,
    PROBE_SAVE_PATH,
    load_cave_awakening,
    load_probe_save,
    move_with_walls,
    write_probe_save,
)
from src.scenes.pause_overlay import PauseOverlay

if TYPE_CHECKING:
    from src.engine.app import GameApp

LOGGER = logging.getLogger("gamepy.probe_scene")

PLAYER_SPEED = 180.0
DIAGONAL_NORMALIZATION = math.sqrt(0.5)
STEP_SFX_INTERVAL_SEC = 0.28
STEP_SFX_IDLE_PRIMED_SEC = 0.20
ANIM_FRAME_SEC = 0.20
AUTOSAVE_INTERVAL_SEC = 1.50

WET_STEP_SFX = tuple(f"assets/sounds/slime_step_wet_0{i}.ogg" for i in range(1, 5))


class CaveProbeScene(Scene):
    """Playable cave exploration slice powered by Stage 0C engine modules."""

    def __init__(
        self,
        app: GameApp,
        save_path: Path | None = None,
        reset_position: bool = False,
    ) -> None:
        super().__init__(app)
        self.save_path = save_path or PROBE_SAVE_PATH
        self.layout = load_cave_awakening()
        self.bg_surface = app.assets.get_image(
            "assets/sprites/backgrounds/cave_awakening_expanded_background_v3.png",
            alpha=False,
        )
        self.slime_frames = app.assets.get_frames(
            [f"assets/sprites/rimuru_slime_0{i}.png" for i in range(1, 5)]
        )
        self.hud_panel = NineSlicePanel(
            app.assets.get_image("assets/ui/panel_dialogue_9slice.png"), border=16
        )
        self.hud_rect = pygame.Rect(12, 10, VIRTUAL_WIDTH - 24, 68)
        self.particles = ParticleSystem(app.assets.get_font)
        self.camera = CameraController(
            VIRTUAL_WIDTH, VIRTUAL_HEIGHT, self.layout.width, self.layout.height
        )

        self.save_state = load_probe_save(self.layout.spawn, self.save_path)
        if reset_position:
            self.save_state.x, self.save_state.y = self.layout.spawn

        self.player_x = float(self.save_state.x)
        self.player_y = float(self.save_state.y)
        self._clamp_spawn_out_of_walls()
        self.camera.snap_to(self.player_x + PLAYER_SIZE / 2, self.player_y + PLAYER_SIZE / 2)
        self._last_saved_pos = (int(round(self.player_x)), int(round(self.player_y)))
        self._visit_recorded = False

        self.anim_timer = 0.0
        self.step_timer = STEP_SFX_IDLE_PRIMED_SEC
        self.save_timer = 0.0
        self.frame_index = 0

    def on_enter(self) -> None:
        self.app.audio.play_music("assets/music/cave_seal_ambience.ogg", fade_ms=600)
        if not self._visit_recorded:
            self.save_state.visits += 1
            self._visit_recorded = True
            self.persist_position()

    def on_exit(self) -> None:
        self.persist_position()

    def _clamp_spawn_out_of_walls(self) -> None:
        player_rect = pygame.Rect(
            int(round(self.player_x)), int(round(self.player_y)), PLAYER_SIZE, PLAYER_SIZE
        )
        if any(player_rect.colliderect(wall_rect) for wall_rect in self.layout.walls):
            self.player_x = float(self.layout.spawn[0])
            self.player_y = float(self.layout.spawn[1])

    def persist_position(self) -> None:
        pos = (int(round(self.player_x)), int(round(self.player_y)))
        self.save_state.x, self.save_state.y = pos
        try:
            write_probe_save(self.save_state, self.save_path)
            self._last_saved_pos = pos
        except OSError as exc:
            LOGGER.warning("Transient failure writing save at %s: %s", self.save_path, exc)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        if event.key in PAUSE_KEYS:
            self.app.push_scene(
                PauseOverlay(
                    self.app,
                    allow_return_to_title=True,
                    on_return_to_title=self._return_to_title,
                )
            )
            return
        if event.key in INTERACT_KEYS:
            self.app.audio.play_sfx("assets/sounds/magicule_collect_soft.ogg")
            self.camera.trigger_shake(intensity=4.5, duration=0.22)
            cx = self.player_x + PLAYER_SIZE / 2
            cy = self.player_y + PLAYER_SIZE / 2
            self.particles.emit_burst(cx, cy, color=(95, 225, 255), count=14)
            self.particles.emit_text(cx, cy - 18, "Magiaule +1", color=(140, 240, 255))
            self.persist_position()

    def _return_to_title(self) -> None:
        from src.scenes.title_scene import TitleScene

        self.app.replace_scene(TitleScene(self.app), fade=True)

    def _advance_movement(self, vx: float, vy: float, dt: float) -> None:
        if vx != 0.0 and vy != 0.0:
            vx *= DIAGONAL_NORMALIZATION
            vy *= DIAGONAL_NORMALIZATION
        self.player_x, self.player_y = move_with_walls(
            self.player_x,
            self.player_y,
            vx * PLAYER_SPEED * dt,
            vy * PLAYER_SPEED * dt,
            self.layout,
        )
        self.step_timer += dt
        if self.step_timer < STEP_SFX_INTERVAL_SEC:
            return
        self.step_timer = 0.0
        self.app.audio.play_random_sfx(WET_STEP_SFX, volume_scale=0.65)

    def update(self, dt: float) -> None:
        keys = pygame.key.get_pressed()
        vx = float(any(keys[k] for k in MOVE_RIGHT_KEYS) - any(keys[k] for k in MOVE_LEFT_KEYS))
        vy = float(any(keys[k] for k in MOVE_DOWN_KEYS) - any(keys[k] for k in MOVE_UP_KEYS))
        moving = vx != 0.0 or vy != 0.0

        if moving:
            self._advance_movement(vx, vy, dt)
        else:
            self.step_timer = STEP_SFX_IDLE_PRIMED_SEC

        self.anim_timer += dt * (2.0 if moving else 1.0)
        if self.anim_timer >= ANIM_FRAME_SEC:
            self.anim_timer = 0.0
            self.frame_index = (self.frame_index + 1) % len(self.slime_frames)

        self.camera.follow(
            self.player_x + PLAYER_SIZE / 2, self.player_y + PLAYER_SIZE / 2, dt, smoothing=9.0
        )
        self.camera.update(dt)
        self.particles.update(dt)

        self.save_timer += dt
        if self.save_timer < AUTOSAVE_INTERVAL_SEC:
            return
        self.save_timer = 0.0
        current_pos = (int(round(self.player_x)), int(round(self.player_y)))
        if current_pos != self._last_saved_pos:
            self.persist_position()

    def render(self, surface: pygame.Surface) -> None:
        cam_x, cam_y = self.camera.get_offset()
        surface.blit(self.bg_surface, (-cam_x, -cam_y))

        sprite = self.slime_frames[self.frame_index]
        draw_x = int(round(self.player_x)) - cam_x - (sprite.get_width() - PLAYER_SIZE) // 2
        draw_y = int(round(self.player_y)) - cam_y - (sprite.get_height() - PLAYER_SIZE) // 2
        surface.blit(sprite, (draw_x, draw_y))
        self.particles.draw(surface, camera_offset=(cam_x, cam_y))

        self.hud_panel.draw(surface, self.hud_rect)
        audio_status = "Audio: OK" if self.app.audio.unlocked else "Audio: clique ou aperte tecla"
        line1 = (
            f"Visitas salvas: {self.save_state.visits}  |  "
            f"Pos: ({int(round(self.player_x))}, {int(round(self.player_y))})  |  "
            f"FPS: {self.app.clock.get_fps():.0f}  |  {audio_status}"
        )
        line2 = (
            f"WASD/Setas: mover  |  ESPACO/E: magiaule  |  ESC/P: pausa  |  "
            f"Plataforma: {sys.platform}"
        )
        surface.blit(self.app.assets.get_font(17).render(line1, True, (240, 245, 255)), (28, 18))
        surface.blit(self.app.assets.get_font(13).render(line2, True, (170, 210, 255)), (28, 45))
