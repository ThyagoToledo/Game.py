from __future__ import annotations

from pathlib import Path

import pygame

from src.config import BASE_DIR, FONT_REL_PATH


def normalize_asset_path(rel_path: str) -> str:
    """Normalize slash direction and ensure asset paths stay relative to project root."""
    cleaned = rel_path.replace("\\", "/").lstrip("/")
    if not cleaned.startswith(("assets/", "data/")):
        cleaned = f"assets/{cleaned}"
    return cleaned


class AssetStore:
    """Caches loaded surfaces, sliced directional sheets, and TTF fonts."""

    def __init__(self, root_dir: Path = BASE_DIR) -> None:
        self.root_dir = root_dir
        self._surfaces: dict[tuple[str, bool], pygame.Surface] = {}
        self._fonts: dict[tuple[str, int], pygame.font.Font] = {}
        self._sheets: dict[tuple[str, int, int], dict[str, list[pygame.Surface]]] = {}

    def resolve(self, rel_path: str) -> Path:
        normalized = normalize_asset_path(rel_path)
        full_path = self.root_dir / normalized
        if not full_path.is_file():
            raise FileNotFoundError(f"Asset not found: {normalized} (resolved: {full_path})")
        return full_path

    def get_image(self, rel_path: str, alpha: bool = True) -> pygame.Surface:
        normalized = normalize_asset_path(rel_path)
        key = (normalized, alpha)
        cached = self._surfaces.get(key)
        if cached is not None:
            return cached

        full_path = self.resolve(normalized)
        loaded = pygame.image.load(full_path.as_posix())
        converted = loaded.convert_alpha() if alpha else loaded.convert()
        self._surfaces[key] = converted
        return converted

    def get_frames(self, rel_paths: list[str], alpha: bool = True) -> list[pygame.Surface]:
        return [self.get_image(path, alpha=alpha) for path in rel_paths]

    def get_directional_sheet(
        self,
        rel_path: str,
        cols: int = 3,
        rows: int = 4,
    ) -> dict[str, list[pygame.Surface]]:
        """Slice a 3x4 directional spritesheet into down/left/right/up frame lists."""
        normalized = normalize_asset_path(rel_path)
        cache_key = (normalized, cols, rows)
        cached = self._sheets.get(cache_key)
        if cached is not None:
            return cached

        sheet = self.get_image(normalized, alpha=True)
        frame_w = sheet.get_width() // cols
        frame_h = sheet.get_height() // rows
        directions = ("down", "left", "right", "up")
        sliced: dict[str, list[pygame.Surface]] = {}

        for row_idx, direction in enumerate(directions[:rows]):
            frames: list[pygame.Surface] = []
            for col_idx in range(cols):
                rect = pygame.Rect(col_idx * frame_w, row_idx * frame_h, frame_w, frame_h)
                frames.append(sheet.subsurface(rect).copy())
            sliced[direction] = frames

        self._sheets[cache_key] = sliced
        return sliced

    def get_font(self, size: int, rel_path: str = FONT_REL_PATH) -> pygame.font.Font:
        normalized_font = normalize_asset_path(rel_path)
        clamped_size = max(8, int(size))
        cache_key = (normalized_font, clamped_size)
        cached = self._fonts.get(cache_key)
        if cached is not None:
            return cached

        font_path = self.resolve(normalized_font)
        font = pygame.font.Font(font_path.as_posix(), clamped_size)
        self._fonts[cache_key] = font
        return font
