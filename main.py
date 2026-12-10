from __future__ import annotations

import json
import logging
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "emscripten":
    import pygbag.aio as asyncio  # type: ignore[import-not-found]
else:
    import asyncio

import pygame

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("gamepy.main")

VIRTUAL_WIDTH = 960
VIRTUAL_HEIGHT = 540
TARGET_FPS = 60
PLAYER_SPEED = 180.0
PLAYER_SIZE = 32
DIAGONAL_NORMALIZATION = math.sqrt(0.5)
STEP_SFX_INTERVAL_SEC = 0.28
STEP_SFX_IDLE_PRIMED_SEC = 0.20
ANIM_FRAME_SEC = 0.20
AUTOSAVE_INTERVAL_SEC = 1.50
STEP_SFX_VOLUME = 0.55
CHIME_SFX_VOLUME = 0.65

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
DATA_DIR = BASE_DIR / "data"
SAVES_DIR = BASE_DIR / "saves"
PROBE_SAVE_PATH = SAVES_DIR / "probe_save.json"


@dataclass(frozen=True)
class AreaMapLayout:
    """Minimal collision and spawn contract loaded from cave-seal-map.json."""

    width: int
    height: int
    spawn: tuple[int, int]
    walls: tuple[pygame.Rect, ...]


@dataclass
class ProbeSaveState:
    """Persistent probe state used to verify IndexedDB save sync in Pygbag."""

    visits: int
    x: int
    y: int

    def to_dict(self) -> dict[str, int]:
        return {"visits": self.visits, "x": self.x, "y": self.y}


def _parse_wall_rect(wall_entry: dict[str, int], cell: int) -> pygame.Rect:
    return pygame.Rect(
        int(wall_entry["col0"]) * cell,
        int(wall_entry["row0"]) * cell,
        (int(wall_entry["col1"]) - int(wall_entry["col0"]) + 1) * cell,
        (int(wall_entry["row1"]) - int(wall_entry["row0"]) + 1) * cell,
    )


def load_cave_awakening(data_dir: Path = DATA_DIR) -> AreaMapLayout:
    """Load the cave_awakening bounds, spawn point, and wall colliders."""
    map_path = data_dir / "cave-seal-map.json"
    if not map_path.is_file():
        raise FileNotFoundError(
            f"Map file not found: {map_path}. Run tools/sync_assets.py before launching."
        )

    payload = json.loads(map_path.read_text(encoding="utf-8"))
    for area in payload.get("areas", []):
        if area.get("id") != "cave_awakening":
            continue
        cell = int(area["cellSize"])
        walls = tuple(_parse_wall_rect(entry, cell) for entry in area.get("walls", []))
        return AreaMapLayout(
            width=int(area["cols"]) * cell,
            height=int(area["rows"]) * cell,
            spawn=(int(area["spawnX"]), int(area["spawnY"])),
            walls=walls,
        )

    raise ValueError(f"Area 'cave_awakening' missing from {map_path}.")


def _strict_int(value: object, fallback: int) -> int:
    # Reject booleans explicitly because bool is a subclass of int in Python.
    if isinstance(value, bool):
        raise TypeError("Boolean value is not valid where integer is expected.")
    if value is None:
        return fallback
    return int(value)  # type: ignore[arg-type]


