"""Fervent Lot Cleaner tab and Gem favorites."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main

ROOT = Path(__file__).resolve().parent.parent


def test_tab_and_scripts_are_served():
    c = TestClient(main.app)
    html = c.get("/").text
    assert 'id="mode-fervent"' in html and "Fervent Lot Cleaner" in html
    assert 'id="fervent-panel"' in html
    for el in ("fv-file", "fv-countries", "fv-excluded", "fv-run", "fv-download"):
        assert f'id="{el}"' in html
    assert html.index("static/fervent_engine.js") < html.index("static/fervent.js")
    for path in (
        "/static/fervent_engine.js",
        "/static/fervent.js",
        "/static/vendor/xlsx.full.min.js",
        "/static/vendor/libphonenumber-max.js",
    ):
        r = c.get(path)
        assert r.status_code == 200 and len(r.content) > 1000, path
    # the lot is cleaned in the browser: the tab never posts the file
    ui = (ROOT / "static/fervent.js").read_text(encoding="utf-8")
    assert "fetch(" not in ui and "XMLHttpRequest" not in ui


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_engine_rules():
    r = subprocess.run(
        ["node", str(ROOT / "tests/js/fervent_engine.test.js")],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "7/7 passed" in r.stdout


def test_gem_cards_have_favorite_stars():
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert 'class="gem-star" aria-pressed="false"' in js
    assert "localStorage.setItem(FAV_KEY" in js
    assert 'id="gems-fav-count"' in TestClient(main.app).get("/").text
