"""Keep tests away from the real local settings (company database link)."""

from __future__ import annotations

import pytest

import main


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "CONFIG_PATH", tmp_path / "matchlink_config.json")
