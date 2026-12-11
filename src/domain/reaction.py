from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class TimingMode(StrEnum):
    """Reaction window difficulty presets matching battle-dire-wolf-leader.json."""

    STRATEGIC = "strategic"
    WIDE = "wide"
    STORY = "story"

    @property
    def display_label(self) -> str:
        labels = {
            TimingMode.STRATEGIC: "Normal",
            TimingMode.WIDE: "Amplo",
            TimingMode.STORY: "Historia",
        }
        return labels[self]

    @property
    def scale(self) -> float:
        scales = {
            TimingMode.STRATEGIC: 1.0,
            TimingMode.WIDE: 1.6,
            TimingMode.STORY: 0.0,
        }
        return scales[self]

    def next_mode(self) -> TimingMode:
        order = (TimingMode.STRATEGIC, TimingMode.WIDE, TimingMode.STORY)
        return order[(order.index(self) + 1) % len(order)]


class ReactionGrade(StrEnum):
    """Outcome grade for defensive timing reaction windows."""

    PERFECT = "PERFECT"
    GOOD = "GOOD"
    EARLY = "EARLY"
    LATE = "LATE"
    NONE = "NONE"

    @property
    def damage_reduction(self) -> float:
        factors = {
            ReactionGrade.PERFECT: 0.85,
            ReactionGrade.GOOD: 0.55,
            ReactionGrade.EARLY: 0.20,
            ReactionGrade.LATE: 0.20,
            ReactionGrade.NONE: 0.0,
        }
        return factors[self]

    @property
    def morale_shock(self) -> int:
        shocks = {
            ReactionGrade.PERFECT: 18,
            ReactionGrade.GOOD: 9,
            ReactionGrade.EARLY: 0,
            ReactionGrade.LATE: 0,
            ReactionGrade.NONE: 0,
        }
        return shocks[self]


@dataclass
class ReactionWindow:
    """Timed defensive reaction window scaling across Strategic, Wide, and Story modes."""

    telegraph_seconds: float = 1.1
    mode: TimingMode = TimingMode.STRATEGIC
    target_ratio: float = 0.72
    perfect_half_seconds: float = 0.09
    good_half_seconds: float = 0.20
    elapsed: float = 0.0
    active: bool = False
    resolved_grade: ReactionGrade | None = None

    @property
    def duration_seconds(self) -> float:
        if self.mode == TimingMode.STORY:
            return 0.45
        return max(0.35, self.telegraph_seconds * self.mode.scale)

    @property
    def target_seconds(self) -> float:
        return self.duration_seconds * self.target_ratio

    @property
    def progress(self) -> float:
        if self.duration_seconds <= 0.0:
            return 1.0
        return max(0.0, min(1.0, self.elapsed / self.duration_seconds))

    def start(self) -> None:
        self.elapsed = 0.0
        self.active = True
        self.resolved_grade = None

    def advance(self, dt: float) -> ReactionGrade | None:
        if not self.active:
            return self.resolved_grade
        self.elapsed += max(0.0, dt)
        if self.elapsed < self.duration_seconds:
            return None
        # Story mode assists defensively even if the player misses the button timing.
        fallback = ReactionGrade.GOOD if self.mode == TimingMode.STORY else ReactionGrade.NONE
        self.active = False
        self.resolved_grade = fallback
        return fallback

    def submit(self) -> ReactionGrade:
        if not self.active:
            return self.resolved_grade or ReactionGrade.NONE
        self.active = False
        if self.mode == TimingMode.STORY:
            self.resolved_grade = ReactionGrade.PERFECT
            return ReactionGrade.PERFECT

        scale = max(1.0, self.mode.scale)
        perfect_half = self.perfect_half_seconds * scale
        good_half = self.good_half_seconds * scale
        delta = self.elapsed - self.target_seconds

        if abs(delta) <= perfect_half:
            grade = ReactionGrade.PERFECT
        elif abs(delta) <= good_half:
            grade = ReactionGrade.GOOD
        elif delta < 0:
            grade = ReactionGrade.EARLY
        else:
            grade = ReactionGrade.LATE

        self.resolved_grade = grade
        return grade
