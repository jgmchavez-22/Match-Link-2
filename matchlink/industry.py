"""
Industry standardization.

The workflow docs ask for "standardized industry classifications" but do not
fix a list, so MatchLink 2 defaults to the top-level industries used by
ZoomInfo (the data source the team evaluated). [INPUT NEEDED] Confirm the list.
To change it, edit INDUSTRIES and the keyword rules below; nothing else
depends on the exact labels.

Rule of thumb, same as the size and turnover brackets: a value is mapped only
when the keywords point to exactly one industry. Anything unrecognised or
ambiguous is left blank and flagged for review. Nothing is guessed.
"""

from __future__ import annotations

import re
from typing import Any

INDUSTRIES: list[str] = [
    "Agriculture",
    "Business Services",
    "Construction",
    "Consumer Services",
    "Education",
    "Energy, Utilities & Waste",
    "Finance",
    "Government",
    "Healthcare Services",
    "Holding Companies & Conglomerates",
    "Hospitality",
    "Hospitals & Physicians Clinics",
    "Insurance",
    "Law Firms & Legal Services",
    "Manufacturing",
    "Media & Internet",
    "Minerals & Mining",
    "Organizations",
    "Real Estate",
    "Retail",
    "Software",
    "Telecommunications",
    "Transportation",
]
INDUSTRY_LABELS = set(INDUSTRIES)

