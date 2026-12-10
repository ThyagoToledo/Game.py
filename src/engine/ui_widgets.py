from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pygame

from src.engine.assets import AssetStore

FontFactory = Callable[[int], pygame.font.Font]


def fit_to_box(
    text: str,
    font_factory: FontFactory,
    max_width: int,
    max_height: int,
    start_size: int = 20,
    min_size: int = 11,
    color: tuple[int, int, int] = (242, 246, 255),
) -> list[pygame.Surface]:
    """Wrap and shrink text deterministically so all lines fit inside (max_width, max_height)."""
    if not text.strip():
        return []
    safe_width = max(24, max_width)
    safe_height = max(14, max_height)

    for size in range(start_size, min_size - 1, -1):
        font = font_factory(size)
        lines = _wrap_words(text, font, safe_width)
        line_h = font.get_linesize()
        fits_height = bool(lines) and len(lines) * line_h <= safe_height
        fits_width = all(font.size(line)[0] <= safe_width for line in lines)
        if fits_height and fits_width:
            return [font.render(line, True, color) for line in lines]

    fallback_font = font_factory(min_size)
    lines = _wrap_words(text, fallback_font, safe_width)
    max_lines = max(1, safe_height // max(1, fallback_font.get_linesize()))
    trimmed = lines[:max_lines]
    if len(lines) > max_lines and trimmed:
        trimmed[-1] = _truncate_to_width(f"{trimmed[-1]}...", fallback_font, safe_width)
    trimmed = [_truncate_to_width(line, fallback_font, safe_width) for line in trimmed]
    return [fallback_font.render(line, True, color) for line in trimmed]


def _wrap_words(text: str, font: pygame.font.Font, max_width: int) -> list[str]:
    wrapped: list[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            wrapped.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                wrapped.append(current)
                current = word
        wrapped.append(current)
    return wrapped


def _truncate_to_width(line: str, font: pygame.font.Font, max_width: int) -> str:
    if font.size(line)[0] <= max_width:
        return line
    ellipsis = "..."
    candidate = line
    while candidate and font.size(candidate + ellipsis)[0] > max_width:
        candidate = candidate[:-1]
    return f"{candidate}{ellipsis}" if candidate else ellipsis


class NineSlicePanel:
    """Renders scalable UI frames by stretching edges/center and preserving corner borders."""

    def __init__(self, source: pygame.Surface, border: int = 16) -> None:
        self.source = source
        max_border = max(2, min(source.get_width(), source.get_height()) // 3)
        self.border = min(border, max_border)
        self._cache: dict[tuple[int, int], pygame.Surface] = {}

    def render(self, width: int, height: int) -> pygame.Surface:
        w = max(self.border * 2 + 2, int(width))
        h = max(self.border * 2 + 2, int(height))
        cached = self._cache.get((w, h))
        if cached is not None:
            return cached

        b = self.border
        sw, sh = self.source.get_size()
        cw = max(1, sw - 2 * b)
        ch = max(1, sh - 2 * b)
        inner_w = max(1, w - 2 * b)
        inner_h = max(1, h - 2 * b)

        panel = pygame.Surface((w, h), pygame.SRCALPHA)
        src_rects = (
            ((0, 0, b, b), (0, 0), None),
            ((b, 0, cw, b), (b, 0), (inner_w, b)),
            ((sw - b, 0, b, b), (w - b, 0), None),
            ((0, b, b, ch), (0, b), (b, inner_h)),
            ((b, b, cw, ch), (b, b), (inner_w, inner_h)),
            ((sw - b, b, b, ch), (w - b, b), (b, inner_h)),
            ((0, sh - b, b, b), (0, h - b), None),
            ((b, sh - b, cw, b), (b, h - b), (inner_w, b)),
            ((sw - b, sh - b, b, b), (w - b, h - b), None),
        )
        for src_rect, dst_pos, scale_size in src_rects:
            patch = self.source.subsurface(pygame.Rect(src_rect))
            if scale_size is not None:
                patch = pygame.transform.scale(patch, scale_size)
            panel.blit(patch, dst_pos)

        self._cache[(w, h)] = panel
        return panel

    def draw(self, target: pygame.Surface, rect: pygame.Rect) -> None:
        panel = self.render(rect.width, rect.height)
        target.blit(panel, rect.topleft)


@dataclass
class ButtonTextures:
    """Four-state PNG set for interactive textured buttons."""

    normal: NineSlicePanel
    hover: NineSlicePanel
    pressed: NineSlicePanel
    disabled: NineSlicePanel | None = None


def build_button_textures(assets: AssetStore, prefix: str = "btn_magicule") -> ButtonTextures:
    """Load a 4-state UI button PNG set wrapped as 9-slice panels."""
    normal = NineSlicePanel(assets.get_image(f"assets/ui/{prefix}_normal.png"), border=12)
    hover = NineSlicePanel(assets.get_image(f"assets/ui/{prefix}_hover.png"), border=12)
    pressed = NineSlicePanel(assets.get_image(f"assets/ui/{prefix}_pressed.png"), border=12)
    disabled: NineSlicePanel | None = None
    try:
        disabled = NineSlicePanel(assets.get_image(f"assets/ui/{prefix}_disabled.png"), border=12)
    except FileNotFoundError:
        disabled = None
    return ButtonTextures(normal=normal, hover=hover, pressed=pressed, disabled=disabled)


class TexturedButton:
    """Interactive button supporting mouse, touch-as-mouse, and keyboard focus."""

    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        textures: ButtonTextures,
        font_factory: FontFactory,
        on_click: Callable[[], None] | None = None,
        enabled: bool = True,
        font_size: int = 18,
    ) -> None:
        self.rect = rect
        self.label = label
        self.textures = textures
        self.font_factory = font_factory
        self.on_click = on_click
        self.enabled = enabled
        self.font_size = font_size
        self.hovered = False
        self.pressed = False
        self.focused = False
        self._cached_label_key: tuple[str, int, int, bool] | None = None
        self._label_lines: list[pygame.Surface] = []

    def set_label(self, label: str) -> None:
        if label != self.label:
            self.label = label
            self._cached_label_key = None

    def handle_event(self, event: pygame.event.Event) -> bool:
        if not self.enabled:
            self.hovered = False
            self.pressed = False
            return False

        if event.type == pygame.MOUSEMOTION:
            self.hovered = self.rect.collidepoint(event.pos)
            if not self.hovered:
                self.pressed = False
            return False

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.pressed = True
                return True
            return False

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            was_pressed = self.pressed
            self.pressed = False
            if was_pressed and self.rect.collidepoint(event.pos):
                self.trigger()
                return True
        return False

    def trigger(self) -> None:
        if self.enabled and self.on_click is not None:
            self.on_click()

    def draw(self, surface: pygame.Surface) -> None:
        panel = self._select_panel()
        panel.draw(surface, self.rect)

        if self.focused and self.enabled:
            focus_rect = self.rect.inflate(4, 4)
            pygame.draw.rect(surface, (118, 224, 255), focus_rect, width=2, border_radius=6)

        lines = self._get_label_lines()
        if not lines:
            return
        total_h = sum(line.get_height() for line in lines)
        cursor_y = self.rect.y + (self.rect.height - total_h) // 2 + (1 if self.pressed else 0)
        for line_surf in lines:
            draw_x = self.rect.x + (self.rect.width - line_surf.get_width()) // 2
            surface.blit(line_surf, (draw_x, cursor_y))
            cursor_y += line_surf.get_height()

    def _select_panel(self) -> NineSlicePanel:
        if not self.enabled:
            return self.textures.disabled or self.textures.normal
        if self.pressed:
            return self.textures.pressed
        if self.hovered or self.focused:
            return self.textures.hover
        return self.textures.normal

    def _get_label_lines(self) -> list[pygame.Surface]:
        key = (self.label, self.rect.width, self.rect.height, self.enabled)
        if self._cached_label_key == key:
            return self._label_lines
        color = (245, 248, 255) if self.enabled else (140, 148, 168)
        self._label_lines = fit_to_box(
            self.label,
            self.font_factory,
            max_width=self.rect.width - 20,
            max_height=self.rect.height - 10,
            start_size=self.font_size,
            min_size=11,
            color=color,
        )
        self._cached_label_key = key
        return self._label_lines
