"""
Copy-paste Gem prompts from "GAB's GEM MASTERLIST" (Google Doc).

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
}
PLACEHOLDER = "[Insert Your List of Companies/Domains Here]"


def list_gems() -> list[dict[str, str | bool]]:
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
