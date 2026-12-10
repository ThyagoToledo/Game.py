from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from src.engine.ui_widgets import FontFactory


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    radius: int
    color: tuple[int, int, int]
    lifetime: float
    remaining: float


@dataclass
class FloatingText:
    x: float
    y: float
    vy: float
    surface: pygame.Surface
    lifetime: float
    remaining: float


class ParticleSystem:
    """Lightweight particle burst and floating combat/pickup text renderer."""

    def __init__(self, font_factory: FontFactory) -> None:
        self.font_factory = font_factory
        self.particles: list[Particle] = []
        self.texts: list[FloatingText] = []

    def emit_burst(
        self,
        x: float,
        y: float,
        color: tuple[int, int, int] = (120, 225, 255),
        count: int = 12,
        speed: float = 85.0,
        lifetime: float = 0.5,
    ) -> None:
        for _ in range(count):
            angle = random.uniform(0.0, math.tau)
            mag = random.uniform(speed * 0.35, speed)
            self.particles.append(
                Particle(
                    x=x,
                    y=y,
                    vx=math.cos(angle) * mag,
                    vy=math.sin(angle) * mag,
                    radius=random.randint(2, 4),
                    color=color,
                    lifetime=lifetime,
                    remaining=lifetime,
                )
            )

    def emit_text(
        self,
        x: float,
        y: float,
        text: str,
        color: tuple[int, int, int] = (255, 228, 120),
        size: int = 16,
        lifetime: float = 0.9,
    ) -> None:
        font = self.font_factory(size)
        surf = font.render(text, True, color)
        self.texts.append(
            FloatingText(
                x=x,
                y=y,
                vy=-36.0,
                surface=surf,
                lifetime=lifetime,
                remaining=lifetime,
            )
        )

    def clear(self) -> None:
        self.particles.clear()
        self.texts.clear()

    def update(self, dt: float) -> None:
        alive_particles: list[Particle] = []
        for p in self.particles:
            p.remaining -= dt
            if p.remaining <= 0.0:
                continue
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.vx *= max(0.0, 1.0 - 2.4 * dt)
            p.vy *= max(0.0, 1.0 - 2.4 * dt)
            alive_particles.append(p)
        self.particles = alive_particles

        alive_texts: list[FloatingText] = []
        for item in self.texts:
            item.remaining -= dt
            if item.remaining <= 0.0:
                continue
            item.y += item.vy * dt
            alive_texts.append(item)
        self.texts = alive_texts

    def draw(self, surface: pygame.Surface, camera_offset: tuple[int, int] = (0, 0)) -> None:
        ox, oy = camera_offset
        for p in self.particles:
            ratio = max(0.0, p.remaining / max(0.001, p.lifetime))
            radius = max(1, int(round(p.radius * ratio)))
            pos = (int(round(p.x)) - ox, int(round(p.y)) - oy)
            pygame.draw.circle(surface, p.color, pos, radius)

        for item in self.texts:
            ratio = max(0.0, min(1.0, item.remaining / max(0.001, item.lifetime)))
            item.surface.set_alpha(int(255 * ratio))
            draw_x = int(round(item.x)) - ox - item.surface.get_width() // 2
            draw_y = int(round(item.y)) - oy
            surface.blit(item.surface, (draw_x, draw_y))