# Ordered (industry, keywords). Keywords are matched as whole words/phrases on
# an uppercased, punctuation-free copy of the input. Put the more specific
# industries first: the first rule that matches wins when several do, but only
# if the matches are not spread over unrelated industries (see below).
_RULES: list[tuple[str, list[str]]] = [
    (
        "Hospitals & Physicians Clinics",
        [
            "HOSPITAL",
            "HOSPITALS",
            "CLINIC",
            "CLINICS",
            "PHYSICIANS",
            "MEDICAL CENTER",
            "MEDICAL CENTRE",
        ],
    ),
    ("Insurance", ["INSURANCE", "INSURER", "REINSURANCE", "ASSURANCE"]),
    (
        "Law Firms & Legal Services",
        ["LAW FIRM", "LAW FIRMS", "LEGAL", "LAW PRACTICE", "ATTORNEYS", "SOLICITORS"],
    ),
    (
        "Holding Companies & Conglomerates",
        ["HOLDING COMPANY", "HOLDING COMPANIES", "CONGLOMERATE", "CONGLOMERATES"],
    ),
    (
        "Telecommunications",
        [
            "TELECOMMUNICATIONS",
            "TELECOMMUNICATION",
            "TELECOM",
            "TELECOMS",
            "WIRELESS",
            "MOBILE NETWORK",
            "ISP",
            "INTERNET SERVICE PROVIDER",
        ],
    ),
    (
        "Software",
        [
            "SOFTWARE",
            "SAAS",
            "COMPUTER SOFTWARE",
            "IT SERVICES",
            "INFORMATION TECHNOLOGY",
            "IT AND SERVICES",
            "CYBERSECURITY",
            "CYBER SECURITY",
            "COMPUTER AND NETWORK SECURITY",
            "CLOUD",
            "DATA ANALYTICS",
            "ARTIFICIAL INTELLIGENCE",
            "FINTECH",
            "TECHNOLOGY INFORMATION AND INTERNET",
        ],
    ),
    (
        "Media & Internet",
        [
            "MEDIA",
            "INTERNET",
            "PUBLISHING",
            "BROADCASTING",
            "BROADCAST MEDIA",
            "ENTERTAINMENT",
            "NEWSPAPERS",
            "ONLINE MEDIA",
            "SOCIAL MEDIA",
            "MUSIC",
            "FILM",
            "MOTION PICTURES",
            "ADVERTISING",
            "MARKETING AND ADVERTISING",
        ],
    ),
    (
        "Finance",
        [
            "FINANCE",
            "FINANCIAL",
            "FINANCIAL SERVICES",
            "BANKING",
            "BANK",
            "BANKS",
            "INVESTMENT",
            "INVESTMENTS",
            "INVESTMENT BANKING",
            "INVESTMENT MANAGEMENT",
            "CAPITAL MARKETS",
            "VENTURE CAPITAL",
            "PRIVATE EQUITY",
            "ASSET MANAGEMENT",
            "ACCOUNTING",
            "LENDING",
            "CREDIT",
            "PAYMENTS",
        ],
    ),
    (
        "Healthcare Services",
        [
            "HEALTHCARE",
            "HEALTH CARE",
            "HEALTH",
            "MEDICAL",
            "PHARMACEUTICAL",
            "PHARMACEUTICALS",
            "BIOTECHNOLOGY",
            "BIOTECH",
            "MEDICAL DEVICES",
            "WELLNESS",
            "DENTAL",
            "MENTAL HEALTH CARE",
            "NURSING",
        ],
    ),
    (
        "Education",
        [
            "EDUCATION",
            "UNIVERSITY",
            "UNIVERSITIES",
            "COLLEGE",
            "SCHOOL",
            "SCHOOLS",
            "E LEARNING",
            "ELEARNING",
            "HIGHER EDUCATION",
            "PRIMARY SECONDARY EDUCATION",
            "EDUCATION MANAGEMENT",
            "TRAINING",
        ],
    ),
    (
        "Government",
        [
            "GOVERNMENT",
            "GOVERNMENT ADMINISTRATION",
            "PUBLIC SECTOR",
            "PUBLIC ADMINISTRATION",
            "MILITARY",
            "DEFENSE AND SPACE",
            "LAW ENFORCEMENT",
            "MUNICIPAL",
            "LEGISLATIVE OFFICE",
        ],
    ),
    (
        "Organizations",
        [
            "NON PROFIT",
            "NONPROFIT",
            "NON PROFIT ORGANIZATION MANAGEMENT",
            "NGO",
            "CHARITY",
            "FOUNDATION",
            "ASSOCIATION",
            "RELIGIOUS INSTITUTIONS",
            "CIVIC AND SOCIAL ORGANIZATION",
            "PHILANTHROPY",
        ],
    ),
    (
        "Energy, Utilities & Waste",
        [
            "ENERGY",
            "UTILITIES",
            "UTILITY",
            "OIL",
            "GAS",
            "OIL AND GAS",
            "OIL ENERGY",
            "ELECTRIC",
            "ELECTRICITY",
            "POWER",
            "RENEWABLES",
            "RENEWABLE ENERGY",
            "SOLAR",
            "WASTE",
            "WASTE MANAGEMENT",
            "WATER",
        ],
    ),
    (
        "Minerals & Mining",
        ["MINING", "MINERALS", "METALS", "MINING AND METALS", "QUARRYING", "COAL"],
    ),
    (
        "Real Estate",
        ["REAL ESTATE", "PROPERTY", "PROPERTIES", "COMMERCIAL REAL ESTATE", "LEASING"],
    ),
    (
        "Construction",
        [
            "CONSTRUCTION",
            "BUILDING",
            "BUILDING MATERIALS",
            "CIVIL ENGINEERING",
            "ARCHITECTURE",
            "ARCHITECTURE AND PLANNING",
            "ENGINEERING AND CONSTRUCTION",
            "CONTRACTORS",
        ],
    ),
    (
        "Transportation",
        [
            "TRANSPORTATION",
            "TRANSPORT",
            "LOGISTICS",
            "LOGISTICS AND SUPPLY CHAIN",
            "SUPPLY CHAIN",
            "SHIPPING",
            "FREIGHT",
            "TRUCKING",
            "AIRLINES",
            "AIRLINE",
            "AVIATION",
            "MARITIME",
            "RAILROAD",
            "COURIER",
            "WAREHOUSING",
            "PACKAGE FREIGHT DELIVERY",
        ],
    ),
    (
        "Hospitality",
        [
            "HOSPITALITY",
            "HOTEL",
            "HOTELS",
            "RESTAURANT",
            "RESTAURANTS",
            "FOOD AND BEVERAGES",
            "FOOD BEVERAGES",
            "LEISURE",
            "TRAVEL",
            "TOURISM",
            "LEISURE TRAVEL TOURISM",
            "GAMBLING",
            "CASINOS",
            "RESORTS",
        ],
    ),
    (
        "Retail",
        [
            "RETAIL",
            "RETAILER",
            "RETAILERS",
            "E COMMERCE",
            "ECOMMERCE",
            "SUPERMARKETS",
            "SUPERMARKET",
            "WHOLESALE",
            "APPAREL AND FASHION",
            "CONSUMER GOODS",
            "LUXURY GOODS",
            "DEPARTMENT STORES",
            "GROCERY",
        ],
    ),
    (
        "Manufacturing",
        [
            "MANUFACTURING",
            "MANUFACTURER",
            "INDUSTRIAL",
            "AUTOMOTIVE",
            "ELECTRONICS",
            "SEMICONDUCTORS",
            "CHEMICALS",
            "MACHINERY",
            "INDUSTRIAL AUTOMATION",
            "TEXTILES",
            "PLASTICS",
            "PACKAGING",
            "AEROSPACE",
            "COMPUTER HARDWARE",
            "FOOD PRODUCTION",
            "PAPER AND FOREST PRODUCTS",
            "STEEL",
        ],
    ),
    (
        "Agriculture",
        [
            "AGRICULTURE",
            "FARMING",
            "AGRIBUSINESS",
            "DAIRY",
            "FISHERY",
            "FORESTRY",
            "RANCHING",
            "PLANTATION",
        ],
    ),
    (
        "Consumer Services",
        [
            "CONSUMER SERVICES",
            "PERSONAL SERVICES",
            "FITNESS",
            "BEAUTY",
            "SALON",
            "CHILD CARE",
            "EVENTS SERVICES",
            "CAR RENTAL",
            "REPAIR",
            "DRY CLEANING",
        ],
    ),
    (
        "Business Services",
        [
            "BUSINESS SERVICES",
            "CONSULTING",
            "MANAGEMENT CONSULTING",
            "PROFESSIONAL SERVICES",
            "OUTSOURCING",
            "BPO",
            "OUTSOURCING OFFSHORING",
            "STAFFING",
            "STAFFING AND RECRUITING",
            "RECRUITING",
            "HUMAN RESOURCES",
            "FACILITIES SERVICES",
            "SECURITY AND INVESTIGATIONS",
            "PRINTING",
            "TRANSLATION",
            "CALL CENTER",
            "CALL CENTRE",
            "MARKET RESEARCH",
        ],
    ),
]

