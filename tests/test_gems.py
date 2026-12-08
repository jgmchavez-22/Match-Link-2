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
        "domain_expansion",
        "network_enhancer",
        "g9_transcription_pro",
        "proposal_rewrite",
    ]
    js = by["job_screener"]["text"]
    assert "EXACT original job title" in js
    assert "Original Job Title | Reasoning" in js
    assert by["annual_revenue_estimator"]["has_placeholder"]
    assert not by["employee_size_estimator"]["has_placeholder"]
    de = by["domain_expansion"]["text"]
    assert "USE 1 COLUMN ONLY" in de
    assert '"john.doe@google.com" → Output: google.com' in de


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
        "Domain Expansion - Unlimited Domain",
        "Network Enhancer",
        "G9 Transcription Pro",
        "Proposal Section Diagnostic & Rewrite",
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
    assert r.text == gems.all_markdown()
    assert r.text.count("\n\n---\n\n") == len(gems.GEMS)
    for g in d["gems"]:
        assert g["text"].strip() in r.text
    assert c.get("/api/gems/nope.md").status_code == 404


def test_network_enhancer_is_a_claude_code_command():
    text = gems.get_text("network_enhancer")
    assert text.startswith("---\ndescription: Diagnose, isolate, and remediate")
    assert "allowed-tools: Bash, Task, Read, Write, Grep\n---\n" in text
    tags = ("role", "critical_execution_rules", "os_network_playbook", "output_format")
    for tag in tags:
        assert f"<{tag}>" in text and f"</{tag}>" in text
    r = TestClient(main.app).get("/api/gems/network_enhancer.md")
    assert r.text == text
    assert 'filename="network_enhancer.md"' in r.headers["content-disposition"]


def test_g9_transcription_pro_keeps_its_sections():
    text = gems.get_text("g9_transcription_pro")
    assert text.startswith("FOR REFERENCE MATERIAL:  https://docs.google.com/")
    assert "Produce a transcript, not a summary or meeting minutes." in text
    for heading in (
        "A. Meeting header",
        "B. Clean-read transcript",
        "C. Executive summary for G9 Outsourcing",
        "D. Action-item list for G9 Outsourcing",
        "E. Recommendations for G9 Outsourcing",
        "F. Items requiring review",
        "11. Final consistency check",
    ):
        assert f"\n{heading}\n" in text
    assert "“might” to “will,”" in text  # curly quotes kept as pasted
    assert text.rstrip().endswith("Begin when I provide the meeting material.")


def test_g9_card_links_transcrisper_and_says_what_to_attach():
    by = {g["id"]: g for g in TestClient(main.app).get("/api/gems").json()["gems"]}
    g9 = by["g9_transcription_pro"]
    assert g9["link"] == {"label": "Transcrisper", "url": "https://transcrisper.com/"}
    steps = " ".join(g9["steps"])
    assert "Transcrisper" in steps
    assert "transcript and the video recording" in steps
    # the card extras are not added to the prompt the user copies
    assert "Transcrisper" not in g9["text"]
    # other cards have no link or steps
    assert all(
        g["link"] is None and g["steps"] == []
        for i, g in by.items()
        if i != "g9_transcription_pro"
    )


def test_proposal_rewrite_keeps_its_rules_and_sections():
    text = gems.get_text("proposal_rewrite")
    assert text.startswith("# Proposal Section Diagnostic & Rewrite Prompt\n")
    assert "**Zero fabrication:**" in text
    for section in (
        "What's Hurting Clarity Now",
        "Recommended Rewrite (Decision-Ready)",
        "10-Second Executive Scan Version",
        "Layout & Visual Hierarchy Fixes",
        "High-Impact Gaps (Optional)",
    ):
        assert f"**{section}**" in text
    assert text.rstrip().endswith("under 10 seconds.")


def test_page_links_the_author_profile():
    html = TestClient(main.app).get("/").text
    assert 'href="https://github.com/jgmchavez-22"' in html
    assert 'rel="noopener noreferrer"' in html
    assert "Jan Gabriel Chavez" in html


def test_easter_egg_sound_lookup(tmp_path, monkeypatch):
    c = TestClient(main.app)
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    assert c.get("/api/gems-sfx").json() == {"url": None}
    (tmp_path / "sfx").mkdir()
    (tmp_path / "sfx" / "domain_expansion.mp3").write_bytes(b"ID3")
    assert c.get("/api/gems-sfx").json()["url"].endswith("domain_expansion.mp3")


def test_page_files_are_revalidated():
    c = TestClient(main.app)
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/static/app.js").headers["cache-control"] == "no-cache"
    assert "cache-control" not in c.get("/api/gems").headers
