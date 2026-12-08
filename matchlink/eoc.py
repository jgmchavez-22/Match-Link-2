"""
EOC Break: End of Campaign report, ported from EOC-Break-FRVNT (EOC Buff).

Same behaviour as the original browser app:
* Pick the worksheet (defaults to a tab named "List"), find the header row,
  and map the 14 report columns using exact names, then aliases, then (dirty
  mode) fuzzy matching.
* Dirty mode also skips banner rows above the header, drops empty rows,
  removes duplicates (by CONTACT ID, then by email) and tidies result codes,
  phones, emails and name casing, with a cleaning report.
* Every result code is classified as Cleansed (active), DNC, Unreachable or
  Invalid. Defaults: "Do Not Call" -> DNC; No Such Person / Refused (block by
  gatekeeper) / Resigned, no replacement / Wrong Number -> Invalid;
  "Unreachable" and "Call Back 3" to "Call Back 22" -> Unreachable; anything
  else -> Cleansed. Any code can be reclassified.
* The workbook has the same tabs and colours: SUMMARY (pivot per category),
  DO NOT CALL, UNREACHABLE, INVALID, optional CLEANSED, ALL RECORDS and
  CLEANED SOURCE, saved as "End of Campaign Report - <campaign>.xlsx".
"""

from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

EXTRACT_COLS = [
    "CONTACT ID",
    "Result Code",
    "Country",
    "Region",
    "Phone",
    "Phone 2",
    "LinkedIn URL",
    "Company Name",
    "First Name",
    "Last Name",
    "Full Name",
    "Email",
    "Addl Email",
    "Job Title",
]

COLUMN_ALIASES = {
    "contact id": ["contact id", "contactid", "contact_id", "id", "cid"],
    "result code": [
        "result code",
        "resultcode",
        "result_code",
        "status",
        "call status",
        "call result",
        "code",
    ],
    "country": ["country", "ctry", "location"],
    "region": ["region", "reg", "continent"],
    "phone": ["phone", "phone number", "tel", "telephone", "phone 1", "primary phone"],
    "phone 2": ["phone 2", "phone2", "phone_2", "phone #2", "mobile", "cell"],
    "linkedin url": [
        "linkedin url",
        "linkedinurl",
        "linkedin",
        "profile url",
        "linkedin link",
    ],
    "company name": [
        "company name",
        "companyname",
        "company",
        "account",
        "organization",
        "employer",
    ],
    "first name": ["first name", "firstname", "fname", "first"],
    "last name": ["last name", "lastname", "lname", "last"],
    "full name": ["full name", "fullname", "name", "contact name"],
    "email": ["email", "email address", "primary email", "e-mail"],
    "addl email": ["addl email", "additional email", "email 2", "email2", "email_2"],
    "job title": ["job title", "jobtitle", "title", "role", "position"],
}

DEFAULT_INVALID_CODES = {
    "No Such Person",
    "Refused (block by gatekeeper)",
    "Resigned, no replacement",
    "Wrong Number",
}
DEFAULT_DNC_CODES = {"Do Not Call"}
CATEGORIES = ["Cleansed", "DNC", "Unreachable", "Invalid"]
BLANK_CODE = "(Blank Code)"


# --------------------------------------------------------------- reading ----


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        if v != v:  # NaN
            return ""
        if v.is_integer():
            return str(int(v))
    return str(v)


def read_sheets(content: bytes, filename: str) -> dict[str, list[list[str]]]:
    """All sheets as arrays of text rows (CSV gives one sheet named after the file)."""
    name = (filename or "").lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        df = pd.read_csv(
            io.BytesIO(content),
            header=None,
            dtype=str,
            keep_default_na=False,
            encoding_errors="replace",
        )
        base = re.sub(r"\.(csv|txt)$", "", filename or "Sheet1", flags=re.I) or "Sheet1"
        return {base: df.fillna("").astype(str).values.tolist()}
    book = pd.read_excel(
        io.BytesIO(content),
        sheet_name=None,
        header=None,
        dtype=object,
        keep_default_na=False,
    )
    return {
        str(n): [[_cell_text(v) for v in row] for row in d.values.tolist()]
        for n, d in book.items()
    }