# Inputs too vague to map on their own.
_AMBIGUOUS = {
    "TECHNOLOGY",
    "TECH",
    "SERVICES",
    "OTHER",
    "OTHERS",
    "GENERAL",
    "MISC",
    "MISCELLANEOUS",
    "VARIOUS",
    "DIVERSIFIED",
    "B2B",
    "B2C",
}
_JUNK = {"", "N/A", "NA", "#N/A", "-", "--", "NONE", "NULL", "TBD", "UNKNOWN", "?"}

# Pairs that legitimately co-occur in one label; the first-listed rule wins.
_COMPATIBLE = {
    frozenset({"Software", "Media & Internet"}),
    frozenset({"Software", "Finance"}),
    frozenset({"Hospitals & Physicians Clinics", "Healthcare Services"}),
    frozenset({"Insurance", "Finance"}),
    frozenset({"Telecommunications", "Media & Internet"}),
    frozenset({"Hospitality", "Retail"}),
    frozenset({"Real Estate", "Construction"}),
    frozenset({"Manufacturing", "Healthcare Services"}),
    frozenset({"Manufacturing", "Retail"}),
    frozenset({"Energy, Utilities & Waste", "Minerals & Mining"}),
    frozenset({"Business Services", "Software"}),
    frozenset({"Business Services", "Media & Internet"}),
}

_PATTERNS = [
    (
        industry,
        re.compile(
            r"\b(?:"
            + "|".join(re.escape(k) for k in sorted(kws, key=len, reverse=True))
            + r")\b"
        ),
    )
    for industry, kws in _RULES
]


def _norm(text: str) -> str:
    s = text.upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def standardize_industry(value: Any) -> tuple[str, str]:
    """
    Map a free-text industry to one INDUSTRIES label.
    Returns (label, note). Blank label + note = needs review.
    Blank label + blank note = input was empty.
    """
    if value is None:
        return "", ""
    raw = str(value).strip()
    if raw.lower() == "nan" or raw.upper() in _JUNK:
        return "", ""
    for label in INDUSTRIES:  # already standard (case-insensitive)
        if raw.lower() == label.lower():
            return label, ""
    norm = _norm(raw)
    if norm in _AMBIGUOUS:
        return "", f"Industry '{raw}' is too general to classify"
    hits = [industry for industry, pat in _PATTERNS if pat.search(norm)]
    if not hits:
        return "", f"Industry '{raw}' not recognised"
    distinct = list(dict.fromkeys(hits))
    if len(distinct) == 1:
        return distinct[0], ""
    first = distinct[0]
    if all(frozenset({first, other}) in _COMPATIBLE for other in distinct[1:]):
        return first, ""
    return (
        "",
        f"Industry '{raw}' matches several industries ({', '.join(distinct[:3])})",
    )