def load_probe_save(
    default_spawn: tuple[int, int],
    save_path: Path = PROBE_SAVE_PATH,
) -> ProbeSaveState:
    """Load probe save JSON, falling back to initial spawn if missing or corrupted."""
    if not save_path.is_file():
        return ProbeSaveState(visits=0, x=default_spawn[0], y=default_spawn[1])

    try:
        raw = json.loads(save_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise TypeError("Probe save root must be a JSON object.")
        return ProbeSaveState(
            visits=_strict_int(raw.get("visits"), 0),
            x=_strict_int(raw.get("x"), default_spawn[0]),
            y=_strict_int(raw.get("y"), default_spawn[1]),
        )
    except (OSError, ValueError, TypeError) as exc:
        LOGGER.warning("Corrupted or unreadable probe save at %s (%s); resetting.", save_path, exc)
        return ProbeSaveState(visits=0, x=default_spawn[0], y=default_spawn[1])


def write_probe_save(state: ProbeSaveState, save_path: Path = PROBE_SAVE_PATH) -> None:
    """Atomically write probe save JSON and trigger browser IndexedDB sync when on web."""
    save_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = save_path.with_suffix(".tmp.json")
    tmp_path.write_text(json.dumps(state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, save_path)

    if sys.platform != "emscripten":
        return

    # Pygbag 0.9.3 keeps saves in MEMFS; tools/pygbag_default.tmpl exposes tensuraIdbSync.
    try:
        import platform

        platform.window.tensuraIdbSync(save_path.parent.as_posix())
    except Exception as exc:
        LOGGER.warning("IndexedDB sync callback unavailable: %s", exc)


def move_with_walls(
    x: float,
    y: float,
    dx: float,
    dy: float,
    layout: AreaMapLayout,
) -> tuple[float, float]:
    """Resolve axis-separated AABB movement against map bounds and wall colliders."""
    rect = pygame.Rect(int(round(x)), int(round(y)), PLAYER_SIZE, PLAYER_SIZE)
    if dx != 0.0:
        next_x = max(0.0, min(float(layout.width - PLAYER_SIZE), x + dx))
        candidate = pygame.Rect(int(round(next_x)), rect.y, PLAYER_SIZE, PLAYER_SIZE)
        if not any(candidate.colliderect(wall_rect) for wall_rect in layout.walls):
            x = next_x
            rect.x = int(round(x))
    if dy != 0.0:
        next_y = max(0.0, min(float(layout.height - PLAYER_SIZE), y + dy))
        candidate = pygame.Rect(rect.x, int(round(next_y)), PLAYER_SIZE, PLAYER_SIZE)
        if not any(candidate.colliderect(wall_rect) for wall_rect in layout.walls):
            y = next_y
    return x, y


class CaveProbeApp:
    """Stage 0B minimal playable probe verifying movement, OGG audio, and IndexedDB saves."""

    def __init__(self, screen: pygame.Surface, save_path: Path = PROBE_SAVE_PATH) -> None:
        self.screen = screen
        self.save_path = save_path
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font((ASSETS_DIR / "fonts" / "freesansbold.ttf").as_posix(), 18)
        self.small_font = pygame.font.Font(
            (ASSETS_DIR / "fonts" / "freesansbold.ttf").as_posix(), 14
        )
        self.layout = load_cave_awakening()
        self.bg_surface = pygame.image.load(
            (
                ASSETS_DIR / "sprites" / "backgrounds" / "cave_awakening_expanded_background_v3.png"
            ).as_posix()
        ).convert()
        self.slime_frames = [
            pygame.image.load(
                (ASSETS_DIR / "sprites" / f"rimuru_slime_0{i}.png").as_posix()
            ).convert_alpha()
            for i in range(1, 5)
        ]
        self.hud_bg = pygame.Surface((VIRTUAL_WIDTH - 24, 62), pygame.SRCALPHA)
        self.hud_bg.fill((10, 14, 28, 190))

        self.save_state = load_probe_save(self.layout.spawn, self.save_path)
        self.save_state.visits += 1
        write_probe_save(self.save_state, self.save_path)

        self.player_x = float(self.save_state.x)
        self.player_y = float(self.save_state.y)
        self._clamp_spawn_out_of_walls()
        self._last_saved_pos = (int(round(self.player_x)), int(round(self.player_y)))

        self.audio_unlocked = False
        self.audio_error = ""
        self.step_sfx: pygame.mixer.Sound | None = None
        self.chime_sfx: pygame.mixer.Sound | None = None
        self.anim_timer = 0.0
        self.step_timer = STEP_SFX_IDLE_PRIMED_SEC
        self.save_timer = 0.0
        self.frame_index = 0
        self.running = True

    def _clamp_spawn_out_of_walls(self) -> None:
        player_rect = pygame.Rect(
            int(round(self.player_x)), int(round(self.player_y)), PLAYER_SIZE, PLAYER_SIZE
        )
        if any(player_rect.colliderect(wall_rect) for wall_rect in self.layout.walls):
            self.player_x = float(self.layout.spawn[0])
            self.player_y = float(self.layout.spawn[1])

    def unlock_audio(self) -> None:
        if self.audio_unlocked or self.audio_error:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            self.step_sfx = pygame.mixer.Sound(
                (ASSETS_DIR / "sounds" / "slime_step_wet_01.ogg").as_posix()
            )
            self.chime_sfx = pygame.mixer.Sound(
                (ASSETS_DIR / "sounds" / "magicule_collect_soft.ogg").as_posix()
            )
            self.step_sfx.set_volume(STEP_SFX_VOLUME)
            self.chime_sfx.set_volume(CHIME_SFX_VOLUME)
            self.audio_unlocked = True
        except pygame.error as exc:
            self.audio_error = f"Audio indisponivel ({exc})"
            LOGGER.warning("Failed to initialize mixer/OGG audio: %s", exc)

    def _handle_keydown(self, key: int) -> None:
        if key not in (pygame.K_SPACE, pygame.K_e):
            return
        if self.chime_sfx is not None:
            self.chime_sfx.play()
        self.persist_position()

    def handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue
            if event.type not in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                continue
            self.unlock_audio()
            if event.type == pygame.KEYDOWN:
                self._handle_keydown(event.key)

    def persist_position(self) -> None:
        pos = (int(round(self.player_x)), int(round(self.player_y)))
        self.save_state.x, self.save_state.y = pos
        write_probe_save(self.save_state, self.save_path)
        self._last_saved_pos = pos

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
        if self.step_sfx is not None:
            self.step_sfx.play()

    def update(self, dt: float) -> None:
        keys = pygame.key.get_pressed()
        vx = float(
            (keys[pygame.K_RIGHT] or keys[pygame.K_d])
            - (keys[pygame.K_LEFT] or keys[pygame.K_a])
        )
        vy = float(
            (keys[pygame.K_DOWN] or keys[pygame.K_s])
            - (keys[pygame.K_UP] or keys[pygame.K_w])
        )
        moving = vx != 0.0 or vy != 0.0

        if moving:
            self._advance_movement(vx, vy, dt)
        else:
            self.step_timer = STEP_SFX_IDLE_PRIMED_SEC

        self.anim_timer += dt * (2.0 if moving else 1.0)
        if self.anim_timer >= ANIM_FRAME_SEC:
            self.anim_timer = 0.0
            self.frame_index = (self.frame_index + 1) % len(self.slime_frames)

        self.save_timer += dt
        if self.save_timer < AUTOSAVE_INTERVAL_SEC:
            return
        self.save_timer = 0.0
        current_pos = (int(round(self.player_x)), int(round(self.player_y)))
        if current_pos != self._last_saved_pos:
            self.persist_position()

    def render(self) -> None:
        half_w = VIRTUAL_WIDTH // 2
        half_h = VIRTUAL_HEIGHT // 2
        cam_x = max(0, min(self.layout.width - VIRTUAL_WIDTH, int(round(self.player_x)) - half_w))
        cam_y = max(
            0, min(self.layout.height - VIRTUAL_HEIGHT, int(round(self.player_y)) - half_h)
        )

        self.screen.fill((12, 16, 32))
        self.screen.blit(self.bg_surface, (-cam_x, -cam_y))

        sprite = self.slime_frames[self.frame_index]
        draw_x = int(round(self.player_x)) - cam_x - (sprite.get_width() - PLAYER_SIZE) // 2
        draw_y = int(round(self.player_y)) - cam_y - (sprite.get_height() - PLAYER_SIZE) // 2
        self.screen.blit(sprite, (draw_x, draw_y))
        self.screen.blit(self.hud_bg, (12, 10))

        if self.audio_error:
            audio_status = self.audio_error
        elif self.audio_unlocked:
            audio_status = "Audio: OK"
        else:
            audio_status = "Audio: clique ou aperte tecla"

        line1 = (
            f"Visitas salvas: {self.save_state.visits}  |  "
            f"Pos: ({int(round(self.player_x))}, {int(round(self.player_y))})  |  "
            f"FPS: {self.clock.get_fps():.0f}  |  {audio_status}"
        )
        line2 = (
            f"WASD/Setas: mover  |  ESPACO/E: chime + salvar  |  "
            f"Plataforma: {sys.platform}"
        )
        self.screen.blit(self.font.render(line1, True, (240, 245, 255)), (22, 16))
        self.screen.blit(self.small_font.render(line2, True, (170, 210, 255)), (22, 44))
        pygame.display.flip()

    async def run(self) -> None:
        # In Emscripten/Pygbag, browser requestAnimationFrame paces frames via asyncio.sleep(0);
        # passing TARGET_FPS to clock.tick() on web causes double-throttling.
        tick_fps = 0 if sys.platform == "emscripten" else TARGET_FPS
        while self.running:
            dt = min(self.clock.tick(tick_fps) / 1000.0, 0.05)
            self.handle_events()
            self.update(dt)
            self.render()
            await asyncio.sleep(0)
        self.persist_position()


async def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
    pygame.display.set_caption("TensuraGame - GamePy (Estagio 0B)")
    try:
        app = CaveProbeApp(screen)
        await app.run()
    finally:
        pygame.quit()


if __name__ == "__main__":
    asyncio.run(main())
