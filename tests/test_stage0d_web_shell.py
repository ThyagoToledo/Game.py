from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.config as config_mod
from tools.assemble_web import assemble_site

GAMEPY_ROOT = Path(__file__).resolve().parent.parent


def test_vercel_config_security_headers_and_output_dir() -> None:
    vercel_path = GAMEPY_ROOT / "vercel.json"
    assert vercel_path.is_file()
    payload = json.loads(vercel_path.read_text(encoding="utf-8"))
    assert payload["outputDirectory"] == "build/web"

    header_rules = payload.get("headers", [])
    assert len(header_rules) >= 1
    header_map = {h["key"]: h["value"] for h in header_rules[0]["headers"]}
    assert header_map["X-Content-Type-Options"] == "nosniff"
    assert header_map["X-Frame-Options"] == "SAMEORIGIN"
    assert header_map["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "max-age=63072000" in header_map["Strict-Transport-Security"]
    assert header_map["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    assert "frame-ancestors 'self'" in header_map["Content-Security-Policy"]
    assert "default-src 'self'" in header_rules[1]["headers"][0]["value"]


def test_site_shell_contracts_line_limits_and_no_dom_xss() -> None:
    site_dir = GAMEPY_ROOT / "site"
    html_text = (site_dir / "index.html").read_text(encoding="utf-8")
    bridge_text = (site_dir / "save-bridge.js").read_text(encoding="utf-8")
    cutscene_text = (site_dir / "cutscene.js").read_text(encoding="utf-8")
    slime_fx_text = (site_dir / "slime-fx.js").read_text(encoding="utf-8")
    site_text = (site_dir / "site.js").read_text(encoding="utf-8")
    css_text = (site_dir / "style.css").read_text(encoding="utf-8")

    assert len(bridge_text.splitlines()) < 350
    assert len(cutscene_text.splitlines()) < 350
    assert len(slime_fx_text.splitlines()) < 350
    assert len(site_text.splitlines()) < 350
    assert len(css_text.splitlines()) < 350

    assert 'id="game-frame"' in html_text
    assert 'id="touch-controls"' in html_text
    assert 'id="btn-continue"' in html_text
    assert 'id="btn-export-save"' in html_text
    assert 'id="input-import-save"' in html_text
    assert 'id="btn-fullscreen"' in html_text
    assert 'id="btn-mute"' in html_text
    assert 'id="volume-slider"' in html_text
    assert 'id="start-cutscene"' in html_text
    assert 'id="magicule-canvas"' in html_text
    assert 'id="rimuru-walker"' in html_text
    assert 'src="save-bridge.js"' in html_text
    assert 'src="cutscene.js"' in html_text
    assert 'src="slime-fx.js"' in html_text

    for js_body in (bridge_text, cutscene_text, slime_fx_text, site_text):
        assert "innerHTML" not in js_body
        assert "outerHTML" not in js_body
        assert "eval(" not in js_body

    media_dir = site_dir / "media"
    existing_media = {p.name for p in media_dir.iterdir() if p.is_file()}
    referenced_media: set[str] = set()
    for source_text in (html_text, css_text, slime_fx_text, site_text):
        for ref in re.findall(r"media/([A-Za-z0-9_.-]+)", source_text):
            assert ref in existing_media, f"Missing or case-mismatched media asset: {ref}"
            referenced_media.add(ref)
    assert existing_media == referenced_media

    assert "window.tensuraApi" in site_text
    assert "!gameFrame.contentWindow || event.source !== gameFrame.contentWindow" in site_text
    assert "navigator.storage.persist" in bridge_text
    assert "MAX_IMPORT_BYTES" in bridge_text
    assert "SAFE_FILENAME_RE" in bridge_text
    assert ".touch-controls" in css_text

    tmpl_text = (GAMEPY_ROOT / "tools" / "pygbag_default.tmpl").read_text(encoding="utf-8")
    assert "installTensuraAudioHook" in tmpl_text
    assert "tensuraSetAudio" in tmpl_text
    assert "tensuraMarkGameReady" in tmpl_text
    assert 'fb_width : "960"' in tmpl_text
    assert "object-fit: contain;" in tmpl_text


def test_assemble_site_idempotent_and_enforces_25mb_cap(tmp_path: Path) -> None:
    build_web = tmp_path / "build" / "web"
    build_web.mkdir(parents=True)
    (build_web / "index.html").write_text(
        "<script src='https://pygame-web.github.io/cdn/0.9.3/pythons.js'></script>",
        encoding="utf-8",
    )
    (build_web / "gamepy.apk").write_bytes(b"PK\x03\x04test")

    site_dir = tmp_path / "site"
    shutil.copytree(GAMEPY_ROOT / "site", site_dir)

    assemble_site(build_web_dir=build_web, site_dir=site_dir)
    assert "pythons.js" in (build_web / "game.html").read_text(encoding="utf-8")
    assert 'id="game-frame"' in (build_web / "index.html").read_text(encoding="utf-8")
    assert (build_web / "save-bridge.js").is_file()
    assert (build_web / "cutscene.js").is_file()
    assert (build_web / "slime-fx.js").is_file()
    assert (build_web / "site.js").is_file()
    assert (build_web / "style.css").is_file()
    assert (build_web / "media" / "menu_tempest_keyart_v1.png").is_file()
    assert (build_web / "media" / "rimuru_slime_01.png").is_file()

    # Second run without --build must preserve game.html without overwriting it with site/index.html
    assemble_site(build_web_dir=build_web, site_dir=site_dir)
    assert "pythons.js" in (build_web / "game.html").read_text(encoding="utf-8")
    assert 'id="game-frame"' in (build_web / "index.html").read_text(encoding="utf-8")

    # Oversized APK (> 25 MB) must fail assembly
    oversized = build_web / "gamepy.apk"
    oversized.write_bytes(b"\x00" * (25 * 1024 * 1024 + 10))
    with pytest.raises(RuntimeError, match="25 MB cap"):
        assemble_site(build_web_dir=build_web, site_dir=site_dir)


def test_sync_web_saves_dir_triggers_idb_and_persist_on_emscripten(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []
    fake_window = SimpleNamespace(
        tensuraIdbSync=lambda path: calls.append(("sync", path)),
        tensuraRequestPersist=lambda: calls.append(("persist", "called")),
    )
    fake_platform = SimpleNamespace(window=fake_window)

    monkeypatch.setattr(sys, "platform", "emscripten")
    monkeypatch.setitem(sys.modules, "platform", fake_platform)

    config_mod.sync_web_saves_dir(tmp_path)
    assert calls == [("sync", tmp_path.as_posix()), ("persist", "called")]
