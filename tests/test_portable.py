"""G9 branding and the portable exe launcher."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

from fastapi.testclient import TestClient

import main
import portable

ROOT = Path(__file__).resolve().parent.parent


def test_page_has_g9_logo_favicon_and_colors():
    c = TestClient(main.app)
    html = c.get("/").text
    assert 'src="static/img/g9-logo-reversed.png" alt="G9 Outsourcing"' in html
    assert 'href="static/img/g9-favicon.png"' in html
    # the G9 logo opens the G9 site; the MatchLink 2 wordmark opens the repo
    assert '<a class="brand-link" href="https://g9outsourcing.com/"' in html
    assert 'href="https://github.com/jgmchavez-22/Match-Link-2"' in html
    for name in ("g9-logo.png", "g9-logo-reversed.png", "g9-favicon.png"):
        r = c.get(f"/static/img/{name}")
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    css = c.get("/static/style.css").text
    assert "--g9-red: #e8182f;" in css and "--color-primary: var(--g9-red);" in css
    assert "99, 102, 241" not in css and "#6366f1" not in css  # old indigo is gone
    assert (ROOT / "g9.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_writable_files_sit_next_to_the_exe(monkeypatch, tmp_path):
    assert main._app_dir() == main.CODE_DIR
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "MatchLink2.exe"))
    assert main._app_dir() == tmp_path.resolve()


def test_launcher_skips_a_busy_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind((portable.HOST, 0))
        busy.listen()
        taken = busy.getsockname()[1]
        assert portable.free_port(taken) != taken


def test_exe_bundles_page_and_prompts_but_not_settings():
    spec = (ROOT / "matchlink2.spec").read_text(encoding="utf-8")
    assert '("static", "static")' in spec
    assert '("matchlink/data", "matchlink/data")' in spec
    assert "matchlink_config" not in spec and "research_cache" not in spec
    assert 'icon="g9.ico"' in spec
