from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pygame

from src.config import (
    CONFIRM_KEYS,
    MOVE_DOWN_KEYS,
    MOVE_UP_KEYS,
    SAVES_DIR,
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
)
from src.engine.app import Scene
from src.engine.ui_widgets import NineSlicePanel, TexturedButton, build_button_textures
from src.scenes.pause_overlay import PauseOverlay
from src.scenes.probe_scene import PROBE_SAVE_PATH, CaveProbeScene

if TYPE_CHECKING:
    from src.engine.app import GameApp


def has_any_save(saves_dir: Path | None = None) -> bool:
    """Return True when a playable save file exists in saves/."""
    resolved = saves_dir or SAVES_DIR
    if not resolved.is_dir():
        return False
    if (resolved / "probe_save.json").is_file():
        return True
    return any(resolved.glob("slot_*.json"))


class TitleScene(Scene):
    """Main title menu with Tempest keyart, animated crest, and mouse/keyboard navigation."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        keyart = app.assets.get_image(
            "assets/sprites/backgrounds/menu_tempest_keyart_v1.png", alpha=False
        )
        self.background = pygame.transform.scale(keyart, (VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        self.backdrop_dim = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pygame.SRCALPHA)
        self.backdrop_dim.fill((6, 10, 24, 115))

        self.menu_panel = NineSlicePanel(
            app.assets.get_image("assets/ui/panel_menu_crest_9slice.png"), border=20
        )
        self.menu_rect = pygame.Rect((VIRTUAL_WIDTH - 360) // 2, 188, 360, 290)

        self.emblems = [
            app.assets.get_image("assets/ui/emblem_tempest_council.png"),
            app.assets.get_image("assets/ui/emblem_tempest_council_02.png"),
            app.assets.get_image("assets/ui/emblem_tempest_council_03.png"),
            app.assets.get_image("assets/ui/emblem_tempest_council_04.png"),
        ]
        self.emblem_timer = 0.0
        self.emblem_index = 0

        self.magicule_textures = build_button_textures(app.assets, "btn_magicule")
        self.gold_textures = build_button_textures(app.assets, "btn_gold")
        self.buttons: list[TexturedButton] = []
        self.focus_index = 0
        self._build_buttons()

    def on_enter(self) -> None:
        self.app.audio.play_music("assets/music/cave_seal_discovery_theme.ogg", fade_ms=600)
        self._refresh_continue_state()

    def _build_buttons(self) -> None:
        bx = self.menu_rect.x + 44
        bw = self.menu_rect.width - 88
        y = self.menu_rect.y + 34
        step = 56

        can_continue = has_any_save()
        self.btn_continue = TexturedButton(
            pygame.Rect(bx, y, bw, 46),
            "Continuar",
            self.gold_textures,
            self.app.assets.get_font,
            on_click=self._continue_game,
            enabled=can_continue,
        )
        self.btn_new = TexturedButton(
            pygame.Rect(bx, y + step, bw, 46),
            "Novo Jogo",
            self.magicule_textures,
            self.app.assets.get_font,
            on_click=self._start_new_game,
        )
        self.btn_options = TexturedButton(
            pygame.Rect(bx, y + step * 2, bw, 46),
            "Opcoes",
            self.magicule_textures,
            self.app.assets.get_font,
            on_click=self._open_options,
        )
        self.buttons = [self.btn_continue, self.btn_new, self.btn_options]

        if not self.app.is_web:
            self.btn_quit = TexturedButton(
                pygame.Rect(bx, y + step * 3, bw, 46),
                "Sair",
                self.magicule_textures,
                self.app.assets.get_font,
                on_click=self._quit_game,
            )
            self.buttons.append(self.btn_quit)

        self.focus_index = 0 if can_continue else 1
        self._refresh_focus()

    def _refresh_continue_state(self) -> None:
        self.btn_continue.enabled = has_any_save()
        if not self.btn_continue.enabled and self.focus_index == 0:
            self.focus_index = 1
        self._refresh_focus()

    def _continue_game(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.app.replace_scene(
            CaveProbeScene(self.app, save_path=PROBE_SAVE_PATH, reset_position=False)
        )

    def _start_new_game(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.app.replace_scene(
            CaveProbeScene(self.app, save_path=PROBE_SAVE_PATH, reset_position=True)
        )

    def _open_options(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.app.push_scene(PauseOverlay(self.app, allow_return_to_title=False))

    def _quit_game(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_cancel_soft.ogg")
        self.app.request_quit()

    def _refresh_focus(self) -> None:
        for idx, btn in enumerate(self.buttons):
            btn.focused = idx == self.focus_index

    def _move_focus(self, delta: int) -> None:
        count = len(self.buttons)
        for offset in range(1, count + 1):
            candidate = (self.focus_index + delta * offset) % count
            if self.buttons[candidate].enabled:
                self.focus_index = candidate
                self._refresh_focus()
                self.app.audio.play_sfx("assets/sounds/ui_interaction_appear.ogg", volume_scale=0.5)
                return

    def handle_event(self, event: pygame.event.Event) -> None:
        for idx, btn in enumerate(self.buttons):
            if btn.handle_event(event):
                self.focus_index = idx
                self._refresh_focus()
                return
            # Only change keyboard focus on MOUSEMOTION so a parked cursor never hijacks keys.
            if event.type == pygame.MOUSEMOTION and btn.hovered and btn.enabled:
                self.focus_index = idx
                self._refresh_focus()

        if event.type != pygame.KEYDOWN:
            return
        if event.key in MOVE_UP_KEYS:
            self._move_focus(-1)
            return
        if event.key in MOVE_DOWN_KEYS:
            self._move_focus(1)
            return
        if event.key in CONFIRM_KEYS:
            self.buttons[self.focus_index].trigger()

    def update(self, dt: float) -> None:
        self.emblem_timer += dt
        if self.emblem_timer >= 0.25:
            self.emblem_timer = 0.0
            self.emblem_index = (self.emblem_index + 1) % len(self.emblems)

    def render(self, surface: pygame.Surface) -> None:
        surface.blit(self.background, (0, 0))
        surface.blit(self.backdrop_dim, (0, 0))

        emblem = self.emblems[self.emblem_index]
        surface.blit(emblem, ((VIRTUAL_WIDTH - emblem.get_width()) // 2, 22))

        title = self.app.assets.get_font(30).render(
            "TENSURA: CAVERNA DO SELO", True, (255, 232, 145)
        )
        subtitle = self.app.assets.get_font(15).render(
            "GamePy - Python + pygame-ce + Pygbag", True, (180, 222, 255)
        )
        surface.blit(title, ((VIRTUAL_WIDTH - title.get_width()) // 2, 122))
        surface.blit(subtitle, ((VIRTUAL_WIDTH - subtitle.get_width()) // 2, 158))

        self.menu_panel.draw(surface, self.menu_rect)
        for btn in self.buttons:
            btn.draw(surface)

        footer_text = (
            "Setas/W/S ou Mouse para navegar  |  Enter/Espaco confirmar  |  Esc opcoes"
            if self.app.is_web
            else "Setas/W/S ou Mouse para navegar  |  Enter/Espaco confirmar  |  F11 tela cheia"
        )
        footer = self.app.assets.get_font(13).render(footer_text, True, (205, 220, 240))
        surface.blit(footer, ((VIRTUAL_WIDTH - footer.get_width()) // 2, VIRTUAL_HEIGHT - 28))
