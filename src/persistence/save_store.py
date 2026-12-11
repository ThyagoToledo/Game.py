from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.persistence.migrations import SaveCorruptedError, migrate_save_payload

LOGGER = logging.getLogger("gamepy.persistence.save_store")
VALID_SLOTS = ("autosave", "slot_1", "slot_2", "slot_3")
MAX_SAVE_FILE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class SaveSlotSummary:
    """Lightweight save slot metadata safe to show in TitleScene or menus."""

    slot_name: str
    exists: bool
    arc: str = ""
    area_id: str = ""
    play_seconds: float = 0.0
    corrupted: bool = False


def _reject_non_finite_json(token: str) -> Any:
    raise SaveCorruptedError(f"Non-standard JSON numeric token rejected: {token}")


class SaveStore:
    """Atomic JSON persistence with .bak backup recovery and V1->V2->V3 migration."""

    def __init__(
        self,
        saves_dir: Path,
        on_commit: Callable[[Path], None] | None = None,
    ) -> None:
        self.saves_dir = saves_dir
        self._on_commit = on_commit

    def slot_path(self, slot_name: str) -> Path:
        if not isinstance(slot_name, str) or slot_name not in VALID_SLOTS:
            raise ValueError(f"Invalid save slot '{slot_name}'. Expected one of {VALID_SLOTS}.")
        base_resolved = self.saves_dir.resolve()
        candidate = self.saves_dir / f"{slot_name}.json"
        if candidate.is_symlink():
            raise SaveCorruptedError(f"Symlink save path rejected: {candidate}")
        resolved = candidate.resolve()
        if not resolved.is_relative_to(base_resolved):
            raise SaveCorruptedError(f"Save path escapes base directory: {candidate}")
        return candidate

    def backup_path(self, slot_name: str) -> Path:
        primary = self.slot_path(slot_name)
        backup = primary.with_name(f"{primary.name}.bak")
        if backup.is_symlink():
            raise SaveCorruptedError(f"Symlink backup path rejected: {backup}")
        return backup

    def _read_migrated(self, path: Path) -> tuple[dict[str, Any], bytes]:
        if path.is_symlink():
            raise SaveCorruptedError(f"Symlink save path rejected: {path}")
        size = path.stat().st_size
        if size > MAX_SAVE_FILE_BYTES:
            raise SaveCorruptedError(f"Save file exceeds 2 MB cap ({size} bytes): {path}")
        raw_bytes = path.read_bytes()
        text = raw_bytes.decode("utf-8")
        raw = json.loads(text, parse_constant=_reject_non_finite_json)
        return migrate_save_payload(raw), raw_bytes

    def save_slot(self, slot_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        migrated = migrate_save_payload(payload)
        target = self.slot_path(slot_name)
        backup = self.backup_path(slot_name)
        target.parent.mkdir(parents=True, exist_ok=True)

        if target.is_file():
            try:
                _validated, existing_bytes = self._read_migrated(target)
                _write_atomic_bytes(backup, existing_bytes)
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                RecursionError,
                SaveCorruptedError,
            ) as exc:
                # Preserve the last known-good .bak rather than overwriting it with a bad primary.
                LOGGER.warning(
                    "Skipping invalid primary before overwriting backup (%s): %s", target, exc
                )

        serialized = json.dumps(
            migrated, ensure_ascii=False, indent=2, allow_nan=False
        ).encode("utf-8")
        _write_atomic_bytes(target, serialized)
        if self._on_commit is not None:
            self._on_commit(self.saves_dir)
        return migrated

    def load_slot(self, slot_name: str) -> tuple[dict[str, Any] | None, bool]:
        """Return (migrated_payload, recovered_from_backup). Returns (None, False) if absent."""
        target = self.slot_path(slot_name)
        backup = self.backup_path(slot_name)

        if target.is_file():
            try:
                payload, _bytes = self._read_migrated(target)
                return payload, False
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                RecursionError,
                SaveCorruptedError,
            ) as exc:
                LOGGER.warning(
                    "Primary save %s unreadable/corrupted (%s); trying backup.", target, exc
                )

        if backup.is_file():
            try:
                recovered, _bak_bytes = self._read_migrated(backup)
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                RecursionError,
                SaveCorruptedError,
            ) as exc:
                LOGGER.warning("Backup save %s also corrupted (%s).", backup, exc)
                return None, False

            serialized = json.dumps(
                recovered, ensure_ascii=False, indent=2, allow_nan=False
            ).encode("utf-8")
            try:
                _write_atomic_bytes(target, serialized)
                if self._on_commit is not None:
                    self._on_commit(self.saves_dir)
            except OSError as exc:
                LOGGER.warning(
                    "Recovered backup for %s but could not repair primary: %s", slot_name, exc
                )
            return recovered, True

        return None, False

    def list_slots(self) -> list[SaveSlotSummary]:
        """Inspect slot status read-only without rewriting primary/backup files."""
        summaries: list[SaveSlotSummary] = []
        for slot in VALID_SLOTS:
            target = self.slot_path(slot)
            backup = self.backup_path(slot)
            if not target.is_file() and not backup.is_file():
                summaries.append(SaveSlotSummary(slot_name=slot, exists=False))
                continue

            payload = self._inspect_slot_readonly(target, backup)
            if payload is None:
                summaries.append(SaveSlotSummary(slot_name=slot, exists=True, corrupted=True))
                continue
            campaign = payload.get("campaign", {})
            summaries.append(
                SaveSlotSummary(
                    slot_name=slot,
                    exists=True,
                    arc=str(campaign.get("arc", "")),
                    area_id=str(campaign.get("area_id", "")),
                    play_seconds=float(campaign.get("play_seconds", 0.0)),
                )
            )
        return summaries

    def _inspect_slot_readonly(self, target: Path, backup: Path) -> dict[str, Any] | None:
        for candidate in (target, backup):
            if not candidate.is_file():
                continue
            try:
                payload, _bytes = self._read_migrated(candidate)
                return payload
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                RecursionError,
                SaveCorruptedError,
            ) as exc:
                LOGGER.debug("Slot inspection failed for %s: %s", candidate, exc)
        return None


def _write_atomic_bytes(target: Path, data: bytes) -> None:
    tmp_path = target.with_name(f"{target.name}.tmp")
    if tmp_path.is_symlink():
        raise SaveCorruptedError(f"Symlink temp save path rejected: {tmp_path}")
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.is_symlink() or tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
