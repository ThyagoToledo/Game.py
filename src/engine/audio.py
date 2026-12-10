from __future__ import annotations

import logging
import random
import sys
from collections.abc import Sequence

import pygame

from src.engine.assets import AssetStore, normalize_asset_path

LOGGER = logging.getLogger("gamepy.audio")
MIXER_FREQUENCY = 44100
MIXER_SIZE = -16
MIXER_CHANNELS = 2
# 2048-sample buffer prevents WebAudio underruns/crackling under Pygbag/Emscripten.
MIXER_BUFFER = 2048


class AudioManager:
    """Manages OGG background music, SFX pooling, and browser gesture unlock."""

    def __init__(
        self,
        assets: AssetStore,
        music_volume: float = 0.65,
        sfx_volume: float = 0.75,
    ) -> None:
        self.assets = assets
        self.music_volume = max(0.0, min(1.0, music_volume))
        self.sfx_volume = max(0.0, min(1.0, sfx_volume))
        self.unlocked = False
        self.is_web = sys.platform == "emscripten"
        self._sounds: dict[str, pygame.mixer.Sound] = {}
        self._current_music: str | None = None
        self._pending_music: tuple[str, int, bool] | None = None

    def unlock(self) -> bool:
        """Initialize mixer on first user gesture and start any queued music track."""
        if self.unlocked:
            return True

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(
                    frequency=MIXER_FREQUENCY,
                    size=MIXER_SIZE,
                    channels=MIXER_CHANNELS,
                    buffer=MIXER_BUFFER,
                )
            pygame.mixer.music.set_volume(self.music_volume)
            self.unlocked = True
        except pygame.error as exc:
            LOGGER.warning("Mixer unavailable (%s); continuing without audio.", exc)
            return False

        if self._pending_music is not None:
            rel_path, fade_ms, loop = self._pending_music
            self._pending_music = None
            self.play_music(rel_path, fade_ms=fade_ms, loop=loop)
        return True

    def play_music(self, rel_path: str, fade_ms: int = 500, loop: bool = True) -> None:
        normalized = _to_ogg_path(rel_path)
        if self._current_music == normalized and self.unlocked:
            return

        if not self.unlocked:
            self._pending_music = (normalized, fade_ms, loop)
            return

        try:
            music_path = self.assets.resolve(normalized)
            # Stop explicitly before load() rather than fadeout(); calling fadeout() immediately
            # before load()/play() triggers Mix_FadeOutMusic cutoff glitches in SDL2_mixer.
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
            if hasattr(pygame.mixer.music, "unload"):
                pygame.mixer.music.unload()
            pygame.mixer.music.load(music_path.as_posix())
            pygame.mixer.music.set_volume(self.music_volume)
            # SDL2_mixer Mix_FadeInMusic over Emscripten WebAudio can stutter; skip fade on web.
            effective_fade = 0 if self.is_web else fade_ms
            pygame.mixer.music.play(-1 if loop else 0, fade_ms=effective_fade)
            self._current_music = normalized
        except (FileNotFoundError, pygame.error) as exc:
            LOGGER.warning("Failed to play music %s: %s", normalized, exc)

    def stop_music(self, fade_ms: int = 300) -> None:
        self._pending_music = None
        self._current_music = None
        if not self.unlocked:
            return
        try:
            if fade_ms > 0 and not self.is_web:
                pygame.mixer.music.fadeout(fade_ms)
            else:
                pygame.mixer.music.stop()
        except pygame.error as exc:
            LOGGER.warning("Failed to stop music: %s", exc)

    def play_sfx(self, rel_path: str, volume_scale: float = 1.0) -> None:
        if not self.unlocked:
            return
        normalized = _to_ogg_path(rel_path)
        sound = self._load_sfx(normalized)
        if sound is None:
            return
        sound.set_volume(max(0.0, min(1.0, self.sfx_volume * volume_scale)))
        sound.play()

    def play_random_sfx(self, rel_paths: Sequence[str], volume_scale: float = 1.0) -> None:
        if not rel_paths:
            return
        self.play_sfx(random.choice(rel_paths), volume_scale=volume_scale)

    def set_music_volume(self, volume: float) -> None:
        self.music_volume = max(0.0, min(1.0, volume))
        if not self.unlocked:
            return
        try:
            pygame.mixer.music.set_volume(self.music_volume)
        except pygame.error as exc:
            LOGGER.warning("Failed to set music volume: %s", exc)

    def set_sfx_volume(self, volume: float) -> None:
        self.sfx_volume = max(0.0, min(1.0, volume))
        for sound in self._sounds.values():
            sound.set_volume(self.sfx_volume)

    def _load_sfx(self, normalized: str) -> pygame.mixer.Sound | None:
        cached = self._sounds.get(normalized)
        if cached is not None:
            return cached
        try:
            sfx_path = self.assets.resolve(normalized)
            sound = pygame.mixer.Sound(sfx_path.as_posix())
            self._sounds[normalized] = sound
            return sound
        except (FileNotFoundError, pygame.error) as exc:
            LOGGER.warning("Failed to load SFX %s: %s", normalized, exc)
            return None


def _to_ogg_path(rel_path: str) -> str:
    # Original TensuraGame JSONs reference .wav, whereas build tooling converts all audio to .ogg.
    normalized = normalize_asset_path(rel_path)
    if normalized.lower().endswith(".wav"):
        return f"{normalized[:-4]}.ogg"
    return normalized
