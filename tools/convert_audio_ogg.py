from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("gamepy.convert_audio")

GAMEPY_ROOT = Path(__file__).resolve().parent.parent
SOURCE_PROJECT_ENV_VAR = "TENSURA_SOURCE_PROJECT"


def resolve_source_project(cli_source: str | None) -> Path:
    """Resolve source TensuraGame/project directory from CLI flag or environment variable."""
    raw = cli_source or os.environ.get(SOURCE_PROJECT_ENV_VAR, "").strip()
    if not raw:
        raise ValueError(
            f"Source directory not provided. Pass --source <path> or set {SOURCE_PROJECT_ENV_VAR}."
        )
    return Path(raw).expanduser().resolve()


def convert_folder(
    ffmpeg_bin: str,
    src_dir: Path,
    dst_dir: Path,
    quality: int,
    mono: bool,
) -> tuple[int, int, int]:
    """Convert all WAV files in src_dir to OGG Vorbis inside dst_dir."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    wav_files = sorted(src_dir.glob("*.wav"))
    bytes_in = 0
    bytes_out = 0

    for wav_path in wav_files:
        ogg_path = dst_dir / f"{wav_path.stem}.ogg"
        cmd = [ffmpeg_bin, "-y", "-loglevel", "error", "-i", str(wav_path)]
        if mono:
            cmd.extend(["-ac", "1"])
        cmd.extend(["-c:a", "libvorbis", "-q:a", str(quality), str(ogg_path)])
        ffmpeg_result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if ffmpeg_result.returncode != 0:
            raise RuntimeError(
                f"Failed to convert {wav_path.name} to OGG: {ffmpeg_result.stderr.strip()}"
            )
        bytes_in += wav_path.stat().st_size
        bytes_out += ogg_path.stat().st_size

    return len(wav_files), bytes_in, bytes_out


def convert_all(source_project: Path, gamepy_root: Path = GAMEPY_ROOT) -> int:
    """Convert all music and sound effect WAVs to OGG for desktop and Pygbag web parity."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        LOGGER.error("ffmpeg not found on PATH. Install ffmpeg to convert WAV assets to OGG.")
        return 1

    src_assets = source_project / "assets"
    if not src_assets.is_dir():
        LOGGER.error("Invalid source assets directory: %s", src_assets)
        return 1

    dst_assets = gamepy_root / "assets"

    music_count, music_bytes_in, music_bytes_out = convert_folder(
        ffmpeg_bin, src_assets / "music", dst_assets / "music", quality=4, mono=False
    )
    sfx_count, sfx_bytes_in, sfx_bytes_out = convert_folder(
        ffmpeg_bin, src_assets / "sounds", dst_assets / "sounds", quality=3, mono=True
    )

    # Guard against leftover WAV files from manual edits or prior runs because Pygbag refuses WAVs.
    leftover_wavs = list(dst_assets.rglob("*.wav"))
    if leftover_wavs:
        LOGGER.error("Residual WAV files found in assets/: %s", len(leftover_wavs))
        return 1

    total_in_mb = (music_bytes_in + sfx_bytes_in) / (1024 * 1024)
    total_out_mb = (music_bytes_out + sfx_bytes_out) / (1024 * 1024)
    print(f"Converted music tracks: {music_count} | sound effects: {sfx_count}")
    print(f"Audio footprint WAV -> OGG: {total_in_mb:.2f} MB -> {total_out_mb:.2f} MB")
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert TensuraGame WAV audio to OGG Vorbis.")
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
    raise SystemExit(convert_all(source_dir))
