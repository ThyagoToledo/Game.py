from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("gamepy.assemble_web")

GAMEPY_ROOT = Path(__file__).resolve().parent.parent
BUILD_WEB_DIR = GAMEPY_ROOT / "build" / "web"
SITE_DIR = GAMEPY_ROOT / "site"
TEMPLATE_PATH = GAMEPY_ROOT / "tools" / "pygbag_default.tmpl"
PYGBAG_MARKER = "pythons.js"
MAX_APK_SIZE_MB = 25.0
SITE_SHELL_FILES = (
    "index.html",
    "save-bridge.js",
    "cutscene.js",
    "slime-fx.js",
    "site.js",
    "style.css",
)


def run_pygbag_build(gamepy_root: Path = GAMEPY_ROOT) -> None:
    """Invoke pygbag --build with the custom IndexedDB-enabled template."""
    build_root = gamepy_root / "build"
    if build_root.exists():
        shutil.rmtree(build_root)
    template = (
        TEMPLATE_PATH
        if gamepy_root == GAMEPY_ROOT
        else gamepy_root / "tools" / "pygbag_default.tmpl"
    )
    cmd = [
        sys.executable,
        "-m",
        "pygbag",
        "--build",
        "--template",
        str(template),
        ".",
    ]
    result = subprocess.run(cmd, cwd=gamepy_root, check=False, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"pygbag --build failed with exit code {result.returncode}")


def assemble_site(
    build_web_dir: Path = BUILD_WEB_DIR,
    site_dir: Path = SITE_DIR,
) -> None:
    """Wrap Pygbag's build/web output with the authored site/ shell (index.html + game.html)."""
    pygbag_index = build_web_dir / "index.html"
    pygbag_game = build_web_dir / "game.html"
    if not build_web_dir.is_dir():
        raise FileNotFoundError(
            f"Build directory not found: {build_web_dir}. Run with --build first."
        )

    # Check PYGBAG_MARKER so re-running assemble_site without --build remains idempotent
    # after index.html has already been replaced by site/index.html.
    if pygbag_index.is_file():
        index_text = pygbag_index.read_text(encoding="utf-8", errors="ignore")
        if PYGBAG_MARKER in index_text:
            shutil.copy2(pygbag_index, pygbag_game)
    if not pygbag_game.is_file():
        raise FileNotFoundError(
            f"Missing Pygbag runtime entry {pygbag_game}. Re-run with --build."
        )

    for filename in SITE_SHELL_FILES:
        src = site_dir / filename
        if not src.is_file():
            raise FileNotFoundError(f"Missing site shell asset: {src}")
        shutil.copy2(src, build_web_dir / filename)

    media_src = site_dir / "media"
    if media_src.is_dir():
        media_dst = build_web_dir / "media"
        if media_dst.exists():
            shutil.rmtree(media_dst)
        shutil.copytree(media_src, media_dst)

    apks = list(build_web_dir.glob("*.apk"))
    if len(apks) != 1:
        raise RuntimeError(f"Expected exactly 1 .apk in {build_web_dir}, found: {apks}")
    apk_mb = apks[0].stat().st_size / (1024 * 1024)
    if apk_mb >= MAX_APK_SIZE_MB:
        raise RuntimeError(
            f"{apks[0].name} exceeds {MAX_APK_SIZE_MB:.0f} MB cap: {apk_mb:.2f} MB"
        )

    LOGGER.info("Assembled web shell in %s (%s = %.2f MB)", build_web_dir, apks[0].name, apk_mb)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Assemble GamePy web shell around Pygbag build.")
    parser.add_argument(
        "--build",
        action="store_true",
        help="Run a clean pygbag --build before copying site/ files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.build:
        run_pygbag_build()
    assemble_site()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
