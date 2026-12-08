"""
Row hygiene from the workflow proposal's .md cleaning rules:
strip junk values, clean dialer phone digits, normalise emails and LinkedIn
URLs, detect DNC markers, and find the right columns by header name.

Job titles are deliberately never touched (VLOOKUP strictness rule).
"""

from __future__ import annotations

import math
import re
from typing import Any

# Junk tokens blanked out of every cell. Bare "NA" is NOT here: it is a valid
# G9 region code (North America) in REGION_MAP.
JUNK_TOKENS = {
    "N/A",
    "#N/A",
    "N.A.",
    "TBD",
    "TBA",
    "#REF!",
    "#VALUE!",
    "#DIV/0!",
    "#NAME?",
    "#NULL!",
    "#NUM!",
    "NULL",
    "NONE",
    "NIL",
    "NAN",
    "-",
    "--",
    "---",
    "?",
    "??",
    ".",
}


def is_junk(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return str(value).strip().upper() in JUNK_TOKENS


def is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip() == ""


# ---------------------------------------------------------------------------
# Phones
# ---------------------------------------------------------------------------

_SCI = re.compile(r"^\s*\d(\.\d+)?E\+?\d+\s*$", re.IGNORECASE)


def clean_phone(value: Any) -> tuple[str, str]:
    """
    Digits-only dialer format. Never scientific notation (Doc 03 §3D).
    Returns (clean_value, review_note).
    """
    if is_empty(value):
        return "", ""
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value)), ""
        return "", f"Phone '{value}' is not a whole number"
    if isinstance(value, int):
        return str(value), ""
    raw = str(value).strip()
    if _SCI.match(raw):
        return (
            raw,
            f"Phone '{raw}' is in scientific notation: digits lost, re-export source",
        )
    # Drop an extension so it isn't glued onto the number
    main = re.split(r"(?i)\s*(?:ext\.?|x|#)\s*\d+\s*$", raw)[0]
    digits = re.sub(r"\D", "", main)
    if not digits:
        return "", f"Phone '{raw}' has no digits"
    if len(digits) < 7 or len(digits) > 15:
        return digits, f"Phone '{raw}' has {len(digits)} digits; check it"
    return digits, ""


# ---------------------------------------------------------------------------
# Email / LinkedIn
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def clean_email(value: Any) -> tuple[str, str]:
    if is_empty(value):
        return "", ""
    raw = str(value).strip()
    val = raw.lower().strip(" <>;,")
    if val.startswith("mailto:"):
        val = val[7:]
    if not _EMAIL_RE.match(val):
        return val, f"Email '{raw}' looks invalid"
    return val, ""


_LI_RE = re.compile(r"linkedin\.com/(in|pub|company)/([^/?#\s]+)", re.IGNORECASE)


def clean_linkedin(value: Any) -> tuple[str, str]:
    if is_empty(value):
        return "", ""
    raw = str(value).strip()
    m = _LI_RE.search(raw)
    if not m:
        return raw, f"LinkedIn '{raw}' is not a linkedin.com/in/ URL"
    kind, slug = m.group(1).lower(), m.group(2).strip().lower()
    return f"https://www.linkedin.com/{kind}/{slug}", ""


# ---------------------------------------------------------------------------
# DNC
# ---------------------------------------------------------------------------

_DNC_RE = re.compile(r"\bDNC\b|DO[\s-]*NOT[\s-]*CALL|GLOBAL\s+SUPPRESS", re.IGNORECASE)


def has_dnc_marker(value: Any) -> bool:
    if is_empty(value):
        return False
    return bool(_DNC_RE.search(str(value)))


# ---------------------------------------------------------------------------
# Column detection by header
# ---------------------------------------------------------------------------


def _h(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def find_column(
    headers: list[str], include: list[str], exclude: list[str] = ()
) -> str | None:
    """First header containing any include keyword and none of the excludes."""
    for col in headers:
        h = _h(str(col))
        if any(k in h for k in include) and not any(x in h for x in exclude):
            return col
    return None


def find_columns(
    headers: list[str], include: list[str], exclude: list[str] = ()
) -> list[str]:
    out = []
    for col in headers:
        h = _h(str(col))
        if any(k in h for k in include) and not any(x in h for x in exclude):
            out.append(col)
    return out


COMPANY_KEYWORDS = [
    "company",
    "account name",
    "organization",
    "organisation",
    "firm",
    "client",
    "vendor",
    "entity",
    "employer",
]
COMPANY_EXCLUDE = [
    "id",
    "size",
    "revenue",
    "turnover",
    "domain",
    "url",
    "website",
    "phone",
    "email",
    "masterlist",
    "standardized",
    "cleaned",
    "industry",
]


def detect_columns(headers: list[str]) -> dict[str, Any]:
    """Best guesses for every column MatchLink 2 cares about."""
    company = find_column(headers, COMPANY_KEYWORDS, COMPANY_EXCLUDE)
    if company is None:
        company = find_column(headers, ["name"], ["first", "last", "full", "contact"])
    return {
        "company": company,
        "company_id": find_column(headers, ["company id", "companyid", "account id"]),
        "country": find_column(headers, ["country"]),
        "employee_size": find_column(
            headers, ["employee", "headcount", "staff", "company size", "emp size"]
        ),
        "turnover": find_column(
            headers, ["revenue", "turnover", "annual sales", "sales volume"]
        ),
        "industry": find_column(
            headers, ["industry", "sector", "vertical", "line of business"]
        ),
        "phones": find_columns(
            headers,
            ["phone", "mobile", "tel", "direct dial", "mainline", "udid", "cell"],
            ["type", "status", "verified"],
        ),
        "emails": find_columns(
            headers, ["email", "e mail"], ["status", "verified", "valid"]
        ),
        "linkedin": find_columns(headers, ["linkedin"]),
        "job_title": find_column(
            headers, ["job title", "title", "designation", "position"]
        ),
        "dnc_sources": find_columns(
            headers,
            ["dnc", "do not call", "status", "result", "disposition", "note", "remark"],
        ),
    }
