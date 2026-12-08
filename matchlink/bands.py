"""
Employee size and turnover (annual revenue) standardization.

The brackets are the LOCKED controlled vocabularies from the Part A -> Part B
Schema & Data Mapping Contract (Doc 03, section 3A/3B) and the Gem masterlist
(Employee Size Estimator / Annual Revenue Estimator). Do not edit them here
without changing the contract first.

Rule of thumb used throughout: a value is only assigned a bracket when it fits
entirely inside one bracket. Anything that straddles two brackets, is in a
foreign currency, or is below the lowest revenue bracket is left blank and
flagged for human review. Nothing is guessed.
"""

from __future__ import annotations

import math
import re
from typing import Any

# Doc 03 §3A — 8 exact brackets (inclusive integer ranges)
EMPLOYEE_BANDS: list[tuple[str, int, float]] = [
    ("1-50", 1, 50),
    ("51-200", 51, 200),
    ("201-500", 201, 500),
    ("501-1000", 501, 1000),
    ("1001-5000", 1001, 5000),
    ("5001-10000", 5001, 10000),
    ("10001-100000", 10001, 100000),
    ("100000+", 100001, math.inf),
]

# Doc 03 §3B — 5 exact brackets, USD. Lower bound inclusive, upper exclusive.
REVENUE_BANDS: list[tuple[str, float, float]] = [
    ("$250M - $500M", 250e6, 500e6),
    ("$500M - $1B", 500e6, 1e9),
    ("$1B - $10B", 1e9, 10e9),
    ("$10B - $100B", 10e9, 100e9),
    ("$100B+", 100e9, math.inf),
]

EMPLOYEE_LABELS = {b[0] for b in EMPLOYEE_BANDS}
REVENUE_LABELS = {b[0] for b in REVENUE_BANDS}

_JUNK = {"", "N/A", "NA", "#N/A", "-", "--", "NONE", "NULL", "TBD", "UNKNOWN", "?"}

_NUM = r"(\d[\d,]*(?:\.\d+)?)"

_MULT = {
    "": 1,
    "K": 1e3,
    "THOUSAND": 1e3,
    "M": 1e6,
    "MM": 1e6,
    "MN": 1e6,
    "MIL": 1e6,
    "MILLION": 1e6,
    "MILLIONS": 1e6,
    "B": 1e9,
    "BN": 1e9,
    "BIL": 1e9,
    "BILLION": 1e9,
    "BILLIONS": 1e9,
    "T": 1e12,
    "TN": 1e12,
    "TRILLION": 1e12,
}

_UNIT = r"\s*(K|THOUSAND|MM|MN|MILLIONS?|MIL|M|BILLIONS?|BIL|BN|B|TRILLION|TN|T)?\b\.?"


def _to_float(s: str) -> float:
    return float(s.replace(",", ""))


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip().upper() in _JUNK


# ---------------------------------------------------------------------------
# Employee size
# ---------------------------------------------------------------------------


def _employee_band_of(n: float) -> str | None:
    for label, lo, hi in EMPLOYEE_BANDS:
        if lo <= n <= hi:
            return label
    return None


def _parse_count(token: str, unit: str | None) -> float:
    return _to_float(token) * _MULT.get((unit or "").upper(), 1)


def standardize_employee_size(value: Any) -> tuple[str, str]:
    """
    Map a raw headcount or range to one of the 8 locked brackets.

    Returns (bracket_or_blank, review_note_or_blank).

    Accepts: 350 | "1,234" | "51-200" | "1,001 - 5,000 employees" |
             "250 to 499" | "10K-50K" | "10,001+" | "5000+" | already-standard labels.
    """
    if _is_blank(value):
        return "", ""

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        n = float(value)
        if n < 1:
            return "", f"Employee size '{value}' is below 1"
        return _employee_band_of(math.floor(n)) or "", ""

    raw = str(value).strip()
    if raw in EMPLOYEE_LABELS:
        return raw, ""

    s = raw.upper().replace("–", "-").replace("—", "-")
    s = re.sub(r"\b(EMPLOYEES?|STAFF|PEOPLE|HEADCOUNT|EMP)\b\.?", "", s).strip()

    # Range: "251 - 500", "250 to 499", "10K-50K"
    m = re.fullmatch(_NUM + _UNIT + r"\s*(?:-|TO)\s*" + _NUM + _UNIT, s)
    if m:
        lo = _parse_count(m.group(1), m.group(2) or m.group(4))
        hi = _parse_count(m.group(3), m.group(4))
        if lo > hi:
            lo, hi = hi, lo
        b_lo, b_hi = _employee_band_of(lo), _employee_band_of(hi)
        if b_lo and b_lo == b_hi:
            return b_lo, ""
        return "", f"Employee range '{raw}' spans {b_lo} and {b_hi}; confirm headcount"

    # Open-ended: "10,001+", "5000+", "Over 10,000", "More than 500"
    m = re.fullmatch(r"(?:OVER|MORE THAN|ABOVE|>)?\s*" + _NUM + _UNIT + r"\s*\+?", s)
    if m and ("+" in s or re.match(r"(OVER|MORE THAN|ABOVE|>)", s)):
        lo = _parse_count(m.group(1), m.group(2))
        if lo >= 100000:  # "100,000+" is the locked label itself
            return "100000+", ""
        return "", f"Employee size '{raw}' is open-ended (spans several brackets)"

    # Single number with optional unit: "1,234", "12K", "approx. 300"
    m = re.fullmatch(r"(?:APPROX\.?|ABOUT|AROUND|~|CA\.?)?\s*" + _NUM + _UNIT, s)
    if m:
        n = _parse_count(m.group(1), m.group(2))
        if n < 1:
            return "", f"Employee size '{raw}' is below 1"
        return _employee_band_of(math.floor(n)) or "", ""

    return "", f"Employee size '{raw}' not recognised"


