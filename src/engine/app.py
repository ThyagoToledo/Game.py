from __future__ import annotations

import logging
import sys

if sys.platform == "emscripten":
    import pygbag.aio as asyncio  # type: ignore[import-not-found]
else:
    import asyncio

import pygame

from src.config import (
    DESKTOP_WINDOW_SIZE,
    FULLSCREEN_KEY,
    TARGET_FPS,
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    GameSettings,
    load_settings,
    save_settings,
)
from src.engine.assets import AssetStore
from src.engine.audio import AudioManager

LOGGER = logging.getLogger("gamepy.app")


class Scene:
    """Base contract for every game screen and modal overlay."""

    is_overlay: bool = False

    def __init__(self, app: GameApp) -> None:
        self.app = app

    def on_enter(self) -> None:
        """Called when the scene becomes active."""

    def on_exit(self) -> None:
        """Called right before the scene is popped or replaced."""

    def handle_event(self, event: pygame.event.Event) -> None:
        """Handle a single pygame event (mouse coords already mapped to virtual space)."""
        raise NotImplementedError

    def update(self, dt: float) -> None:
        """Advance scene state by dt seconds."""
        raise NotImplementedError

    def render(self, surface: pygame.Surface) -> None:
        """Render the scene into the 960x540 virtual surface."""
        raise NotImplementedError


