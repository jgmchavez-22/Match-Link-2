"""
Company ID assignment.

Policy (Doc 03 §2 and §5):
* Rows whose ``company_key`` is identical share one Company ID automatically.
* IDs already present in the input, or in an uploaded Company Registry, are
  kept: they are immutable once minted.
* New IDs are minted as <PREFIX>_<7-digit sequence>, continuing after the
  highest existing number for that prefix, in order of first appearance, so
  the same input always gets the same IDs.
* Near matches (fuzzy) are NEVER auto-merged by default. They are flagged
  "Possible match" for human review, like the REVIEW_REQUIRED quarantine.
* Conflicts (one key mapped to two different existing IDs) are flagged, and
  the first ID seen is kept.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz, process

ID_WIDTH = 7


@dataclass
class CompanyRecord:
    company_id: str
    key: str
    names: Counter = field(default_factory=Counter)
    rows: int = 0
    source: str = "new"  # "registry", "input" or "new"
    preferred_name: str = ""  # registry name wins, so names stay stable across lots

    @property
    def canonical_name(self) -> str:
        if self.preferred_name:
            return self.preferred_name
        if not self.names:
            return ""
        # Most common standardized variant; ties go to the first seen.
        best = max(self.names.values())
        for name, n in self.names.items():
            if n == best:
                return name
        return ""


def _id_number(company_id: str, prefix: str) -> int | None:
    m = re.fullmatch(re.escape(prefix) + r"_?(\d+)", str(company_id).strip())
    return int(m.group(1)) if m else None


class CompanyRegistry:
    def __init__(self, prefix: str = "CMP") -> None:
        self.prefix = prefix.strip().upper() or "CMP"
        self.by_key: dict[str, CompanyRecord] = {}
        self.by_id: dict[str, CompanyRecord] = {}
        self._next = 1

    # -- seeding ----------------------------------------------------------

    def _bump(self, company_id: str) -> None:
        n = _id_number(company_id, self.prefix)
        if n is not None and n >= self._next:
            self._next = n + 1

    def seed(self, company_id: str, key: str, name: str, source: str) -> str | None:
        """Register a known ID. Returns a conflict note, or None."""
        company_id = str(company_id).strip()
        if not company_id or not key:
            return None
        self._bump(company_id)
        existing = self.by_key.get(key)
        if existing and existing.company_id != company_id:
            return (
                f"Company ID conflict: '{name}' has {company_id} but the same company "
                f"already has {existing.company_id}"
            )
        rec = self.by_id.get(company_id)
        if rec is None:
            rec = CompanyRecord(company_id=company_id, key=key, source=source)
            self.by_id[company_id] = rec
        if key not in self.by_key:
            self.by_key[key] = rec
        if name and source == "registry" and not rec.preferred_name:
            rec.preferred_name = name
        return None

    # -- minting ----------------------------------------------------------

    def mint(self) -> str:
        cid = f"{self.prefix}_{self._next:0{ID_WIDTH}d}"
        self._next += 1
        return cid

    def assign(self, key: str, std_name: str) -> CompanyRecord:
        rec = self.by_key.get(key)
        if rec is None:
            cid = self.mint()
            rec = CompanyRecord(company_id=cid, key=key, source="new")
            self.by_key[key] = rec
            self.by_id[cid] = rec
        rec.rows += 1
        if std_name:
            rec.names[std_name] += 1
        return rec


def fuzzy_candidates(
    keys: list[str], threshold: int = 92, max_keys: int = 50000
) -> dict[str, tuple[str, float]]:
    """
    For each key, the closest *other* key scoring >= threshold.
    Blocked by first 2 characters so large lots stay fast. Returns
    {key: (other_key, score)}. Skips entirely above ``max_keys`` unique keys.
    """
    uniq = sorted({k for k in keys if k and len(k) >= 4})
    if len(uniq) > max_keys:
        return {}
    blocks: dict[str, list[str]] = defaultdict(list)
    for k in uniq:
        blocks[k[:2]].append(k)
    out: dict[str, tuple[str, float]] = {}
    for block in blocks.values():
        if len(block) < 2:
            continue
        for k in block:
            res = process.extract(
                k, block, scorer=fuzz.ratio, score_cutoff=threshold, limit=2
            )
            for other, score, _ in res:
                if other != k:
                    out[k] = (other, float(score))
                    break
    return out


def load_registry_rows(
    rows: list[dict[str, Any]], id_col: str, name_col: str
) -> list[tuple[str, str]]:
    """Extract (company_id, company_name) pairs from an uploaded registry sheet."""
    out = []
    for r in rows:
        cid = r.get(id_col)
        name = r.get(name_col)
        if cid is None or name is None:
            continue
        cid_s, name_s = str(cid).strip(), str(name).strip()
        if cid_s and name_s and cid_s.lower() != "nan" and name_s.lower() != "nan":
            out.append((cid_s, name_s))
    return out
