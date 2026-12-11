from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_BEAT_AUTO_DURATION_SEC = 1.8
DEFAULT_SKIPPABLE_SEC = 1.0
DEFAULT_DURATION_TAIL_SEC = 0.5


@dataclass(frozen=True)
class CutsceneCue:
    """Timed cutscene event cue or dialogue beat."""

    cue_id: str
    at_seconds: float
    speaker: str = ""
    portrait: str = ""
    text: str = ""
    requires_manual_advance: bool = False


@dataclass
class ManualAdvanceGate:
    """Enforces minimum readability before allowing dismissal of key dialogue."""

    cue_id: str
    speaker: str
    text: str
    minimum_read_seconds: float = 1.0
    active: bool = False
    elapsed: float = 0.0

    def trigger(self) -> None:
        self.active = True
        self.elapsed = 0.0

    def advance(self, dt: float) -> None:
        if self.active:
            self.elapsed += max(0.0, dt)

    def can_dismiss(self) -> bool:
        return self.active and self.elapsed >= self.minimum_read_seconds

    def dismiss(self) -> bool:
        if not self.can_dismiss():
            return False
        self.active = False
        return True


@dataclass
class CutsceneTimeline:
    """Deterministic storyboard/cue runner preserving post-gate rhythm invariants."""

    sequence_id: str
    duration_seconds: float
    skippable_after_seconds: float
    final_event: str
    cues: tuple[CutsceneCue, ...]
    gate: ManualAdvanceGate | None = None
    elapsed: float = 0.0
    triggered_cues: list[str] = field(default_factory=list)
    finished: bool = False

    def advance(self, dt: float) -> list[CutsceneCue]:
        if self.finished:
            return []
        if self.gate is not None and self.gate.active:
            self.gate.advance(dt)
            return []

        self.elapsed += max(0.0, dt)
        newly_fired: list[CutsceneCue] = []
        for cue in self.cues:
            if cue.cue_id not in self.triggered_cues and self.elapsed >= cue.at_seconds:
                self.triggered_cues.append(cue.cue_id)
                newly_fired.append(cue)
                if self.gate is not None and cue.cue_id == self.gate.cue_id:
                    self.gate.trigger()
                    # Halt same-frame cue cascade so post-gate cues (+0.01s) wait for dismiss().
                    return newly_fired

        if self.elapsed >= self.duration_seconds:
            self.finished = True
        return newly_fired

    def dismiss_gate(self) -> bool:
        return self.gate is not None and self.gate.dismiss()

    def can_skip(self) -> bool:
        return self.elapsed >= self.skippable_after_seconds and not self.finished

    def skip(self) -> bool:
        if not self.can_skip():
            return False
        for cue in self.cues:
            if cue.cue_id not in self.triggered_cues:
                self.triggered_cues.append(cue.cue_id)
        if self.gate is not None:
            self.gate.active = False
        self.elapsed = self.duration_seconds
        self.finished = True
        return True


def _parse_cues_block(raw_cues: list[Any]) -> list[CutsceneCue]:
    cues: list[CutsceneCue] = []
    for entry in raw_cues:
        if isinstance(entry, dict):
            cues.append(
                CutsceneCue(
                    cue_id=str(entry["id"]),
                    at_seconds=float(entry.get("atSeconds", 0.0)),
                )
            )
    return cues


def _resolve_participant_names(raw_participants: Any) -> dict[str, str]:
    if not isinstance(raw_participants, dict):
        return {}
    names: dict[str, str] = {}
    for key, meta in raw_participants.items():
        if isinstance(meta, dict) and isinstance(meta.get("displayName"), str):
            names[key] = meta["displayName"]
    return names


def _parse_beats_block(
    raw_beats: list[Any],
    participant_names: dict[str, str],
) -> list[CutsceneCue]:
    cues: list[CutsceneCue] = []
    cursor = 0.0
    for idx, entry in enumerate(raw_beats):
        if not isinstance(entry, dict):
            continue
        beat_id = str(entry.get("id", f"beat_{idx}"))
        at_sec = float(entry["atSeconds"]) if "atSeconds" in entry else cursor
        lines = entry.get("lines")
        if isinstance(lines, list) and lines:
            for line_idx, line in enumerate(lines):
                if isinstance(line, dict):
                    speaker_key = str(line.get("speaker", ""))
                    speaker_name = participant_names.get(speaker_key, speaker_key)
                    cues.append(
                        CutsceneCue(
                            cue_id=str(line.get("id", f"{beat_id}_{line_idx}")),
                            at_seconds=at_sec + line_idx * 0.05,
                            speaker=speaker_name,
                            portrait=str(line.get("portrait") or ""),
                            text=str(line.get("text", "")),
                            requires_manual_advance=True,
                        )
                    )
            cursor = at_sec + max(1, len(lines)) * 1.2
        else:
            dur = float(
                entry.get(
                    "autoDurationSeconds",
                    entry.get("durationSeconds", DEFAULT_BEAT_AUTO_DURATION_SEC),
                )
            )
            cues.append(CutsceneCue(cue_id=beat_id, at_seconds=at_sec))
            cursor = at_sec + dur
    return cues


def load_cutscene_timeline(cutscene_path: Path) -> CutsceneTimeline:
    """Parse cues or dialogue beats contracts from data/cutscene-*.json."""
    raw = json.loads(cutscene_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid cutscene contract at {cutscene_path}")

    seq_id = str(raw["sequenceId"])
    skippable = float(raw.get("skippableAfterSeconds", DEFAULT_SKIPPABLE_SEC))
    final_event = str(raw.get("finalEvent", ""))

    if isinstance(raw.get("cues"), list):
        cues = _parse_cues_block(raw["cues"])
    elif isinstance(raw.get("beats"), list):
        names = _resolve_participant_names(raw.get("participants"))
        cues = _parse_beats_block(raw["beats"], names)
    else:
        raise ValueError(f"Missing cues/beats in {cutscene_path}")

    default_dur = (cues[-1].at_seconds + DEFAULT_DURATION_TAIL_SEC) if cues else 3.0
    duration = float(raw.get("durationSeconds", default_dur))

    gate: ManualAdvanceGate | None = None
    manual_cue = (
        str(raw["rhythmContract"].get("manualGateCue", ""))
        if isinstance(raw.get("rhythmContract"), dict)
        else ""
    )
    if manual_cue and isinstance(raw.get("analysis"), dict):
        analysis = raw["analysis"]
        gate = ManualAdvanceGate(
            cue_id=manual_cue,
            speaker=str(analysis.get("speaker", "Grande Sabio")),
            text=str(analysis.get("text", "")),
            minimum_read_seconds=float(analysis.get("minimumReadSeconds", 1.0)),
        )

    return CutsceneTimeline(
        sequence_id=seq_id,
        duration_seconds=duration,
        skippable_after_seconds=skippable,
        final_event=final_event,
        cues=tuple(sorted(cues, key=lambda item: item.at_seconds)),
        gate=gate,
    )