class GameApp:
    """Async scene-stack runner with virtual resolution scaling and fade transitions."""

    def __init__(
        self,
        initial_scene_factory: type[Scene] | None = None,
        headless: bool = False,
    ) -> None:
        self.is_web = sys.platform == "emscripten"
        self.settings: GameSettings = load_settings()
        self.assets = AssetStore()
        self.audio = AudioManager(
            self.assets,
            music_volume=self.settings.music_volume,
            sfx_volume=self.settings.sfx_volume,
        )
        self.clock = pygame.time.Clock()
        self.virtual_surface = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        self._fade_surface = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        self._fade_surface.fill((6, 8, 18))
        self._scaled_surface: pygame.Surface | None = None
        self._viewport_rect = pygame.Rect(0, 0, VIRTUAL_WIDTH, VIRTUAL_HEIGHT)

        self.display_surface = self._init_display(headless=headless)
        self._update_viewport_metrics()

        self._stack: list[Scene] = []
        self._running = True
        self._fade_alpha = 0.0
        self._fade_speed = 480.0
        self._pending_next_scene: Scene | None = None

        if initial_scene_factory is not None:
            self.push_scene(initial_scene_factory(self))

    def _init_display(self, headless: bool) -> pygame.Surface:
        if headless or self.is_web:
            return pygame.display.set_mode((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        flags = pygame.FULLSCREEN if self.settings.fullscreen else pygame.RESIZABLE
        size = (0, 0) if self.settings.fullscreen else DESKTOP_WINDOW_SIZE
        return pygame.display.set_mode(size, flags)

    def _update_viewport_metrics(self) -> None:
        win_w, win_h = self.display_surface.get_size()
        if win_w <= 0 or win_h <= 0:
            return
        if win_w == VIRTUAL_WIDTH and win_h == VIRTUAL_HEIGHT:
            self._viewport_rect = pygame.Rect(0, 0, VIRTUAL_WIDTH, VIRTUAL_HEIGHT)
            self._scaled_surface = None
            return

        scale = min(win_w / VIRTUAL_WIDTH, win_h / VIRTUAL_HEIGHT)
        scaled_w = max(1, int(round(VIRTUAL_WIDTH * scale)))
        scaled_h = max(1, int(round(VIRTUAL_HEIGHT * scale)))
        offset_x = (win_w - scaled_w) // 2
        offset_y = (win_h - scaled_h) // 2
        self._viewport_rect = pygame.Rect(offset_x, offset_y, scaled_w, scaled_h)
        if (
            self._scaled_surface is None
            or self._scaled_surface.get_size() != (scaled_w, scaled_h)
        ):
            self._scaled_surface = pygame.Surface((scaled_w, scaled_h))

    def toggle_fullscreen(self) -> None:
        if self.is_web:
            return
        self.settings.fullscreen = not self.settings.fullscreen
        flags = pygame.FULLSCREEN if self.settings.fullscreen else pygame.RESIZABLE
        size = (0, 0) if self.settings.fullscreen else DESKTOP_WINDOW_SIZE
        self.display_surface = pygame.display.set_mode(size, flags)
        self._update_viewport_metrics()
        self.save_current_settings()

    def push_scene(self, scene: Scene) -> None:
        self._stack.append(scene)
        scene.on_enter()

    def pop_scene(self) -> None:
        if not self._stack:
            return
        removed = self._stack.pop()
        removed.on_exit()

    def replace_scene(self, scene: Scene, fade: bool = True) -> None:
        if not fade:
            self._pending_next_scene = None
            self._fade_alpha = 0.0
            while self._stack:
                self.pop_scene()
            self.push_scene(scene)
            return
        self._pending_next_scene = scene

    def request_quit(self) -> None:
        self._running = False

    def save_current_settings(self) -> None:
        try:
            save_settings(self.settings)
        except OSError as exc:
            LOGGER.warning("Failed to save settings: %s", exc)

    def screen_to_virtual(self, pos: tuple[int, int]) -> tuple[int, int]:
        vp = self._viewport_rect
        if vp.width <= 0 or vp.height <= 0:
            return pos
        vx = int((pos[0] - vp.x) * VIRTUAL_WIDTH / vp.width)
        vy = int((pos[1] - vp.y) * VIRTUAL_HEIGHT / vp.height)
        return max(0, min(VIRTUAL_WIDTH - 1, vx)), max(0, min(VIRTUAL_HEIGHT - 1, vy))

    def _remap_mouse_event(self, event: pygame.event.Event) -> pygame.event.Event:
        if not hasattr(event, "pos"):
            return event
        attrs = event.dict.copy()
        attrs["pos"] = self.screen_to_virtual(event.pos)
        vp = self._viewport_rect
        if hasattr(event, "rel") and vp.width > 0 and vp.height > 0:
            sx = VIRTUAL_WIDTH / vp.width
            sy = VIRTUAL_HEIGHT / vp.height
            attrs["rel"] = (int(round(event.rel[0] * sx)), int(round(event.rel[1] * sy)))
        return pygame.event.Event(event.type, attrs)

    def handle_events(self) -> None:
        for raw_event in pygame.event.get():
            if raw_event.type == pygame.QUIT:
                self._running = False
                return
            if raw_event.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
                self._update_viewport_metrics()
                continue
            if raw_event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self.audio.unlock()
            if raw_event.type == pygame.KEYDOWN and raw_event.key == FULLSCREEN_KEY:
                self.toggle_fullscreen()
                continue
            if not self._stack or self._pending_next_scene is not None:
                continue
            self._stack[-1].handle_event(self._remap_mouse_event(raw_event))

    def update(self, dt: float) -> None:
        if self._pending_next_scene is not None:
            self._fade_alpha = min(255.0, self._fade_alpha + self._fade_speed * dt)
            if self._fade_alpha >= 255.0:
                next_scene = self._pending_next_scene
                self._pending_next_scene = None
                while self._stack:
                    self.pop_scene()
                self.push_scene(next_scene)
        elif self._fade_alpha > 0.0:
            self._fade_alpha = max(0.0, self._fade_alpha - self._fade_speed * dt)

        if self._stack:
            self._stack[-1].update(dt)

    def render(self) -> None:
        self.virtual_surface.fill((10, 14, 28))
        if self._stack:
            start_idx = len(self._stack) - 1
            while start_idx > 0 and self._stack[start_idx].is_overlay:
                start_idx -= 1
            for scene in self._stack[start_idx:]:
                scene.render(self.virtual_surface)

        if self._fade_alpha > 0.0:
            self._fade_surface.set_alpha(int(self._fade_alpha))
            self.virtual_surface.blit(self._fade_surface, (0, 0))

        self._present_virtual_surface()
        pygame.display.flip()

    def _present_virtual_surface(self) -> None:
        self._update_viewport_metrics()
        if self._scaled_surface is None:
            self.display_surface.blit(self.virtual_surface, (0, 0))
            return

        self.display_surface.fill((6, 8, 18))
        pygame.transform.scale(
            self.virtual_surface, self._scaled_surface.get_size(), self._scaled_surface
        )
        self.display_surface.blit(self._scaled_surface, self._viewport_rect.topleft)

    async def run(self) -> None:
        # In Emscripten/Pygbag, browser requestAnimationFrame paces frames via asyncio.sleep(0);
        # passing TARGET_FPS to clock.tick() on web causes double-throttling.
        tick_fps = 0 if self.is_web else TARGET_FPS
        ready_notified = False
        try:
            while self._running:
                dt = min(self.clock.tick(tick_fps) / 1000.0, 0.05)
                self.handle_events()
                if not self._running:
                    break
                self.update(dt)
                self.render()
                if self.is_web and not ready_notified:
                    ready_notified = True
                    _notify_web_frame_ready()
                await asyncio.sleep(0)
        finally:
            while self._stack:
                self.pop_scene()


def _notify_web_frame_ready() -> None:
    """Signal the Pygbag HTML wrapper only after Pygame renders its first real frame."""
    try:
        import platform

        if hasattr(platform.window, "tensuraMarkGameReady"):
            platform.window.tensuraMarkGameReady()
    except Exception as exc:
        LOGGER.debug("tensuraMarkGameReady notification skipped: %s", exc)
