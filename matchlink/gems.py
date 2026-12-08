"""
Copy-paste Gem prompts from "GAB's GEM MASTERLIST" (Google Doc), plus
Domain Expansion - Unlimited Domain, Network Enhancer, G9 Transcription Pro
and Proposal Section Diagnostic & Rewrite.

Each prompt lives in matchlink/data/gems/<id>.md exactly as the team uses it,
so it can be copied into Gemini / ChatGPT / Claude or downloaded as a .md file.
Edit those files to update a prompt; the page picks the change up on reload.
"""

from __future__ import annotations

from pathlib import Path

GEMS_DIR = Path(__file__).resolve().parent / "data" / "gems"
SOURCE = "GAB's GEM MASTERLIST (Google Doc)"

# id -> (title, what it pairs with in MatchLink 2)
GEMS: dict[str, tuple[str, str]] = {
    "job_screener": (
        "Job Screener",
        "Gemini Gem. MatchLink 2's Job Title Screener does the rule-based part "
        "(approved exact titles, excluded and target keywords).",
    ),
    "annual_revenue_estimator": (
        "Annual Revenue Estimator",
        "Uses the same 5 brackets as Turnover (Std).",
    ),
    "employee_size_estimator": (
        "Employee Size Estimator",
        "Uses the same 8 ranges as Employee Size (Std).",
    ),
    "domain_expansion": (
        "Domain Expansion - Unlimited Domain",
        "Company domain from a company name or an email, one per line, so the "
        "answer pastes straight into the Domain column.",
    ),
    "network_enhancer": (
        "Network Enhancer",
        "Claude Code command for slow or dropping connections: measures layer by "
        "layer and asks before changing anything. Save the .md in "
        ".claude/commands/ to run it as /network_enhancer.",
    ),
    "g9_transcription_pro": (
        "G9 Transcription Pro",
        "Meeting transcript, audio or video in; clean-read transcript out, plus a "
        "G9 Outsourcing summary, action items and recommendations. Paste or attach "
        "the meeting after the prompt.",
    ),
    "proposal_rewrite": (
        "Proposal Section Diagnostic & Rewrite",
        "Attach a screenshot of a proposal slide or page: you get what hurts its "
        "clarity, a decision-ready rewrite, a 10-second version, layout fixes and "
        "gaps to fill. Never invents numbers.",
    ),
}
# Optional extras shown on a card: a tool to open first, and the steps to follow
# before running the Gem. Not part of the prompt text, so Copy and .md stay as-is.
EXTRAS: dict[str, dict] = {
    "g9_transcription_pro": {
        "link": {"label": "Transcrisper", "url": "https://transcrisper.com/"},
        "steps": [
            "Run the meeting recording through Transcrisper (button above) to get "
            "the transcript.",
            "When you run the Gem, attach both the transcript and the video "
            "recording alongside the prompt.",
        ],
    },
}
PLACEHOLDER = "[Insert Your List of Companies/Domains Here]"


def list_gems() -> list[dict]:
    out = []
    for gid, (title, note) in GEMS.items():
        text = get_text(gid)
        out.append(
            {
                "id": gid,
                "title": title,
                "note": note,
                "filename": f"{gid}.md",
                "text": text,
                "has_placeholder": PLACEHOLDER in text,
                "link": EXTRAS.get(gid, {}).get("link"),
                "steps": EXTRAS.get(gid, {}).get("steps", []),
            }
        )
    return out


def get_text(gem_id: str) -> str:
    if gem_id not in GEMS:
        raise KeyError(gem_id)
    return (GEMS_DIR / f"{gem_id}.md").read_text(encoding="utf-8")


def fill(text: str, items: str) -> str:
    """Put a pasted list (one per line) where the placeholder is."""
    lines = [ln.strip() for ln in (items or "").splitlines() if ln.strip()]
    return text.replace(PLACEHOLDER, "\n".join(lines)) if lines else text


def all_markdown() -> str:
    parts = [
        f"<!-- {SOURCE}, exported from MatchLink 2 -->",
        *(get_text(gid).rstrip() for gid in GEMS),
    ]
    return "\n\n---\n\n".join(parts) + "\n"
