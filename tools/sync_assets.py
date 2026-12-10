from __future__ import annotations

import argparse
import io
import json
import logging
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("gamepy.sync_assets")

GAMEPY_ROOT = Path(__file__).resolve().parent.parent
SOURCE_PROJECT_ENV_VAR = "TENSURA_SOURCE_PROJECT"

EXCLUDED_ASSET_DIRS = {"source", "music", "sounds"}
INTERMEDIATE_SUFFIXES = ("_sheet_alpha.png", "_runtime_sheet.png", "_runtime_sheet_v1.png")
# Unreferenced duplicate sheets kept out of the web bundle while preserving individual frames.
REDUNDANT_EXACT_NAMES = {
    "predator_veldora_sheet.png",
    "battle_predator_sheet.png",
}
QUANTIZE_SPRITE_SUBDIRS = ("backgrounds", "cutscenes", "vfx", "portraits")
QUANTIZE_MIN_BYTES = 32 * 1024


@dataclass(frozen=True)
class SyncStats:
    """Summary counters returned by runtime asset synchronization."""

    copied: int
    skipped: int
    quantized: int
    bytes_before: int
    bytes_after: int


def resolve_source_project(cli_source: str | None) -> Path:
    """Resolve source TensuraGame/project directory from CLI flag or environment variable."""
    raw = cli_source or os.environ.get(SOURCE_PROJECT_ENV_VAR, "").strip()
    if not raw:
        raise ValueError(
            f"Source directory not provided. Pass --source <path> or set {SOURCE_PROJECT_ENV_VAR}."
        )
    return Path(raw).expanduser().resolve()


def collect_json_asset_refs(data_dir: Path) -> set[str]:
    """Collect all asset paths declared across the JSON data contracts."""
    refs: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            normalized = value.replace("\\", "/")
            if normalized.startswith("assets/"):
                refs.add(normalized)

    for json_path in sorted(data_dir.glob("*.json")):
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        walk(payload)
    return refs


def should_skip_asset(rel_asset_path: str, file_name: str, json_refs: set[str]) -> bool:
    """Return True for unreferenced preview GIFs or redundant intermediate sheets."""
    if rel_asset_path in json_refs:
        return False
    lower = rel_asset_path.lower()
    if file_name.lower() in REDUNDANT_EXACT_NAMES or lower.endswith(".gif"):
        return True
    if "_sheet_alpha" in lower and lower.endswith(".png"):
        return True
    return any(lower.endswith(suffix) for suffix in INTERMEDIATE_SUFFIXES)


def should_quantize_png(rel_from_assets: str, orig_size: int) -> bool:
    """Quantize large PNGs in backgrounds, cutscenes, VFX, and portraits to 256-color RGBA."""
    if orig_size <= QUANTIZE_MIN_BYTES:
        return False
    return any(rel_from_assets.startswith(f"sprites/{sub}/") for sub in QUANTIZE_SPRITE_SUBDIRS)


def _encode_png(orig_bytes: bytes, quantize: bool) -> bytes:
    with Image.open(io.BytesIO(orig_bytes)) as img:
        buf = io.BytesIO()
        if not quantize:
            img.save(buf, format="PNG", optimize=True)
            return buf.getvalue()
        rgba = img.convert("RGBA")
        quantized = rgba.quantize(
            colors=256,
            method=Image.Quantize.FASTOCTREE,
            dither=Image.Dither.NONE,
        )
        quantized.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def optimize_and_copy_png(src: Path, dst: Path, quantize: bool) -> tuple[int, int]:
    """Optimize a PNG atomically, optionally quantizing to 256-color RGBA if smaller."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    orig_bytes = src.read_bytes()
    orig_size = len(orig_bytes)
    best_bytes = orig_bytes

    try:
        candidate = _encode_png(orig_bytes, quantize)
        if len(candidate) < len(best_bytes):
            best_bytes = candidate
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        LOGGER.warning("PNG optimization skipped for %s (%s); keeping original.", src.name, exc)

    tmp_dst = dst.with_suffix(".tmp.png")
    tmp_dst.write_bytes(best_bytes)
    os.replace(tmp_dst, dst)
    return orig_size, len(best_bytes)


def copy_data(src_data: Path, dst_data: Path) -> int:
    dst_data.mkdir(parents=True, exist_ok=True)
    count = 0
    for item in sorted(src_data.glob("*.json")):
        shutil.copy2(item, dst_data / item.name)
        count += 1
    return count


def copy_bundled_font(dst_fonts: Path) -> Path:
    """Copy pygame-ce's freesansbold.ttf so WebAssembly builds have full PT-BR glyph support."""
    import pygame

    pkg_dir = Path(pygame.__file__).resolve().parent
    src_font = pkg_dir / "freesansbold.ttf"
    if not src_font.is_file():
        raise FileNotFoundError(f"freesansbold.ttf not found in {pkg_dir}")
    dst_fonts.mkdir(parents=True, exist_ok=True)
    dst_font = dst_fonts / "freesansbold.ttf"
    shutil.copy2(src_font, dst_font)
    return dst_font


