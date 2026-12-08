"""
Company name handling.

Two jobs, kept separate on purpose:

1. ``standardize_legal_suffixes`` / ``clean_company_name`` are the ORIGINAL
   Match-Link functions, unchanged, so the original "Cleaned Name" and LEFT
   25/15/10 helper columns keep producing exactly the same values.

2. ``standardize_company_name`` (display form, e.g. ``APEX CYBER SOLUTIONS PTE
   LTD``) and ``company_key`` (the join key used to assign Company IDs) are new
   in MatchLink 2.
"""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

# ---------------------------------------------------------------------------
# Original Match-Link functions (kept verbatim for backward compatibility)
# ---------------------------------------------------------------------------


def standardize_legal_suffixes(name: Any) -> str:
    """
    Normalizes variations of legal entities (dots, spaces, spelling):
    - Normalizes dots/spaces in abbreviations (e.g. P.T.E. L.T.D. -> PTE LTD)
    - Normalizes various forms (PTE LTD, PRIVATE LIMITED, etc.) to standard: LTD.
    - Normalizes CORPORATION -> CORP, etc.
    """
    if pd.isna(name) or not isinstance(name, str):
        return ""

    val = str(name).upper()

    val = re.sub(r"\bP\.?\s*T\.?\s*E\.?\s*L\.?\s*T\.?\s*D\b\.?", "PTE LTD", val)
    val = re.sub(r"\bP\.?\s*T\.?\s*L\.?\s*T\.?\s*D\b\.?", "PT LTD", val)
    val = re.sub(r"\bP\.?\s*V\.?\s*T\.?\s*L\.?\s*T\.?\s*D\b\.?", "PVT LTD", val)
    val = re.sub(r"\bC\.?\s*O\.?\s*L\.?\s*T\.?\s*D\b\.?", "CO LTD", val)
    val = re.sub(r"\bL\.?\s*T\.?\s*D\b\.?", "LTD", val)
    val = re.sub(r"\bL\.?\s*L\.?\s*C\b\.?", "LLC", val)
    val = re.sub(r"\bI\.?\s*N\.?\s*C\b\.?", "INC", val)
    val = re.sub(r"\bC\.?\s*O\.?\s*R\.?\s*P\b\.?", "CORP", val)
    val = re.sub(r"\bP\.?\s*L\.?\s*C\b\.?", "PLC", val)
    val = re.sub(r"\bG\.?\s*M\.?\s*B\.?\s*H\b\.?", "GMBH", val)
    val = re.sub(r"\bP\.?\s*T\b\.?", "PT", val)
    val = re.sub(r"\bC\.?\s*O\b\.?", "CO", val)

    val = re.sub(
        r"\b(PRIVATE LIMITED|PVT LTD|PTE LTD|PT LTD|CO LTD|LIMITED)\b", "LTD", val
    )
    val = re.sub(r"\bCORPORATION\b", "CORP", val)

    return val


def clean_company_name(name: Any) -> str:
    """
    Standardizes company names by converting to uppercase, standardizing legal suffixes
    to standard representations, stripping common legal suffixes, and removing all
    spaces and non-alphanumeric characters.
    """
    if pd.isna(name) or not isinstance(name, str):
        return ""

    name_clean = standardize_legal_suffixes(name)
    name_clean = re.sub(r"[^A-Z0-9\s]", " ", name_clean)
    name_clean = re.sub(r"\s+", " ", name_clean).strip()

    suffixes = [
        r"\bLTD\b",
        r"\bLLC\b",
        r"\bINC\b",
        r"\bCORP\b",
        r"\bPLC\b",
        r"\bGMBH\b",
        r"\bCO\b",
        r"\bPT\b",
    ]
    for pattern in suffixes:
        name_clean = re.sub(pattern, "", name_clean)

    name_clean = re.sub(r"[^A-Z0-9]", "", name_clean)
    return name_clean


# ---------------------------------------------------------------------------
# MatchLink 2: display standardization
# ---------------------------------------------------------------------------


def _dotted(letters: str) -> str:
    """Regex for an abbreviation that may carry dots/spaces (PTE, P.T.E., P T E)."""
    return r"\s*".join(re.escape(ch) + r"\.?" for ch in letters)


def _form(*words: str) -> str:
    """Regex for a multi-word legal form, each word dotted-tolerant."""
    return r"\s*,?\s*".join(_dotted(w) for w in words)


# Ordered: longer forms first so "PTE LTD" wins over "LTD".
# Each entry: (pattern, replacement). Matched case-insensitively on word edges.
_LEGAL_FORMS: list[tuple[str, str]] = [
    (r"SENDIRIAN\s+BERHAD", "SDN BHD"),
    (_form("SDN", "BHD"), "SDN BHD"),
    (r"PROPRIETARY\s+LIMITED", "PTY LTD"),
    (_form("PTY", "LTD"), "PTY LTD"),
    (_form("PTE", "LTD"), "PTE LTD"),
    (_form("PVT", "LTD"), "PVT LTD"),
    (_form("CO", "LTD"), "CO LTD"),
    (r"COMPANY\s+LIMITED", "CO LTD"),
    (r"PUBLIC\s+LIMITED\s+COMPANY", "PLC"),
    (r"LIMITED\s+LIABILITY\s+COMPANY", "LLC"),
    (r"LIMITED\s+LIABILITY\s+PARTNERSHIP", "LLP"),
    (r"INCORPORATED", "INC"),
    (r"CORPORATION", "CORP"),
    (r"BERHAD", "BHD"),
    (r"(?<!PRIVATE\s)LIMITED", "LTD"),
    (_dotted("LTD"), "LTD"),
    (_dotted("LLC"), "LLC"),
    (_dotted("LLP"), "LLP"),
    (_dotted("INC"), "INC"),
    (_dotted("CORP"), "CORP"),
    (_dotted("PLC"), "PLC"),
    (_dotted("GMBH"), "GMBH"),
    (_dotted("BHD"), "BHD"),
    (_dotted("PTE"), "PTE"),
    (_dotted("PTY"), "PTY"),
    (_dotted("PVT"), "PVT"),
    (r"S\.\s*A\.?", "SA"),
    (r"B\.\s*V\.?", "BV"),
    (r"N\.\s*V\.?", "NV"),
    (r"K\.\s*K\.?", "KK"),
    (r"A\.\s*G\.?", "AG"),
]

