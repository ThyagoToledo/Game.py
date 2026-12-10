from __future__ import annotations

import math
import random


class CameraController:
    """2D viewport camera with smooth lerp tracking, bounds clamping, and screen shake."""

    def __init__(
        self,
        view_width: int,
        view_height: int,
        world_width: int = 0,
        world_height: int = 0,
    ) -> None:
        self.view_width = view_width
        self.view_height = view_height
        self.world_width = max(view_width, world_width or view_width)
        self.world_height = max(view_height, world_height or view_height)
        self.x = 0.0
        self.y = 0.0
        self._shake_intensity = 0.0
        self._shake_duration = 0.0
        self._shake_remaining = 0.0

    def set_world_bounds(self, world_width: int, world_height: int) -> None:
        self.world_width = max(self.view_width, world_width)
        self.world_height = max(self.view_height, world_height)
        self._clamp()

    def snap_to(self, target_x: float, target_y: float) -> None:
        self.x = target_x - self.view_width / 2.0
        self.y = target_y - self.view_height / 2.0
        self._clamp()

    def follow(self, target_x: float, target_y: float, dt: float, smoothing: float = 8.0) -> None:
        desired_x = target_x - self.view_width / 2.0
        desired_y = target_y - self.view_height / 2.0
        factor = 1.0 - math.exp(-max(0.0, smoothing) * max(0.0, dt))
        self.x += (desired_x - self.x) * factor
        self.y += (desired_y - self.y) * factor
        self._clamp()

    def trigger_shake(self, intensity: float, duration: float) -> None:
        if intensity <= 0.0 or duration <= 0.0:
            return
        self._shake_intensity = max(self._shake_intensity, intensity)
        self._shake_duration = max(self._shake_duration, duration)
        self._shake_remaining = max(self._shake_remaining, duration)

    def update(self, dt: float) -> None:
        if self._shake_remaining <= 0.0:
            return
        self._shake_remaining = max(0.0, self._shake_remaining - dt)
        if self._shake_remaining == 0.0:
            self._shake_intensity = 0.0
            self._shake_duration = 0.0

    def get_offset(self) -> tuple[int, int]:
        shake_x = 0
        shake_y = 0
        if self._shake_remaining > 0.0 and self._shake_duration > 0.0:
            ratio = self._shake_remaining / self._shake_duration
            amp = self._shake_intensity * ratio
            shake_x = int(round(random.uniform(-amp, amp)))
            shake_y = int(round(random.uniform(-amp, amp)))
        return int(round(self.x)) + shake_x, int(round(self.y)) + shake_y

    def world_to_screen(self, world_x: float, world_y: float) -> tuple[int, int]:
        ox, oy = self.get_offset()
        return int(round(world_x)) - ox, int(round(world_y)) - oy

    def _clamp(self) -> None:
        max_x = float(max(0, self.world_width - self.view_width))
        max_y = float(max(0, self.world_height - self.view_height))
        self.x = max(0.0, min(max_x, self.x))
        self.y = max(0.0, min(max_y, self.y))