def iter_source_assets(src_assets: Path) -> Iterable[Path]:
    for path in sorted(src_assets.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src_assets)
        if rel.parts and rel.parts[0] in EXCLUDED_ASSET_DIRS:
            continue
        yield path


def _clean_runtime_asset_dirs(dst_assets: Path) -> None:
    # Remove stale sprites/UI from previous syncs so excluded files do not linger.
    for clean_sub in ("sprites", "animations", "tilesets", "ui"):
        target = dst_assets / clean_sub
        if target.exists():
            shutil.rmtree(target)


def _sync_runtime_assets(
    src_assets: Path,
    dst_assets: Path,
    json_refs: set[str],
) -> SyncStats:
    copied = 0
    skipped = 0
    quantized = 0
    bytes_before = 0
    bytes_after = 0

    for src_file in iter_source_assets(src_assets):
        rel_asset_path = src_file.relative_to(src_assets).as_posix()
        if should_skip_asset(f"assets/{rel_asset_path}", src_file.name, json_refs):
            skipped += 1
            continue

        dst_file = dst_assets / rel_asset_path
        if src_file.suffix.lower() != ".png":
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            size = src_file.stat().st_size
            bytes_before += size
            bytes_after += size
            copied += 1
            continue

        orig_size = src_file.stat().st_size
        do_quantize = should_quantize_png(rel_asset_path, orig_size)
        b_before, b_after = optimize_and_copy_png(src_file, dst_file, quantize=do_quantize)
        if do_quantize and b_after < b_before:
            quantized += 1
        bytes_before += b_before
        bytes_after += b_after
        copied += 1

    return SyncStats(
        copied=copied,
        skipped=skipped,
        quantized=quantized,
        bytes_before=bytes_before,
        bytes_after=bytes_after,
    )


def sync_all(source_project: Path, gamepy_root: Path = GAMEPY_ROOT) -> int:
    """Synchronize data JSONs and optimized runtime assets from TensuraGame into GamePy."""
    src_data = source_project / "data"
    src_assets = source_project / "assets"
    if not src_data.is_dir() or not src_assets.is_dir():
        LOGGER.error("Invalid source project directory: %s", source_project)
        return 1

    dst_data = gamepy_root / "data"
    dst_assets = gamepy_root / "assets"
    _clean_runtime_asset_dirs(dst_assets)

    json_count = copy_data(src_data, dst_data)
    json_refs = collect_json_asset_refs(dst_data)
    stats = _sync_runtime_assets(src_assets, dst_assets, json_refs)
    font_path = copy_bundled_font(dst_assets / "fonts")

    saved_mb = (stats.bytes_before - stats.bytes_after) / (1024 * 1024)
    total_assets_mb = sum(
        p.stat().st_size for p in dst_assets.rglob("*") if p.is_file()
    ) / (1024 * 1024)
    total_data_mb = sum(
        p.stat().st_size for p in dst_data.rglob("*") if p.is_file()
    ) / (1024 * 1024)

    print(f"Copied JSON contracts: {json_count}")
    print(f"Copied assets: {stats.copied} | Skipped redundant/intermediate: {stats.skipped}")
    print(f"Quantized PNGs (256 RGBA): {stats.quantized} | Total PNG savings: {saved_mb:.2f} MB")
    print(f"Font synced: {font_path.relative_to(gamepy_root).as_posix()}")
    print(f"Total assets (with OGG audio): {total_assets_mb:.2f} MB | data: {total_data_mb:.2f} MB")
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync TensuraGame data and runtime assets.")
    parser.add_argument(
        "--source",
        help=f"Path to TensuraGame/project (or set {SOURCE_PROJECT_ENV_VAR}).",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    try:
        source_dir = resolve_source_project(args.source)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        raise SystemExit(1) from exc
    raise SystemExit(sync_all(source_dir))
