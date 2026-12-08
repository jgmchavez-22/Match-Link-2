"""Gem Prompts: copy-paste prompts and .md downloads."""

from __future__ import annotations

from fastapi.testclient import TestClient

import main
from matchlink import gems
from matchlink.bands import EMPLOYEE_BANDS, REVENUE_BANDS


def test_prompts_load_with_their_key_rules():
    by = {g["id"]: g for g in gems.list_gems()}
    assert list(by) == [
        "job_screener",
        "annual_revenue_estimator",
        "employee_size_estimator",
    ]
    js = by["job_screener"]["text"]
    assert "EXACT original job title" in js
    assert "Original Job Title | Reasoning" in js
    assert by["annual_revenue_estimator"]["has_placeholder"]
    assert not by["employee_size_estimator"]["has_placeholder"]


def test_prompt_brackets_match_matchlink_bands():
    rev = gems.get_text("annual_revenue_estimator")
    for label, *_ in REVENUE_BANDS:
        assert f"- {label}\n" in rev
    emp = gems.get_text("employee_size_estimator")
    for label, *_ in EMPLOYEE_BANDS:
        assert f"- {label}\n" in emp


def test_fill_list():
    text = gems.get_text("annual_revenue_estimator")
    out = gems.fill(text, " apex.com \n\nZeta Corp\n")
    assert gems.PLACEHOLDER not in out
    assert out.rstrip().endswith("apex.com\nZeta Corp")
    assert gems.fill(text, "  ") == text


def test_api_list_and_downloads():
    c = TestClient(main.app)
    d = c.get("/api/gems").json()
    assert [g["title"] for g in d["gems"]] == [
        "Job Screener",
        "Annual Revenue Estimator",
        "Employee Size Estimator",
    ]
    r = c.get("/api/gems/job_screener.md")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert 'filename="job_screener.md"' in r.headers["content-disposition"]
    assert r.text == gems.get_text("job_screener")
    r = c.get("/api/gems/annual_revenue_estimator.md", params={"items": "a.com\nb.com"})
    assert r.text.rstrip().endswith("a.com\nb.com")
    r = c.get("/api/gems/all.md")
    assert 'filename="gem_prompts.md"' in r.headers["content-disposition"]
    assert r.text.count("\n---\n") == 3
    for g in d["gems"]:
        assert g["text"].strip() in r.text
    assert c.get("/api/gems/nope.md").status_code == 404