# ---------------------------------------------------------------------------
# Turnover / annual revenue
# ---------------------------------------------------------------------------

_FOREIGN_CURRENCY = re.compile(
    r"(€|£|¥|₱|₹|₩|\bEUR\b|\bGBP\b|\bJPY\b|\bPHP\b|\bINR\b|\bSGD\b|\bS\$|\bAUD\b|"
    r"\bA\$|\bHKD\b|\bHK\$|\bMYR\b|\bRM\b|\bCNY\b|\bRMB\b|\bIDR\b|\bCAD\b|\bC\$|"
    r"\bCHF\b|\bKRW\b|\bTHB\b|\bVND\b|\bNZD\b|\bAED\b|\bSAR\b)",
    re.IGNORECASE,
)

BARE_NUMBER_UNITS = {"units": 1, "thousands": 1e3, "millions": 1e6}


def _revenue_band_of(v: float) -> str | None:
    for label, lo, hi in REVENUE_BANDS:
        if lo <= v < hi:
            return label
    return None


def standardize_turnover(value: Any, bare_unit: str = "units") -> tuple[str, str]:
    """
    Map a raw revenue/turnover value to one of the 5 locked USD brackets.

    Returns (bracket_or_blank, review_note_or_blank).

    ``bare_unit`` says how to read a number with no unit (e.g. ZoomInfo's
    "Revenue (in 000s USD)" column -> "thousands"). Values in a non-USD currency
    are flagged, never converted: no exchange rate is assumed.
    """
    if _is_blank(value):
        return "", ""
    mult_bare = BARE_NUMBER_UNITS.get(bare_unit, 1)

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        v = float(value) * mult_bare
        return _revenue_result(v, str(value))

    raw = str(value).strip()
    if raw in REVENUE_LABELS:
        return raw, ""

    if _FOREIGN_CURRENCY.search(raw):
        return "", f"Turnover '{raw}' is not in USD; convert before banding"

    s = raw.upper().replace("–", "-").replace("—", "-")
    s = re.sub(
        r"\b(USD|US\$|US DOLLARS?|ANNUAL|REVENUE|TURNOVER|PER YEAR|/YR)\b", " ", s
    )
    s = s.replace("$", " ")
    s = re.sub(r"\s+", " ", s).strip()

    def amount(num: str, unit: str | None) -> float:
        if unit:
            return _to_float(num) * _MULT[unit.upper()]
        return _to_float(num) * mult_bare

    m = re.fullmatch(_NUM + _UNIT + r"\s*(?:-|TO)\s*" + _NUM + _UNIT, s)
    if m:
        lo = amount(m.group(1), m.group(2) or m.group(4))
        hi = amount(m.group(3), m.group(4))
        if lo > hi:
            lo, hi = hi, lo
        b_lo = _revenue_band_of(lo)
        # Treat the top of a range as exclusive ("$500M to $1B" fits $500M - $1B).
        b_hi = _revenue_band_of(hi - 1e-6) if hi > lo else b_lo
        if b_lo and b_lo == b_hi:
            return b_lo, ""
        if hi <= REVENUE_BANDS[0][1]:
            return "", f"Turnover '{raw}' is below $250M (no locked bracket)"
        return "", f"Turnover range '{raw}' spans {b_lo or 'below $250M'} and {b_hi}"

    m = re.fullmatch(r"(?:OVER|MORE THAN|ABOVE|>)?\s*" + _NUM + _UNIT + r"\s*\+?", s)
    if m:
        v = amount(m.group(1), m.group(2))
        open_ended = "+" in s or re.match(r"(OVER|MORE THAN|ABOVE|>)", s)
        if open_ended and v < REVENUE_BANDS[-1][1]:
            return "", f"Turnover '{raw}' is open-ended (spans several brackets)"
        return _revenue_result(v, raw)

    return "", f"Turnover '{raw}' not recognised"


def _revenue_result(v: float, raw: str) -> tuple[str, str]:
    if v < 0:
        return "", f"Turnover '{raw}' is negative"
    band = _revenue_band_of(v)
    if band:
        return band, ""
    return "", f"Turnover '{raw}' is below $250M (no locked bracket)"