def default_sheet(names: list[str]) -> str:
    return next(
        (n for n in names if n.strip().lower() == "list"), names[0] if names else ""
    )


def campaign_from_filename(filename: str) -> str:
    name = re.sub(r"\.(xlsx?|xlsm|csv)$", "", filename or "", flags=re.I)
    name = re.sub(r"^List[\s_-]+", "", name, flags=re.I).strip()
    return re.sub(r"\s*\([a-zA-Z0-9_-]+…\)$", "", name).strip()


# ------------------------------------------------------------ structure ----


def fuzzy_normalize(s: Any) -> str:
    s = str(s or "").lower()
    s = re.sub(r"[\s_\-./\\#()&@]", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


_ALL_FUZZY_ALIASES = list(
    dict.fromkeys(
        fuzzy_normalize(a) for aliases in COLUMN_ALIASES.values() for a in aliases
    )
)


def _nonblank(row: list[str]) -> bool:
    return any(str(c).strip() for c in row)


def find_best_header_row(aoa: list[list[str]]) -> int:
    best_score, best_idx = 0.0, 0
    for i, row in enumerate(aoa[:20]):
        score = 0.0
        for cell in row:
            fn = fuzzy_normalize(cell)
            if not fn or len(fn) < 2:
                continue
            if fn in _ALL_FUZZY_ALIASES:
                score += 2
            else:
                for alias in _ALL_FUZZY_ALIASES:
                    if len(alias) > 3 and alias in fn:
                        score += 0.8
                        break
                    if len(fn) > 3 and fn in alias:
                        score += 0.5
                        break
        if score > best_score:
            best_score, best_idx = score, i
    return best_idx


def standard_header_row(aoa: list[list[str]]) -> int:
    keys = {"result code", "contact id", "company name", "phone"}
    for i, row in enumerate(aoa):
        if any(str(c).strip().lower() in keys for c in row):
            return i
    return 0


def auto_map_columns(headers: list[str]) -> dict[str, str]:
    lower = [h.lower() for h in headers]
    mapping: dict[str, str] = {}
    for col in EXTRACT_COLS:
        key = col.lower()
        if key in lower:
            mapping[col] = headers[lower.index(key)]
            continue
        alias = next((a for a in COLUMN_ALIASES.get(key, []) if a in lower), None)
        mapping[col] = headers[lower.index(alias)] if alias else ""
    return mapping


def fuzzy_auto_map(headers: list[str], mapping: dict[str, str]) -> list[dict[str, str]]:
    fuzzy_headers = [fuzzy_normalize(h) for h in headers]
    matched = []
    for col in EXTRACT_COLS:
        if mapping.get(col):
            continue
        fcol = fuzzy_normalize(col)
        faliases = [fuzzy_normalize(a) for a in COLUMN_ALIASES.get(col.lower(), [])]
        best = -1
        for idx, fh in enumerate(fuzzy_headers):
            if fh and (fh == fcol or fh in faliases):
                best = idx
                break
        if best == -1:
            for idx, fh in enumerate(fuzzy_headers):
                if not fh or len(fh) < 3:
                    continue
                if (len(fcol) > 3 and fcol in fh) or any(
                    len(a) > 3 and a in fh for a in faliases
                ):
                    best = idx
                    break
        if best != -1:
            mapping[col] = headers[best]
            matched.append({"col": col, "header": headers[best]})
    return matched


# --------------------------------------------------------------- cleaning ----


def clean_phone(phone: str) -> str:
    if not phone:
        return phone
    s = str(phone).strip()
    s = re.sub(r"\s*(ext\.?|x)\s*\d+\s*$", "", s, flags=re.I).strip()
    s = re.sub(r"[^\d+\s\-()/]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_email(email: str) -> str:
    return str(email).strip().lower() if email else email


def clean_name_casing(name: str) -> str:
    if not name:
        return name
    t = str(name).strip()
    if len(t) <= 2:
        return t
    ns = re.sub(r"\s", "", t)
    if ns == ns.upper() or ns == ns.lower():
        return " ".join(w[:1].upper() + w[1:].lower() for w in t.split())
    return t


def deduplicate(
    records: list[dict[str, str]],
) -> tuple[list[dict[str, str]], dict[str, int]]:
    report = {"removedCount": 0, "byContactId": 0, "byEmail": 0}
    seen_ids: set[str] = set()
    seen_emails: set[str] = set()
    out = []
    for rec in records:
        cid = (rec.get("CONTACT ID") or "").strip()
        email = (rec.get("Email") or "").strip().lower()
        dup = False
        if cid and cid in seen_ids:
            dup = True
            report["byContactId"] += 1
        elif email and "@" in email and email in seen_emails:
            dup = True
            report["byEmail"] += 1
        if dup:
            report["removedCount"] += 1
            continue
        if cid:
            seen_ids.add(cid)
        if email and "@" in email:
            seen_emails.add(email)
        out.append(rec)
    return out, report


def clean_fields(records: list[dict[str, str]]) -> dict[str, int]:
    report = {
        "resultCodesNormalized": 0,
        "phonesNormalized": 0,
        "emailsNormalized": 0,
        "namesNormalized": 0,
    }
    for rec in records:
        rc = rec.get("Result Code")
        if rc:
            c = re.sub(r"\s+", " ", rc.strip())
            if c != rc:
                rec["Result Code"] = c
                report["resultCodesNormalized"] += 1
        for f in ("Phone", "Phone 2"):
            if rec.get(f):
                c = clean_phone(rec[f])
                if c != rec[f]:
                    rec[f] = c
                    report["phonesNormalized"] += 1
        for f in ("Email", "Addl Email"):
            if rec.get(f):
                c = clean_email(rec[f])
                if c != rec[f]:
                    rec[f] = c
                    report["emailsNormalized"] += 1
        for f in ("First Name", "Last Name", "Full Name"):
            if rec.get(f):
                c = clean_name_casing(rec[f])
                if c != rec[f]:
                    rec[f] = c
                    report["namesNormalized"] += 1
    return report


# --------------------------------------------------------- classification ----


def is_default_unreachable(code: str) -> bool:
    if code.strip().lower() == "unreachable":
        return True
    m = re.match(r"^Call Back\s+(\d+)$", code, flags=re.I)
    return bool(m) and 3 <= int(m.group(1)) <= 22


def default_category(code: str) -> str:
    if code in DEFAULT_DNC_CODES:
        return "DNC"
    if code in DEFAULT_INVALID_CODES:
        return "Invalid"
    if is_default_unreachable(code):
        return "Unreachable"
    return "Cleansed"


def classify_codes(
    records: list[dict[str, str]], overrides: dict[str, str] | None = None
) -> dict[str, str]:
    overrides = overrides or {}
    out = {}
    for code in Counter(r.get("Result Code", "") for r in records):
        if not code:
            continue
        o = overrides.get(code)
        out[code] = o if o in CATEGORIES else default_category(code)
    return out


# ------------------------------------------------------------------ parse ----


@dataclass
class EocParse:
    sheet_names: list[str]
    sheet: str
    headers: list[str]
    mapping: dict[str, str]
    records: list[dict[str, str]]
    cleaning: dict[str, Any] = field(default_factory=dict)


def parse(
    sheets: dict[str, list[list[str]]],
    sheet: str | None = None,
    dirty: bool = True,
    mapping: dict[str, str] | None = None,
) -> EocParse:
    names = list(sheets)
    if not names:
        raise ValueError("The file has no sheets.")
    sheet = sheet if sheet in sheets else default_sheet(names)
    aoa = [list(r) for r in sheets[sheet]]
    if not aoa:
        raise ValueError("This sheet appears to be empty.")
    cleaning: dict[str, Any] = {}
    if dirty:
        h = find_best_header_row(aoa)
        data_rows = aoa[h + 1 :]
        clean_rows = [r for r in data_rows if _nonblank(r)]
        cleaning.update(
            bannerRowsSkipped=h,
            headerRowFound=h,
            emptyRowsRemoved=len(data_rows) - len(clean_rows),
        )
        header = aoa[h]
    else:
        h = standard_header_row(aoa)
        header = aoa[h]
        clean_rows = [r for r in aoa[h + 1 :] if _nonblank(r)]
    headers = [str(x).strip() for x in header]

    if mapping:
        m = {c: (mapping.get(c) or "") for c in EXTRACT_COLS}
        m = {c: (v if v in headers else "") for c, v in m.items()}
    else:
        m = auto_map_columns(headers)
        if dirty:
            cleaning["columnsFuzzyMatched"] = fuzzy_auto_map(headers, m)

    idx = {c: headers.index(v) for c, v in m.items() if v}
    records = []
    for row in clean_rows:
        rec = {}
        for c in EXTRACT_COLS:
            i = idx.get(c)
            rec[c] = str(row[i]).strip() if i is not None and i < len(row) else ""
        records.append(rec)

    if dirty:
        records, dd = deduplicate(records)
        cleaning.update(
            duplicatesRemoved=dd["removedCount"],
            duplicatesByContactId=dd["byContactId"],
            duplicatesByEmail=dd["byEmail"],
        )
        cleaning.update(clean_fields(records))
    return EocParse(names, sheet, headers, m, records, cleaning)


def code_counts(records: list[dict[str, str]]) -> list[tuple[str, int]]:
    c = Counter(r.get("Result Code") or BLANK_CODE for r in records)
    return sorted(c.items(), key=lambda kv: -kv[1])


def split(
    records: list[dict[str, str]], classes: dict[str, str]
) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {c: [] for c in CATEGORIES}
    for rec in records:
        cat = classes.get(rec.get("Result Code", ""), "Cleansed")
        out[cat if cat in out else "Cleansed"].append({**rec, "EOC Category": cat})
    return out


def stats(records: list[dict[str, str]], classes: dict[str, str]) -> dict[str, Any]:
    parts = split(records, classes)
    total = len(records)
    counts = {c: len(v) for c, v in parts.items()}
    pct = {c: (round(n * 100 / total) if total else 0) for c, n in counts.items()}
    return {
        "total": total,
        "counts": counts,
        "percent": pct,
        "excluded": counts["DNC"] + counts["Unreachable"] + counts["Invalid"],
    }


# ---------------------------------------------------------------- workbook ----


def _fill(argb: str) -> PatternFill:
    return PatternFill("solid", fgColor=argb)


_SIDE = Side(style="thin", color="FFD1D5DB")
_BORDER = Border(top=_SIDE, bottom=_SIDE, left=_SIDE, right=_SIDE)


def _summary_sheet(
    wb: Workbook, parts: dict[str, list], include_cleansed: bool
) -> None:
    ws = wb.active
    ws.title = "SUMMARY"
    ws.sheet_properties.tabColor = "2E75B6"
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 12
    yellow = _fill("FFFFC000")
    row = 1

    def head(r, c, value, size=10, align="left"):
        cell = ws.cell(r, c, value)
        cell.fill = yellow
        cell.font = Font(bold=True, size=size, name="Calibri", color="FF000000")
        cell.alignment = Alignment(horizontal=align, vertical="center")
        cell.border = _BORDER

    def data(r, c, value, align="left"):
        cell = ws.cell(r, c, value)
        cell.font = Font(size=10, name="Calibri", color="FF000000")
        cell.alignment = Alignment(horizontal=align, vertical="center")
        cell.border = _BORDER

    sections = ([("Active / Cleansed", "Cleansed")] if include_cleansed else []) + [
        ("Do Not Call", "DNC"),
        ("Unreachable", "Unreachable"),
        ("Invalid", "Invalid"),
    ]
    for title, key in sections:
        recs = parts[key]
        head(row, 1, title, 11)
        head(row, 2, "", 11)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
        ws.row_dimensions[row].height = 18
        row += 1
        head(row, 1, "Result Code")
        head(row, 2, "Count", align="right")
        row += 1
        for code, count in code_counts(recs):
            data(row, 1, code)
            data(row, 2, count, "right")
            row += 1
        head(row, 1, "Grand Total")
        head(row, 2, len(recs), align="right")
        row += 1
        ws.row_dimensions[row].height = 8
        row += 1
    ws.auto_filter.ref = "A2:B2"


def _data_sheet(
    wb: Workbook,
    records: list[dict],
    label: str,
    tab: str,
    bg: str,
    fg: str,
    cols: list[str],
) -> None:
    ws = wb.create_sheet(label)
    ws.sheet_properties.tabColor = tab
    fill = _fill("FF" + bg)
    n = len(cols)
    for c in range(1, n + 1):
        cell = ws.cell(1, c)
        cell.fill = fill
        cell.font = Font(bold=True, size=13, name="Calibri", color="FF" + fg)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(1, 1, label)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    ws.row_dimensions[1].height = 24
    for c, name in enumerate(cols, 1):
        cell = ws.cell(2, c, name)
        cell.fill = fill
        cell.font = Font(bold=True, size=10, name="Calibri", color="FF" + fg)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
    ws.row_dimensions[2].height = 18
    for r, rec in enumerate(records, 3):
        for c, name in enumerate(cols, 1):
            ws.cell(r, c, rec.get(name, "") or "")
    sample = records[:300]
    for c, name in enumerate(cols, 1):
        longest = max((len(rec.get(name, "") or "") for rec in sample), default=0)
        width = min(max(len(name) + 2, longest + 2, 10), 45)
        ws.column_dimensions[ws.cell(2, c).column_letter].width = width
    last = ws.cell(2, n).column_letter
    ws.auto_filter.ref = f"A2:{last}2"
    ws.freeze_panes = "A3"


def build_workbook(
    records: list[dict[str, str]],
    classes: dict[str, str],
    export_cleansed: bool = False,
    export_all: bool = False,
    export_cleaned_source: bool = False,
) -> tuple[bytes, dict[str, int]]:
    parts = split(records, classes)
    wb = Workbook()
    _summary_sheet(wb, parts, export_cleansed)
    if parts["DNC"]:
        _data_sheet(
            wb, parts["DNC"], "DO NOT CALL", "FF0000", "FF0000", "FFFFFF", EXTRACT_COLS
        )
    if parts["Unreachable"]:
        _data_sheet(
            wb,
            parts["Unreachable"],
            "UNREACHABLE",
            "7030A0",
            "7030A0",
            "FFFFFF",
            EXTRACT_COLS,
        )
    if parts["Invalid"]:
        _data_sheet(
            wb, parts["Invalid"], "INVALID", "FFC000", "FFC000", "000000", EXTRACT_COLS
        )
    if export_cleansed and parts["Cleansed"]:
        _data_sheet(
            wb,
            parts["Cleansed"],
            "CLEANSED",
            "00B0F0",
            "00B0F0",
            "FFFFFF",
            EXTRACT_COLS,
        )
    if export_all and records:
        # original row order, with the category added
        merged = [
            {**rec, "EOC Category": classes.get(rec.get("Result Code", ""), "Cleansed")}
            for rec in records
        ]
        _data_sheet(
            wb,
            merged,
            "ALL RECORDS",
            "7F7F7F",
            "7F7F7F",
            "FFFFFF",
            EXTRACT_COLS + ["EOC Category"],
        )
    if export_cleaned_source and records:
        _data_sheet(
            wb, records, "CLEANED SOURCE", "70AD47", "70AD47", "FFFFFF", EXTRACT_COLS
        )
        ws = wb["CLEANED SOURCE"]
        ws.cell(1, 1).value = "CLEANED SOURCE DATA"
        for c in range(1, len(EXTRACT_COLS) + 1):
            ws.cell(1, c).fill = _fill("FF375623")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), {c: len(v) for c, v in parts.items()}


def report_filename(campaign: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|]', " ", campaign or "")
    safe = re.sub(r"\s+", " ", safe).strip()
    stamp = safe or date.today().isoformat()
    return f"End of Campaign Report - {stamp}.xlsx"


# ------------------------------------------------------------ google sheet ----


def fetch_google_sheet(url: str, http_get=None) -> bytes:
    """Download a Google Sheet as .xlsx (sheet must be viewable by link)."""
    from .sheetdb import _GID_RE, _SHEET_RE, _get

    m = _SHEET_RE.search(url or "")
    if not m:
        raise ValueError(
            "Paste a Google Sheets link (docs.google.com/spreadsheets/d/...)."
        )
    export = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=xlsx"
    gid = _GID_RE.search(url)
    if gid:
        export += f"&gid={gid.group(1)}"
    data = (http_get or _get)(export)
    if data[:1] == b"<" or data[:15].lstrip().lower().startswith(b"<!doctype"):
        raise PermissionError(
            "Google returned a sign-in page. Share the sheet as "
            '"Anyone with the link can view", or download it and upload the file.'
        )
    return data
