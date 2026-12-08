"""
Google Sheets company database.

The sheet is the team's master list of companies and their Company IDs.
MatchLink 2 reads it before formatting (so known companies keep their ID and
known size / turnover / industry fill blanks) and, when allowed, writes new
and updated companies back after formatting.

Two ways to connect:

* Sheet link (read-only): a normal docs.google.com/spreadsheets link shared as
  "Anyone with the link". Read through Google's CSV export. Nothing is written;
  the changes are still listed in the "Database Updates" sheet of the download
  so they can be pasted in by hand.
* Apps Script web app (read + write): deploy apps_script/MatchLinkDB.gs from the
  sheet (Extensions > Apps Script), then give MatchLink 2 the web-app URL and
  the same access token. The sheet itself can stay private.
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date
from typing import Any

from .bands import EMPLOYEE_LABELS, REVENUE_LABELS
from .industry import INDUSTRY_LABELS

DB_COLUMNS = [
    "Company ID",
    "Standardized Company Name",
    "Match Key",
    "Country",
    "Employee Size",
    "Turnover",
    "Industry",
    "Name Variants",
    "Times Seen",
    "First Seen",
    "Last Updated",
    "Source",
]
# DB column -> (output column in the formatted list, allowed labels)
DB_FIELDS = {
    "Employee Size": ("Employee Size (Std)", EMPLOYEE_LABELS),
    "Turnover": ("Turnover (Std)", REVENUE_LABELS),
    "Industry": ("Industry (Std)", INDUSTRY_LABELS),
}
USER_AGENT = "MatchLink2/2.1 (company data formatter)"
_SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)")
_GID_RE = re.compile(r"[#&?]gid=(\d+)")


def connection_mode(url: str) -> str:
    """'apps_script', 'sheet_link' or '' (not recognised)."""
    u = (url or "").strip()
    if re.match(r"^https://script\.google\.com/macros/s/[A-Za-z0-9_-]+/exec", u):
        return "apps_script"
    if _SHEET_RE.search(u) and u.startswith("https://"):
        return "sheet_link"
    return ""


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read()


def _post_json(url: str, payload: dict[str, Any], timeout: float = 60) -> bytes:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, "Content-Type": "text/plain;charset=utf-8"},
        method="POST",
    )
    # Apps Script answers a POST with a redirect that urllib follows as a GET.
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read()


class SheetDatabase:
    def __init__(self, url: str, token: str = "", http_get=_get, http_post=_post_json):
        self.url = (url or "").strip()
        self.token = (token or "").strip()
        self.mode = connection_mode(self.url)
        if not self.mode:
            raise ValueError(
                "Database link must be a Google Sheets link or an Apps Script "
                "web-app URL (https://script.google.com/macros/s/.../exec)."
            )
        self._get = http_get
        self._post = http_post

    @property
    def can_write(self) -> bool:
        return self.mode == "apps_script" and bool(self.token)

    def fetch(self) -> list[dict[str, str]]:
        if self.mode == "sheet_link":
            sheet_id = _SHEET_RE.search(self.url).group(1)
            gid_m = _GID_RE.search(self.url)
            q = {"format": "csv"}
            if gid_m:
                q["gid"] = gid_m.group(1)
            raw = self._get(
                f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?"
                + urllib.parse.urlencode(q)
            )
            text = raw.decode("utf-8-sig", errors="replace")
            if (
                text.lstrip().lower().startswith("<!doctype html")
                or "<html" in text[:500].lower()
            ):
                raise PermissionError(
                    "Google returned a sign-in page: share the sheet as "
                    "'Anyone with the link' or connect through the Apps Script."
                )
            rows = list(csv.DictReader(io.StringIO(text)))
            return [
                {str(k).strip(): (v or "").strip() for k, v in r.items() if k}
                for r in rows
            ]
        q = urllib.parse.urlencode({"action": "read", "token": self.token})
        body = json.loads(self._get(f"{self.url}?{q}").decode("utf-8"))
        if not body.get("ok"):
            raise PermissionError(
                f"Apps Script refused: {body.get('error', 'unknown error')}"
            )
        return [
            {str(k): str(v if v is not None else "").strip() for k, v in r.items()}
            for r in body.get("rows", [])
        ]

    def upsert(self, rows: list[dict[str, Any]]) -> dict[str, int]:
        if not self.can_write:
            raise PermissionError("This database connection is read-only.")
        if not rows:
            return {"added": 0, "updated": 0}
        body = json.loads(
            self._post(
                self.url,
                {
                    "token": self.token,
                    "action": "upsert",
                    "columns": DB_COLUMNS,
                    "rows": rows,
                },
            ).decode("utf-8")
        )
        if not body.get("ok"):
            raise PermissionError(
                f"Apps Script refused: {body.get('error', 'unknown error')}"
            )
        return {
            "added": int(body.get("added", 0)),
            "updated": int(body.get("updated", 0)),
        }


def _split_variants(s: str) -> list[str]:
    return [v.strip() for v in str(s or "").split("|") if v.strip()]


def build_updates(
    db_rows: list[dict[str, str]],
    lot_companies: list[dict[str, Any]],
    today: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Merge this lot's companies into the database rows.

    lot_companies: one dict per Company ID seen in the lot with keys
      company_id, name, key, country, variants (list), rows (int), and
      "Employee Size" / "Turnover" / "Industry" -> Counter of values.

    Rules: Company IDs and names already in the database are never changed;
    a blank database field is filled from the lot; a different non-blank
    value in the lot is reported as a conflict, not written.
    Returns (rows to write, conflict notes).
    """
    today = today or date.today().isoformat()
    by_id = {r.get("Company ID", "").strip(): r for r in db_rows if r.get("Company ID")}
    updates: list[dict[str, Any]] = []
    conflicts: list[str] = []
    for c in lot_companies:
        cid = c["company_id"]
        old = by_id.get(cid)
        best = {f: (c[f].most_common(1)[0][0] if c[f] else "") for f in DB_FIELDS}
        if old is None:
            row = {
                "Company ID": cid,
                "Standardized Company Name": c["name"],
                "Match Key": c["key"],
                "Country": c.get("country") or "",
                **best,
                "Name Variants": " | ".join(dict.fromkeys(c["variants"])),
                "Times Seen": c["rows"],
                "First Seen": today,
                "Last Updated": today,
                "Source": "MatchLink 2",
            }
            updates.append(row)
            continue
        row = {col: old.get(col, "") for col in DB_COLUMNS}
        for f in DB_FIELDS:
            new = best[f]
            if not new:
                continue
            if not row[f]:
                row[f] = new
            elif row[f] != new:
                conflicts.append(
                    f"{cid} {row['Standardized Company Name']}: database {f} "
                    f"'{row[f]}', this lot '{new}' (kept database value)"
                )
        if not row["Country"] and c.get("country"):
            row["Country"] = c["country"]
        if not row["Match Key"]:
            row["Match Key"] = c["key"]
        variants = _split_variants(row["Name Variants"]) + list(c["variants"])
        row["Name Variants"] = " | ".join(dict.fromkeys(v for v in variants if v))
        try:
            seen = int(float(row["Times Seen"] or 0))
        except ValueError:
            seen = 0
        row["Times Seen"] = seen + c["rows"]
        row["First Seen"] = row["First Seen"] or today
        row["Last Updated"] = today
        row["Source"] = row["Source"] or "MatchLink 2"
        updates.append(row)
    return updates, conflicts


def empty_counters() -> dict[str, Counter]:
    return {f: Counter() for f in DB_FIELDS}