_LEGAL_FORMS_RE = [
    (re.compile(r"(?<![A-Z0-9])" + pat + r"(?![A-Z0-9])", re.IGNORECASE), rep)
    for pat, rep in _LEGAL_FORMS
]

# "Private Limited" means different things by country (Tessa's review note):
# Singapore -> PTE LTD, India -> PVT LTD. Anything else is left as written and
# flagged, rather than guessed.
_PRIVATE_LIMITED_BY_COUNTRY = {
    "SINGAPORE": "PTE LTD",
    "SG": "PTE LTD",
    "SGP": "PTE LTD",
    "INDIA": "PVT LTD",
    "IN": "PVT LTD",
    "IND": "PVT LTD",
}

_PRIVATE_LIMITED_RE = re.compile(r"(?<![A-Z0-9])PRIVATE\s+LIMITED(?![A-Z0-9])", re.I)

# Indonesian "PT." prefix (PT. ABC Indonesia -> PT ABC INDONESIA)
_PT_PREFIX_RE = re.compile(r"^\s*P\.?\s*T\.?\s+(?=\S)", re.IGNORECASE)


def standardize_company_name(
    name: Any, country: Any = None, upper: bool = True
) -> tuple[str, list[str]]:
    """
    Produce the masterlist display form of a company name.

    Returns (standardized_name, notes). ``notes`` lists anything a human should
    check (e.g. "Private Limited" with no country to resolve it).

    Examples (from the sample demo lot):
        "Apex Cyber Solutions Pte. Ltd."              -> "APEX CYBER SOLUTIONS PTE LTD"
        "Meridian Cloud Systems Private Limited", SG
            -> "MERIDIAN CLOUD SYSTEMS PTE LTD"
        "Northstar Logistics Sdn. Bhd."               -> "NORTHSTAR LOGISTICS SDN BHD"
    """
    notes: list[str] = []
    if name is None or (not isinstance(name, str) and pd.isna(name)):
        return "", notes
    val = str(name).strip()
    if not val:
        return "", notes

    val = val.replace("&amp;", "&")
    val = re.sub(r"[‘’`]", "'", val)
    val = re.sub(r"\s+", " ", val)

    # Resolve "Private Limited" first (country-dependent).
    if _PRIVATE_LIMITED_RE.search(val):
        ckey = str(country).strip().upper() if country is not None else ""
        rep = _PRIVATE_LIMITED_BY_COUNTRY.get(ckey)
        if rep:
            val = _PRIVATE_LIMITED_RE.sub(rep, val)
        else:
            notes.append(
                "'Private Limited' kept as written: country is not Singapore/India"
            )

    pt_prefix = bool(_PT_PREFIX_RE.match(val))
    if pt_prefix:
        val = _PT_PREFIX_RE.sub("", val, count=1)

    for rx, rep in _LEGAL_FORMS_RE:
        val = rx.sub(rep, val)

    # Drop a comma that sits just before a legal form: "TESLA, INC" -> "TESLA INC"
    val = re.sub(
        r"\s*,\s*(?=(SDN BHD|PTY LTD|PTE LTD|PVT LTD|CO LTD|LTD|LLC|LLP|INC|CORP|"
        r"PLC|GMBH|BHD|SA|BV|NV|KK|AG)\b)",
        " ",
        val,
        flags=re.IGNORECASE,
    )
    # Trailing punctuation / stray dots
    val = re.sub(r"[\s,;.]+$", "", val)
    val = re.sub(r"\s+", " ", val).strip()

    if pt_prefix:
        val = "PT " + val

    if upper:
        val = val.upper()
    return val, notes


# ---------------------------------------------------------------------------
# MatchLink 2: company key (drives Company ID assignment)
# ---------------------------------------------------------------------------

_KEY_STRIP = {
    "LTD",
    "LLC",
    "LLP",
    "INC",
    "CORP",
    "PLC",
    "GMBH",
    "CO",
    "PT",
    "PTE",
    "PVT",
    "PTY",
    "SDN",
    "BHD",
    "SA",
    "BV",
    "NV",
    "KK",
    "AG",
    "PRIVATE",
    "LIMITED",
    "THE",
}


def company_key(name: Any, country: Any = None) -> str:
    """
    Deterministic join key: standardized name with legal forms removed,
    then all non-alphanumerics removed. Rows sharing a key share a Company ID.

    "Meridian Cloud Systems Private Limited" and
    "MERIDIAN CLOUD SYSTEMS PTE LTD" both -> "MERIDIANCLOUDSYSTEMS".
    """
    std, _ = standardize_company_name(name, country)
    if not std:
        return ""
    std = std.replace("&", " AND ")
    tokens = re.sub(r"[^A-Z0-9]+", " ", std.upper()).split()
    kept = [t for t in tokens if t not in _KEY_STRIP]
    if not kept:  # name was only legal words; keep something stable
        kept = tokens
    return "".join(kept)
