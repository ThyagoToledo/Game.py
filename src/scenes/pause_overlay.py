from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import pygame

from src.config import (
    CANCEL_KEYS,
    CONFIRM_KEYS,
    MOVE_DOWN_KEYS,
    MOVE_LEFT_KEYS,
    MOVE_RIGHT_KEYS,
    MOVE_UP_KEYS,
    PAUSE_KEYS,
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
)
from src.engine.app import Scene
from src.engine.ui_widgets import NineSlicePanel, TexturedButton, build_button_textures

if TYPE_CHECKING:
    from src.engine.app import GameApp


def step_volume(current: float, delta: float) -> float:
    """Step volume in [0.0, 1.0] hitting exact 0.0 and 1.0 bounds before wrapping."""
    if delta > 0.0:
        if current >= 1.0 - 1e-6:
            return 0.0
        return round(min(1.0, current + delta), 2)
    if delta < 0.0:
        if current <= 1e-6:
            return 1.0
        return round(max(0.0, current + delta), 2)
    return round(current, 2)


class PauseOverlay(Scene):
    """Modal pause and settings menu usable from TitleScene or active gameplay."""

    is_overlay = True

    def __init__(
        self,
        app: GameApp,
        allow_return_to_title: bool = True,
        on_return_to_title: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(app)
        self.allow_return_to_title = allow_return_to_title
        self._on_return_to_title = on_return_to_title
        self.panel = NineSlicePanel(
            app.assets.get_image("assets/ui/panel_menu_crest_9slice.png"), border=20
        )
        self.textures = build_button_textures(app.assets, "btn_magicule")
        self.gold_textures = build_button_textures(app.assets, "btn_gold")

        self.panel_rect = pygame.Rect((VIRTUAL_WIDTH - 460) // 2, 70, 460, 400)
        self.dim_surface = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pygame.SRCALPHA)
        self.dim_surface.fill((6, 9, 20, 175))

        self.buttons: list[TexturedButton] = []
        self.focus_index = 0
        self.btn_fullscreen: TexturedButton | None = None
        self._build_buttons()

    def _add_button(
        self,
        index: int,
        label: str,
        on_click: Callable[[], None],
        use_gold: bool = False,
    ) -> TexturedButton:
        bx = self.panel_rect.x + 50
        bw = self.panel_rect.width - 100
        by = self.panel_rect.y + 76 + index * 50
        tex = self.gold_textures if use_gold else self.textures
        btn = TexturedButton(
            pygame.Rect(bx, by, bw, 42),
            label,
            tex,
            self.app.assets.get_font,
            on_click=on_click,
        )
        self.buttons.append(btn)
        return btn

    def _build_buttons(self) -> None:
        self.buttons = []
        resume_label = "Continuar" if self.allow_return_to_title else "Voltar"
        self.btn_resume = self._add_button(0, resume_label, self._close, use_gold=True)
        self.btn_music = self._add_button(
            1, self._music_label(), lambda: self._adjust_music(0.1)
        )
        self.btn_sfx = self._add_button(2, self._sfx_label(), lambda: self._adjust_sfx(0.1))
        self.btn_timing = self._add_button(3, self._timing_label(), self._cycle_timing)

        next_slot = 4
        if not self.app.is_web:
            self.btn_fullscreen = self._add_button(
                next_slot, self._fullscreen_label(), self._toggle_fullscreen
            )
            next_slot += 1

        if self.allow_return_to_title:
            self.btn_title = self._add_button(
                next_slot, "Voltar ao Titulo", self._return_to_title
            )
        self._refresh_focus()

    def _music_label(self) -> str:
        return f"Musica: {int(round(self.app.settings.music_volume * 100))}%"

    def _sfx_label(self) -> str:
        return f"Efeitos Sonoros: {int(round(self.app.settings.sfx_volume * 100))}%"

    def _timing_label(self) -> str:
        return f"Timing Batalha: {self.app.settings.timing_mode.display_label}"

    def _fullscreen_label(self) -> str:
        state = "Ligada" if self.app.settings.fullscreen else "Janela"
        return f"Tela Cheia (F11): {state}"

    def _close(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_cancel_soft.ogg")
        self.app.save_current_settings()
        self.app.pop_scene()

    def _adjust_music(self, delta: float) -> None:
        val = step_volume(self.app.settings.music_volume, delta)
        self.app.settings.music_volume = val
        self.app.audio.set_music_volume(val)
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.btn_music.set_label(self._music_label())
        self.app.save_current_settings()

    def _adjust_sfx(self, delta: float) -> None:
        val = step_volume(self.app.settings.sfx_volume, delta)
        self.app.settings.sfx_volume = val
        self.app.audio.set_sfx_volume(val)
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.btn_sfx.set_label(self._sfx_label())
        self.app.save_current_settings()

    def _cycle_timing(self) -> None:
        self.app.settings.timing_mode = self.app.settings.timing_mode.next_mode()
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        self.btn_timing.set_label(self._timing_label())
        self.app.save_current_settings()

    def _toggle_fullscreen(self) -> None:
        self.app.toggle_fullscreen()
        self.app.audio.play_sfx("assets/sounds/ui_confirm_soft.ogg")
        if self.btn_fullscreen is not None:
            self.btn_fullscreen.set_label(self._fullscreen_label())

    def _return_to_title(self) -> None:
        self.app.audio.play_sfx("assets/sounds/ui_cancel_soft.ogg")
        self.app.save_current_settings()
        if self._on_return_to_title is not None:
            self._on_return_to_title()

    def _refresh_focus(self) -> None:
        for idx, btn in enumerate(self.buttons):
            btn.focused = idx == self.focus_index

    def _move_focus(self, step: int) -> None:
        self.focus_index = (self.focus_index + step) % len(self.buttons)
        self._refresh_focus()
        self.app.audio.play_sfx("assets/sounds/ui_interaction_appear.ogg", volume_scale=0.5)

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
        if event.key in CANCEL_KEYS or event.key in PAUSE_KEYS:
            self._close()
            return
        if event.key in MOVE_UP_KEYS:
            self._move_focus(-1)
            return
        if event.key in MOVE_DOWN_KEYS:
            self._move_focus(1)
            return
        if event.key in MOVE_LEFT_KEYS:
            self._adjust_focused_slider(-0.1)
            return
        if event.key in MOVE_RIGHT_KEYS:
            self._adjust_focused_slider(0.1)
            return
        if event.key in CONFIRM_KEYS:
            self.buttons[self.focus_index].trigger()

    def _adjust_focused_slider(self, delta: float) -> None:
        focused = self.buttons[self.focus_index]
        if focused is self.btn_music:
            self._adjust_music(delta)
        elif focused is self.btn_sfx:
            self._adjust_sfx(delta)
        elif focused is self.btn_timing:
            self._cycle_timing()

    def update(self, dt: float) -> None:
        _ = dt
        if self.btn_fullscreen is not None:
            self.btn_fullscreen.set_label(self._fullscreen_label())

    def render(self, surface: pygame.Surface) -> None:
        surface.blit(self.dim_surface, (0, 0))
        self.panel.draw(surface, self.panel_rect)

        title = "PAUSA E OPCOES" if self.allow_return_to_title else "OPCOES"
        title_surf = self.app.assets.get_font(22).render(title, True, (255, 224, 130))
        title_x = self.panel_rect.centerx - title_surf.get_width() // 2
        surface.blit(title_surf, (title_x, self.panel_rect.y + 26))

        for btn in self.buttons:
            btn.draw(surface)
