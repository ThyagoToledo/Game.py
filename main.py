from __future__ import annotations

import sys

if sys.platform == "emscripten":
    import pygbag.aio as asyncio  # type: ignore[import-not-found]
else:
    import asyncio

import pygame

from src.engine.app import GameApp
from src.engine.audio import MIXER_BUFFER, MIXER_CHANNELS, MIXER_FREQUENCY, MIXER_SIZE
from src.scenes.title_scene import TitleScene


async def main() -> None:
    """Initialize Pygame with WebAudio-safe mixer buffer, run scene stack, and quit cleanly."""
    pygame.mixer.pre_init(
        frequency=MIXER_FREQUENCY,
        size=MIXER_SIZE,
        channels=MIXER_CHANNELS,
        buffer=MIXER_BUFFER,
    )
    pygame.init()
    pygame.display.set_caption("TensuraGame - GamePy")
    try:
        app = GameApp(initial_scene_factory=TitleScene)
        await app.run()
    finally:
        pygame.quit()


if __name__ == "__main__":
    asyncio.run(main())
