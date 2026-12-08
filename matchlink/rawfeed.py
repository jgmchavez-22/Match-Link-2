"""
Auto-Unzip: raw Incall exports (zips of CSVs) -> one clean Master List.

Built for the G9 workflow slide "Auto-Unzipping 60 Raw Files", in three gated
steps:

01 Scan & Check (read-only). ``scan()`` opens every zip in the chosen folders,
   reads each CSV/Excel file inside it in memory (nothing is extracted or
   written) and audits it: header found, columns mapped, rows, blank rows,
   contacts, date range, duplicate files, corrupt zips.
02 Auto-Unzip & Clean (dry run). ``build(write_dir=None)`` maps every file to
   the masterlist columns, cleans fields, standardizes countries, regions and
   company names, keeps the latest record per Contact ID, merges duplicates
   and screens DNCs, all in memory. It reports what would happen.
03 Merge & Feed Part B (production). ``build(write_dir=...)`` does the same
   and writes the Master List, a DNC file, a run report and a manifest into a
   new folder: a Synology share, a Google Drive / Cloud Storage sync folder,
   or any local folder.

The duplicate-merge rules come from contact-consolidator: Email, Alt Email,
LinkedIn, Contact ID and Name + Company link rows; a shared phone links rows
only when the names are compatible; the best record wins by the 136-step
result-code priority (then master list rows, then the latest call, then the
most filled), and other rows only fill its blanks. Job titles are never
changed.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .hygiene import JUNK_TOKENS
from .names import standardize_company_name

try:  # phone validation is optional
    import phonenumbers
except ImportError:  # pragma: no cover
    phonenumbers = None

_DATA = Path(__file__).parent / "data"


def _load(name: str) -> dict[str, Any]:
    return json.loads((_DATA / name).read_text(encoding="utf-8"))


_COUNTRIES = _load("countries.json")
_REGIONS = _load("regions.json")["countries"]
_RESULT_CODES = _load("result_codes.json")

COUNTRY_TO_ISO: dict[str, str] = _COUNTRIES["aliases"]
ISO_TO_COUNTRY: dict[str, str] = _COUNTRIES["names"]

BASE_COLUMNS: list[str] = _RESULT_CODES["columns"]
EXTRA_COLUMNS = ["Company ID", "Last Call Date", "Source File", "Merged Rows"]
MASTER_COLUMNS = BASE_COLUMNS + EXTRA_COLUMNS
PHONE_COLS = ["Phone 1", "Phone 2", "Phone 3", "Phone 4"]
NAME_COLS = ("First Name", "Last Name", "Full Name")
DATA_EXT = {".csv", ".txt", ".xlsx", ".xlsm", ".xls"}
EXCEL_MAX_ROWS = 1_048_575

# Source header (lower case, single spaces) -> masterlist column, best first.
ALIASES: dict[str, list[str]] = {
    "RECORD ID": ["record id", "recordid"],
    "Campaign": ["campaign name", "last campaign name", "campaign"],
    "Sr. No": ["sr. no", "sr no", "serial no"],
    "Select": ["select"],
    "Contact ID": ["contact id", "contactid", "cid"],
    "Company ID": ["company id", "companyid"],
    "Result Code Type": ["last campaign result code type", "result code type", "type"],
    "Last Result Code": [
        "last campaign result code",
        "last result code",
        "call result",
        "result code",
        "status",
    ],
    "Last Call Date": [
        "call date",
        "last campaign call date",
        "last call date",
        "call activity created on",
        "modified on",
        "last modified on",
        "created on",
    ],
    "Country": ["address country", "country"],
    "Region": ["region"],
    "Linkedin": ["linkedin", "linkedin url", "linkedin link", "linkedin profile"],
    "Company Name": [
        "company name",
        "companyname",
        "company",
        "account name",
        "organization",
        "organisation",
    ],
    "First Name": ["first name", "firstname", "fname"],
    "Last Name": ["last name", "lastname", "lname"],
    "Full Name": ["full name", "fullname", "contact name", "name"],
    "Email": ["business email", "email", "email address", "primary email", "e-mail"],
    "Alt Email": [
        "alt email",
        "alternative email",
        "additional email",
        "email 2",
        "email2",
        "personal email",
    ],
    "Job Title": ["job title", "jobtitle", "title", "designation"],
    "Domain": ["company domain", "domain", "company website", "website"],
    "Job Function": ["job function group", "job function", "job function detailed"],
    "Employee Size": ["employee size", "employees", "es"],
    "Turnover": ["annual turnover", "turnover", "revenue", "annual revenue"],
    "Industry": ["industry", "industry - general", "ig"],
    "Department": ["department", "dept"],
    "SMS Status": ["sms status"],
    "DNC List?": ["dnc list?", "dnc list", "dnc", "dnc (fervent)"],
}
# Every phone-like column, in the order numbers fill Phone 1-4.
PHONE_SOURCES = [
    "direct tel",
    "directtel",
    "phone 1",
    "phone1",
    "phone",
    "telephone",
    "mobile",
    "mobile no",
    "mobile no.",
    "mobileno.",
    "phone 2",
    "phone2",
    "mobile 2",
    "phone 3",
    "phone3",
    "main tel number",
    "maintelnumber",
    "main tel number2",
    "main tel number 2",
    "maintelnumber2",
    "maintel3",
    "phone 4",
    "phone4",
]
IDENTITY = ("Contact ID", "Email", "First Name", "Full Name")
EXPECTED_RAW = ("Contact ID", "Company Name", "Last Result Code", "Country", "Email")

_PHONE_SPLIT = re.compile(r"[/;,|\\\n]|\s+or\s+|\s+&\s+", re.IGNORECASE)
_EXT = re.compile(r"(?i)\s*(?:ext\.?|x|#)\s*\d+\s*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_YES = {"yes", "y", "true", "1", "dnc", "do not call"}


def _h(s: Any) -> str:
    return re.sub(r"[\s_]+", " ", str(s).replace("﻿", "")).strip().lower()


def _norm_country_key(name: Any) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


# Region label -> ISO codes (from the masterlists), for numbers with no country.
REGION_TO_ISO: dict[str, list[str]] = {}
for _country, _info in _REGIONS.items():
    _iso = COUNTRY_TO_ISO.get(_norm_country_key(_country))
    if _iso:
        REGION_TO_ISO.setdefault(_info["region"].lower(), []).append(_iso)


# ------------------------------------------------------------------ sources ----


@dataclass
class SourceTable:
    """One sheet of one data file (loose or inside a zip)."""

    kind: str  # raw | master | dnc
    path: str  # file on disk (the zip, for zip members)
    member: str = ""  # name inside the zip
    sheet: str = ""
    folder: str = ""
    size: int = 0
    sha1: str = ""
    status: str = "OK"  # OK | Warning | Error | Skipped
    notes: list[str] = field(default_factory=list)
    rows: int = 0
    blank_rows: int = 0
    columns: int = 0
    mapped: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)
    contacts: int = 0
    date_min: str = ""
    date_max: str = ""
    encoding: str = ""

    @property
    def label(self) -> str:
        name = Path(self.path).name
        if self.member:
            name += "/" + self.member
        if self.sheet:
            name += f" [{self.sheet}]"
        return name

    def as_row(self) -> dict[str, Any]:
        d = asdict(self)
        d["label"] = self.label
        for k in ("notes", "mapped", "missing"):
            d[k] = "; ".join(d[k])
        d["unmapped"] = len(self.unmapped)
        return d


def _sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()  # noqa: S324 (fingerprint, not security)


def list_inputs(paths: Iterable[str]) -> list[Path]:
    """Folders are searched recursively for zips and data files."""
    out: list[Path] = []
    for p in paths:
        p = Path(str(p).strip().strip('"'))
        if not str(p).strip():
            continue
        if not p.exists():
            raise FileNotFoundError(f"Not found: {p}")
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.name.startswith("~$"):
                    if f.suffix.lower() == ".zip" or f.suffix.lower() in DATA_EXT:
                        out.append(f)
        else:
            out.append(p)
    return out


def fingerprint(groups: dict[str, Iterable[str]]) -> str:
    """Changes when any input file is added, removed, resized or modified."""
    parts = []
    for kind, paths in sorted(groups.items()):
        for f in list_inputs(paths):
            st = f.stat()
            parts.append(f"{kind}|{f.resolve()}|{st.st_size}|{int(st.st_mtime)}")
    return _sha1("\n".join(sorted(parts)).encode())


def _read_bytes_table(
    data: bytes, name: str
) -> tuple[dict[str, pd.DataFrame], str, list[str]]:
    """Returns ({sheet: frame}, encoding, notes). Frames hold text only."""
    notes: list[str] = []
    ext = Path(name).suffix.lower()
    if ext in (".csv", ".txt"):
        for enc in ("utf-8-sig", "cp1252"):
            try:
                df = pd.read_csv(
                    io.BytesIO(data), dtype=str, keep_default_na=False, encoding=enc
                )
                return {"": df}, enc, notes
            except UnicodeDecodeError:
                continue
            except pd.errors.ParserError:
                df = pd.read_csv(
                    io.BytesIO(data),
                    dtype=str,
                    keep_default_na=False,
                    encoding=enc,
                    on_bad_lines="skip",
                    engine="python",
                )
                notes.append("malformed lines skipped")
                return {"": df}, enc, notes
        raise ValueError("Could not decode the file as UTF-8 or Windows-1252")
    book = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=str)
    return {str(k): v.fillna("") for k, v in book.items()}, "xlsx", notes


# ------------------------------------------------------------------ mapping ----


def _first_nonblank(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    s = df[cols[0]].astype(str)
    for c in cols[1:]:
        s = s.where(s.str.strip() != "", df[c].astype(str))
    return s


def _phone_parts(cell: str) -> list[str]:
    out = []
    for part in _PHONE_SPLIT.split(cell):
        part = part.strip()
        if part.endswith(".0"):
            part = part[:-2]
        part = _EXT.split(part)[0]
        digits = re.sub(r"\D", "", part)
        if digits:
            out.append(digits)
    return out


def map_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[str]], list[str]]:
    """Map any export to the masterlist columns. Returns (frame, used, unmapped)."""
    by_norm: dict[str, list[str]] = {}
    for c in df.columns:
        by_norm.setdefault(_h(c), []).append(c)
    out = pd.DataFrame(index=df.index)
    used: dict[str, list[str]] = {}
    for std, cands in ALIASES.items():
        srcs = list(dict.fromkeys(c for a in cands for c in by_norm.get(a, [])))
        if srcs:
            out[std] = _first_nonblank(df, srcs)
            used[std] = srcs
    phone_srcs = list(
        dict.fromkeys(c for a in PHONE_SOURCES for c in by_norm.get(a, []))
    )
    if phone_srcs:
        used["Phones"] = phone_srcs
        cells = df[phone_srcs].astype(str).values.tolist()
        rows = []
        for row in cells:
            seen: list[str] = []
            for cell in row:
                if cell and cell.strip():
                    for d in _phone_parts(cell):
                        if d not in seen:
                            seen.append(d)
            rows.append((seen + ["", "", "", ""])[:4])
        out[PHONE_COLS] = pd.DataFrame(rows, index=df.index, columns=PHONE_COLS)
    taken = {c for v in used.values() for c in v}
    unmapped = [str(c) for c in df.columns if c not in taken]
    return out, used, unmapped


def _header_ok(used: dict[str, list[str]], kind: str) -> tuple[bool, list[str]]:
    have = set(used)
    if kind == "dnc":
        ok = bool(have & {"Email", "Alt Email", "Phones"})
        return ok, [] if ok else ["no Email or phone column"]
    ok = bool(have & set(IDENTITY)) and "Company Name" in have
    missing = [c for c in EXPECTED_RAW if c not in have]
    if "Phones" not in have:
        missing.append("phone")
    if "Last Call Date" not in have and kind == "raw":
        missing.append("call date")
    return ok, missing


def _parse_dates(s: pd.Series, dayfirst: bool) -> pd.Series:
    uniq = pd.Series(s.unique())
    parsed = pd.to_datetime(uniq, errors="coerce", format="mixed", dayfirst=dayfirst)
    return pd.to_datetime(s.map(dict(zip(uniq, parsed, strict=True))), errors="coerce")


# --------------------------------------------------------------------- scan ----


ProgressFn = Callable[[float, str], None]


def _noop(_p: float, _m: str) -> None:
    pass


def _iter_tables(
    kind: str,
    paths: Iterable[str],
    zips: list[dict[str, Any]],
    dayfirst: bool,
    keep_frames: bool,
):
    """Yield (SourceTable, mapped_frame_or_None) for every sheet of every file."""
    seen_hash: dict[str, str] = {}
    for f in list_inputs(paths):
        folder = str(f.parent)
        if f.suffix.lower() == ".zip":
            zinfo = {
                "kind": kind,
                "zip": str(f),
                "folder": folder,
                "size": f.stat().st_size,
                "members": 0,
                "data_files": 0,
                "status": "OK",
                "notes": "",
            }
            zips.append(zinfo)
            try:
                zf = zipfile.ZipFile(f)
                bad = zf.testzip()
            except (zipfile.BadZipFile, OSError) as e:
                zinfo.update(status="Error", notes=f"corrupt zip: {e}")
                continue
            if bad:
                zinfo.update(status="Error", notes=f"corrupt member: {bad}")
                continue
            members = [m for m in zf.infolist() if not m.is_dir()]
            zinfo["members"] = len(members)
            skipped = []
            for m in members:
                ext = Path(m.filename).suffix.lower()
                if ext not in DATA_EXT:
                    skipped.append(Path(m.filename).name)
                    continue
                zinfo["data_files"] += 1
                data = zf.read(m)
                yield from _tables_from_bytes(
                    kind,
                    str(f),
                    m.filename,
                    folder,
                    data,
                    seen_hash,
                    dayfirst,
                    keep_frames,
                )
            if skipped:
                zinfo["notes"] = (
                    f"ignored {len(skipped)} non-data file(s): "
                    + ", ".join(skipped[:5])
                )
        else:
            data = f.read_bytes()
            yield from _tables_from_bytes(
                kind, str(f), "", folder, data, seen_hash, dayfirst, keep_frames
            )


def _tables_from_bytes(
    kind, path, member, folder, data, seen_hash, dayfirst, keep_frames
):
    digest = _sha1(data)
    name = member or path
    base = SourceTable(
        kind=kind, path=path, member=member, folder=folder, size=len(data), sha1=digest
    )
    if digest in seen_hash:
        base.status = "Skipped"
        base.notes.append(f"same content as {seen_hash[digest]}")
        yield base, None
        return
    seen_hash[digest] = base.label
    try:
        sheets, enc, notes = _read_bytes_table(data, name)
    except Exception as e:  # unreadable file
        base.status = "Error"
        base.notes.append(f"cannot read: {e}")
        yield base, None
        return
    results: list[tuple[SourceTable, pd.DataFrame | None]] = []
    for sheet, df in sheets.items():
        results.append(
            _audit_sheet(
                kind,
                path,
                member,
                folder,
                data,
                digest,
                enc,
                notes,
                sheet,
                df,
                dayfirst,
                keep_frames,
            )
        )
    if len(results) > 1 or (results and results[0][0].sheet):
        if not any(t.status in ("OK", "Warning") for t, _ in results):
            for t, _ in results:
                if t.status == "Skipped" and "not a contact sheet" in t.notes:
                    t.status = "Error" if kind == "raw" else "Skipped"
    yield from results


def _audit_sheet(
    kind,
    path,
    member,
    folder,
    data,
    digest,
    enc,
    notes,
    sheet,
    df,
    dayfirst,
    keep_frames,
):
    t = SourceTable(
        kind=kind,
        path=path,
        member=member,
        sheet=sheet,
        folder=folder,
        size=len(data),
        sha1=digest,
        encoding=enc,
        notes=list(notes),
    )
    df = df.astype(str)
    t.columns = len(df.columns)
    blank = (
        (df.apply(lambda col: col.str.strip()) == "").all(axis=1)
        if len(df)
        else pd.Series(dtype=bool)
    )
    t.blank_rows = int(blank.sum())
    df = df[~blank] if len(df) else df
    t.rows = len(df)
    mapped, used, unmapped = map_frame(df)
    t.mapped = [c for c in used if c != "Phones"] + (
        ["Phone 1-4"] if "Phones" in used else []
    )
    t.unmapped = unmapped
    ok, missing = _header_ok(used, kind)
    t.missing = missing
    if not ok:
        if sheet:
            t.status = "Skipped"
            t.notes.append("not a contact sheet")
        elif Path(member or path).suffix.lower() == ".txt":
            t.status = "Skipped"  # e.g. a readme inside the zip
            t.notes.append("text file without contact columns")
        else:
            t.status = "Error"
            t.notes.append(
                "no contact header row found (first row may be data, "
                "or the file uses unknown column names)"
            )
        return t, None
    if t.rows == 0:
        t.status = "Error" if kind == "raw" and not sheet else "Skipped"
        t.notes.append("no data rows")
        return t, None
    if "Contact ID" in mapped:
        t.contacts = int(
            mapped["Contact ID"].str.strip().replace("", pd.NA).dropna().nunique()
        )
    if "Last Call Date" in mapped:
        d = _parse_dates(mapped["Last Call Date"], dayfirst).dropna()
        if len(d):
            t.date_min = d.min().strftime("%Y-%m-%d")
            t.date_max = d.max().strftime("%Y-%m-%d")
    if t.blank_rows:
        t.notes.append(f"{t.blank_rows:,} blank rows (ignored)")
    if missing and kind == "raw":
        t.notes.append("missing: " + ", ".join(missing))
    if t.notes and t.status == "OK":
        t.status = "Warning"
    return t, (mapped if keep_frames else None)


def scan(
    raw: Iterable[str],
    master: Iterable[str] = (),
    dnc: Iterable[str] = (),
    dayfirst: bool = False,
    progress: ProgressFn = _noop,
) -> dict[str, Any]:
    """01 Scan & Check: read-only audit. Nothing is extracted or written."""
    groups = {"raw": list(raw), "master": list(master), "dnc": list(dnc)}
    zips: list[dict[str, Any]] = []
    tables: list[SourceTable] = []
    total = sum(len(list_inputs(p)) for p in groups.values()) or 1
    done = 0
    for kind, paths in groups.items():
        last_path = None
        for t, _ in _iter_tables(kind, paths, zips, dayfirst, keep_frames=False):
            tables.append(t)
            if t.path != last_path:
                done += 1
                last_path = t.path
                progress(min(done / total, 1.0), f"Checked {Path(t.path).name}")
    raw_tables = [t for t in tables if t.kind == "raw"]
    coverage = Counter(
        c for t in raw_tables if t.status in ("OK", "Warning") for c in t.mapped
    )
    extra = Counter(
        c for t in raw_tables if t.status in ("OK", "Warning") for c in t.unmapped
    )
    usable = [t for t in raw_tables if t.status in ("OK", "Warning")]
    totals = {
        "folders": len({t.folder for t in raw_tables}),
        "zips": sum(1 for z in zips if z["kind"] == "raw"),
        "zip_errors": sum(1 for z in zips if z["status"] == "Error"),
        "files": len(raw_tables),
        "ok": sum(1 for t in raw_tables if t.status == "OK"),
        "warnings": sum(1 for t in raw_tables if t.status == "Warning"),
        "errors": sum(1 for t in raw_tables if t.status == "Error"),
        "skipped": sum(1 for t in raw_tables if t.status == "Skipped"),
        "rows": sum(t.rows for t in usable),
        "blank_rows": sum(t.blank_rows for t in raw_tables),
        "contacts": sum(t.contacts for t in usable),
        "master_files": sum(
            1 for t in tables if t.kind == "master" and t.status in ("OK", "Warning")
        ),
        "master_rows": sum(
            t.rows
            for t in tables
            if t.kind == "master" and t.status in ("OK", "Warning")
        ),
        "dnc_files": sum(
            1 for t in tables if t.kind == "dnc" and t.status in ("OK", "Warning")
        ),
        "dnc_rows": sum(
            t.rows for t in tables if t.kind == "dnc" and t.status in ("OK", "Warning")
        ),
    }
    return {
        "totals": totals,
        "files": [t.as_row() for t in tables],
        "zips": zips,
        "coverage": {
            c: coverage.get(c, 0)
            for c in [*ALIASES, "Phone 1-4"]
            if c in coverage or c in EXPECTED_RAW
        },
        "extra_columns": extra.most_common(40),
        "fingerprint": fingerprint(groups),
        "scanned_at": datetime.now().isoformat(timespec="seconds"),
    }


# -------------------------------------------------------------------- clean ----


def canonical_country(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    iso = COUNTRY_TO_ISO.get(_norm_country_key(v))
    return ISO_TO_COUNTRY.get(iso, v) if iso else v


def region_for(country: str, current: str) -> str:
    info = _REGIONS.get(country)
    cur = (current or "").strip()
    if not info:
        return cur
    if cur:
        # keep a label the team already uses for this country
        for label in [info["region"], *info.get("also_seen", {})]:
            if cur.lower() == label.lower():
                return label
    return info["region"]


def _clean(df: pd.DataFrame, opts: BuildOptions, stats: Counter) -> pd.DataFrame:
    for c in df.columns:
        if c.startswith("_"):
            continue
        s = df[c].astype(str).str.strip()
        junk = s.str.upper().isin(JUNK_TOKENS) | s.str.lower().isin(
            {"nan", "none", "null"}
        )
        stats["junk_blanked"] += int(junk.sum())
        df[c] = s.mask(junk, "")
    for c in ("Contact ID", "RECORD ID", "Sr. No", "Company ID"):
        if c in df:
            df[c] = df[c].str.replace(r"\.0$", "", regex=True)
    for c in ("Email", "Alt Email"):
        if c in df:
            s = (
                df[c]
                .str.lower()
                .str.strip(" <>;,")
                .str.replace(r"^mailto:", "", regex=True)
            )
            bad = (s != "") & ~s.str.match(_EMAIL_RE)
            stats["emails_invalid_blanked"] += int(bad.sum())
            df[c] = s.mask(bad, "")
    if "Country" in df:
        uniq = df["Country"].unique()
        m = {u: canonical_country(u) for u in uniq}
        new = df["Country"].map(m)
        stats["countries_standardized"] += int((new != df["Country"]).sum())
        unknown = {
            u for u in uniq if u and COUNTRY_TO_ISO.get(_norm_country_key(u)) is None
        }
        stats["countries_unrecognized"] += int(df["Country"].isin(unknown).sum())
        df["Country"] = new
    if opts.standardize_companies and "Company Name" in df:
        pairs = (
            df[["Company Name", "Country"]].drop_duplicates()
            if "Country" in df
            else df[["Company Name"]].drop_duplicates().assign(Country="")
        )
        cache = {}
        for name, country in pairs.itertuples(index=False):
            iso = COUNTRY_TO_ISO.get(_norm_country_key(country), country)
            cache[(name, country)] = standardize_company_name(name, iso)[0] or name
        keys = list(
            zip(
                df["Company Name"],
                df["Country"] if "Country" in df else [""] * len(df),
                strict=True,
            )
        )
        new = pd.Series([cache[k] for k in keys], index=df.index)
        stats["company_names_standardized"] += int((new != df["Company Name"]).sum())
        df["Company Name"] = new
    return df


# -------------------------------------------------------------------- merge ----


class _DSU:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        root = i
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[i] != root:
            self.parent[i], i = root, self.parent[i]
        return root

    def union(self, i: int, j: int) -> None:
        a, b = self.find(i), self.find(j)
        if a != b:
            self.parent[a] = b


def _norm_str(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip().lower())


def _norm_li(v: Any) -> str:
    v = str(v or "").strip().lower()
    v = re.sub(r"^https?://", "", v)
    return re.sub(r"^www\.", "", v).rstrip("/")


def _norm_phone(v: Any) -> str:
    v = str(v or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return re.sub(r"[^\d+]", "", v)


def name_tokens(*vals: Any) -> set[str]:
    toks: set[str] = set()
    for v in vals:
        for t in re.split(r"[^a-z0-9]+", str(v or "").strip().lower()):
            if len(t) >= 2:
                toks.add(t)
    return toks


def names_compatible(a: set[str], b: set[str]) -> bool:
    """'alan siggart' ~ 'allan siggart' yes; 'gregory tan' ~ 'ken tan' no."""
    if not a or not b:
        return False
    if a <= b or b <= a:
        return True
    if not (a & b):
        return False
    ra, rb = a - b, b - a
    small, large = (ra, rb) if len(ra) <= len(rb) else (rb, ra)
    return all(any(t[:2] == u[:2] for u in large) for t in small)


_PRIORITY_BY_NAME: dict[str, int] = {}
_PRIORITY_BY_TYPE: dict[str, int] = {}
for _e in _RESULT_CODES["result_code_priority"]:
    _PRIORITY_BY_NAME[_e["name"].strip().lower()] = _e["order"]
    _t = _e["type"].strip().lower()
    _PRIORITY_BY_TYPE[_t] = max(_PRIORITY_BY_TYPE.get(_t, 0), _e["order"])


def priority(code: Any, code_type: Any) -> int:
    n = str(code or "").strip().lower()
    t = str(code_type or "").strip().lower()
    if n in _PRIORITY_BY_NAME:
        return _PRIORITY_BY_NAME[n]
    return _PRIORITY_BY_TYPE.get(t, 0)


def _try_parse(digits: str, regions: list[str]):
    if phonenumbers is None or not digits:
        return None
    for r in regions:
        try:
            num = phonenumbers.parse(digits, r)
            if phonenumbers.is_valid_number(num):
                return num
        except phonenumbers.NumberParseException:
            pass
    try:
        num = phonenumbers.parse("+" + digits.lstrip("+"), None)
        if phonenumbers.is_valid_number(num):
            return num
    except phonenumbers.NumberParseException:
        pass
    return None


def _split_glued(digits: str, regions: list[str], max_parts: int = 4) -> list:
    out, i, n = [], 0, len(digits)
    while i < n and len(out) < max_parts:
        hit = None
        for length in range(min(15, n - i), 6, -1):
            num = _try_parse(digits[i : i + length], regions)
            if num:
                hit = (num, length)
                break
        if hit is None:
            break
        out.append(hit[0])
        i += hit[1]
    return out


def repair_phones(rec: dict[str, Any], stats: Counter) -> bool:
    """Validate Phone 1-4 per country into dialer format (country code + digits).
    Fills or corrects Country from the numbers. False if no valid number left."""
    parts = []
    for c in PHONE_COLS:
        cell = str(rec.get(c, "") or "").strip()
        for p in _PHONE_SPLIT.split(cell):
            d = re.sub(r"\D", "", p)
            if d:
                parts.append(d)
    country = str(rec.get("Country", "") or "").strip()
    iso = COUNTRY_TO_ISO.get(_norm_country_key(country), "")
    regions = (
        [iso]
        if iso
        else REGION_TO_ISO.get(str(rec.get("Region", "")).strip().lower(), [])
    )
    valid = []
    for d in parts:
        if len(d) < 7:
            stats["phones_dropped"] += 1
            continue
        if len(d) <= 16:
            num = _try_parse(d, regions)
            if num:
                valid.append(num)
            else:
                stats["phones_dropped"] += 1
        else:
            rec_nums = _split_glued(d, regions)
            if rec_nums:
                stats["phones_unglued"] += len(rec_nums)
                valid.extend(rec_nums)
            else:
                stats["phones_dropped"] += 1
    seen, formatted = set(), []
    for num in valid:
        f = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)[1:]
        if f not in seen:
            seen.add(f)
            formatted.append((f, phonenumbers.region_code_for_number(num)))
    if not formatted:
        for c in PHONE_COLS:
            rec[c] = ""
        return False
    num_regions = [r for _, r in formatted]
    final_iso = iso if iso and iso in num_regions else num_regions[0]
    if final_iso != iso:
        new_country = ISO_TO_COUNTRY.get(final_iso)
        if new_country and new_country != country:
            stats["countries_filled" if not country else "countries_corrected"] += 1
            rec["Country"] = new_country
    formatted.sort(key=lambda t: t[1] != final_iso)
    for k, c in enumerate(PHONE_COLS):
        rec[c] = formatted[k][0] if k < len(formatted) else ""
    return True


def merge(
    records: list[dict[str, Any]],
    stats: Counter,
    validate_phones: bool,
    progress: ProgressFn = _noop,
) -> list[dict[str, Any]]:
    """contact-consolidator merge: link duplicates, keep the best record per group."""
    n = len(records)
    dsu = _DSU(n)
    email_map: dict[str, int] = {}
    alt_map: dict[str, int] = {}
    li_map: dict[str, int] = {}
    cid_map: dict[str, int] = {}
    nc_map: dict[str, int] = {}
    phone_groups: dict[str, list[int]] = {}
    toks_list: list[set[str]] = [set()] * n

    def link(key: str, m: dict[str, int], i: int) -> None:
        if key in m:
            dsu.union(i, m[key])
        else:
            m[key] = i

    for i, r in enumerate(records):
        em = str(r.get("Email", "")).lower()
        alt = str(r.get("Alt Email", "")).lower()
        em = em if _EMAIL_RE.match(em) else ""
        alt = alt if _EMAIL_RE.match(alt) else ""
        if em:
            link(em, email_map, i)
        if alt:
            link(alt, alt_map, i)
            if alt in email_map:
                dsu.union(i, email_map[alt])
            if em and em in alt_map:
                dsu.union(i, alt_map[em])
        li = _norm_li(r.get("Linkedin"))
        if li:
            link(li, li_map, i)
        cid = str(r.get("Contact ID", "")).strip()
        if cid:
            link(cid, cid_map, i)
        for c in PHONE_COLS:
            ph = _norm_phone(r.get(c))
            if len(ph) >= 7:
                phone_groups.setdefault(ph, []).append(i)
        toks_list[i] = name_tokens(*(r.get(c) for c in NAME_COLS))
        full = _norm_str(r.get("Full Name"))
        if not full:
            first, last = _norm_str(r.get("First Name")), _norm_str(r.get("Last Name"))
            full = f"{first} {last}".strip()
        company = _norm_str(r.get("Company Name"))
        if full and company:
            link(f"{full}:::{company}", nc_map, i)
        if i % 50000 == 0 and i:
            progress(0.1 + 0.3 * i / n, f"Linked {i:,} of {n:,} rows")

    # A shared phone links rows only when the names are compatible
    for idxs in phone_groups.values():
        idxs = list(dict.fromkeys(idxs))
        if len(idxs) < 2 or len(idxs) > 200:
            continue
        clusters: list[list[Any]] = []
        nameless = []
        for i in idxs:
            toks = toks_list[i]
            if not toks:
                nameless.append(i)
                continue
            for cl in clusters:
                if names_compatible(cl[1], toks):
                    dsu.union(i, cl[0])
                    cl[1] |= toks
                    break
            else:
                clusters.append([i, set(toks)])
        if len(clusters) > 1:
            stats["shared_mainlines_kept_apart"] += 1
        if nameless and len(clusters) == 1:
            for i in nameless:
                if not _EMAIL_RE.match(str(records[i].get("Email", "")).lower()):
                    dsu.union(i, clusters[0][0])

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(dsu.find(i), []).append(i)
    stats["contact_groups"] = len(groups)
    progress(0.45, f"{len(groups):,} unique contacts from {n:,} rows; merging")

    out = []
    for gi, idxs in enumerate(groups.values()):
        rows = [records[i] for i in idxs]
        if len(rows) == 1:
            base = dict(rows[0])
        else:
            for r in rows:
                r["_p"] = priority(r.get("Last Result Code"), r.get("Result Code Type"))
                r["_f"] = sum(1 for c in BASE_COLUMNS if str(r.get(c, "")).strip())
            rows.sort(
                key=lambda r: (
                    r["_p"],
                    r.get("_master", False),
                    r.get("_ts", 0.0),
                    r["_f"],
                ),
                reverse=True,
            )
            base = dict(rows[0])
            emails: list[str] = []
            phones: list[str] = []
            for r in rows:
                for c in ("Email", "Alt Email"):
                    for e in str(r.get(c, "")).lower().split(";"):
                        e = e.strip()
                        if e and _EMAIL_RE.match(e) and e not in emails:
                            emails.append(e)
                for c in PHONE_COLS:
                    ph = _norm_phone(r.get(c))
                    if ph and ph not in phones:
                        phones.append(ph)
            base_toks = name_tokens(*(base.get(c) for c in NAME_COLS))
            if any(not str(base.get(c, "")).strip() for c in NAME_COLS):
                for r in rows:
                    dt = name_tokens(*(r.get(c) for c in NAME_COLS))
                    if not dt or (base_toks and not names_compatible(base_toks, dt)):
                        continue
                    for c in NAME_COLS:
                        if (
                            not str(base.get(c, "")).strip()
                            and str(r.get(c, "")).strip()
                        ):
                            base[c] = r.get(c)
                    base_toks |= dt
            skip = {"Email", "Alt Email", *PHONE_COLS, *NAME_COLS}
            for c in MASTER_COLUMNS:
                if c in skip or str(base.get(c, "")).strip():
                    continue
                for r in rows:
                    v = str(r.get(c, "")).strip()
                    if v:
                        base[c] = r.get(c)
                        break
            base["Email"] = emails[0] if emails else ""
            base["Alt Email"] = "; ".join(emails[1:])
            for k, c in enumerate(PHONE_COLS):
                base[c] = phones[k] if k < len(phones) else ""
            ts = [r.get("_ts", 0.0) for r in rows if r.get("_ts")]
            if ts:
                base["Last Call Date"] = rows[
                    [r.get("_ts", 0.0) for r in rows].index(max(ts))
                ].get("Last Call Date", "")
        base["Merged Rows"] = len(rows)
        if validate_phones and phonenumbers is not None:
            if not repair_phones(base, stats):
                pass  # dropped below by the usefulness rule
        out.append(base)
        if gi % 50000 == 0 and gi:
            progress(0.45 + 0.35 * gi / len(groups), f"Merged {gi:,} contacts")
    return out


def is_useful(rec: dict[str, Any]) -> bool:
    """Keep a contact only with a phone and a name or email (contact-consolidator)."""
    has_phone = any(str(rec.get(c, "")).strip() for c in PHONE_COLS)
    has_id = any(str(rec.get(c, "")).strip() for c in (*NAME_COLS, "Email"))
    return has_phone and has_id


# ---------------------------------------------------------------------- DNC ----


def _phone_keys(p: str) -> set[str]:
    d = re.sub(r"\D", "", p or "")
    if len(d) < 7:
        return set()
    keys = {d, d.lstrip("0")}
    if d.startswith("00"):
        keys.add(d[2:])
    if phonenumbers is not None:
        try:
            num = phonenumbers.parse("+" + d.lstrip("0"), None)
            keys.add(str(num.national_number))
        except phonenumbers.NumberParseException:
            pass
    return {k for k in keys if len(k) >= 7}


def dnc_lookups(frames: list[pd.DataFrame]) -> tuple[set[str], set[str]]:
    emails: set[str] = set()
    phones: set[str] = set()
    for df in frames:
        for c in ("Email", "Alt Email"):
            if c in df:
                for v in df[c]:
                    v = str(v).strip().lower()
                    if _EMAIL_RE.match(v):
                        emails.add(v)
        for c in PHONE_COLS:
            if c in df:
                for v in df[c]:
                    phones |= _phone_keys(str(v))
    return emails, phones


def screen_dnc(rec: dict[str, Any], emails: set[str], phones: set[str]) -> str:
    """'' if clear; else the reason. Matches by email, or phone (any format)."""
    for c in ("Email", "Alt Email"):
        for e in str(rec.get(c, "")).lower().split(";"):
            if e.strip() and e.strip() in emails:
                return "DNC list (email)"
    for c in PHONE_COLS:
        if _phone_keys(str(rec.get(c, ""))) & phones:
            return "DNC list (phone)"
    if str(rec.get("DNC List?", "")).strip().lower() in _YES:
        return "marked DNC in source"
    if str(rec.get("Last Result Code", "")).strip().lower() == "do not call":
        return "result code Do Not Call"
    return ""


# -------------------------------------------------------------------- build ----


@dataclass
class BuildOptions:
    dayfirst: bool = False
    keep_latest: bool = True
    standardize_companies: bool = True
    validate_phones: bool = True
    drop_unusable: bool = True
    dnc_action: str = "flag"  # flag | remove
    excel_copy: bool = False


def build(
    raw: Iterable[str],
    master: Iterable[str] = (),
    dnc: Iterable[str] = (),
    opts: BuildOptions | None = None,
    write_dir: str | None = None,
    progress: ProgressFn = _noop,
    preview_rows: int = 50,
) -> dict[str, Any]:
    """02 dry run (write_dir=None) or 03 production run (writes a new folder)."""
    opts = opts or BuildOptions()
    t0 = time.time()
    stats: Counter = Counter()
    groups = {"raw": list(raw), "master": list(master), "dnc": list(dnc)}
    zips: list[dict[str, Any]] = []
    tables: list[SourceTable] = []
    frames: dict[str, list[pd.DataFrame]] = {"raw": [], "master": [], "dnc": []}
    for kind, paths in groups.items():
        for t, mapped in _iter_tables(
            kind, paths, zips, opts.dayfirst, keep_frames=True
        ):
            tables.append(t)
            if mapped is not None:
                mapped = mapped.copy()
                mapped["Source File"] = t.label
                frames[kind].append(mapped)
                progress(0.05, f"Read {t.label} ({t.rows:,} rows)")
    if not frames["raw"] and not frames["master"]:
        raise ValueError("No usable raw or master files. Run Scan & Check first.")

    progress(0.08, "Cleaning fields")
    parts = []
    for kind in ("master", "raw"):
        if frames[kind]:
            f = pd.concat(frames[kind], ignore_index=True, sort=False)
            f["_master"] = kind == "master"
            parts.append(f)
    df = pd.concat(parts, ignore_index=True, sort=False).fillna("")
    for c in MASTER_COLUMNS:
        if c not in df:
            df[c] = ""
    stats["rows_read"] = len(df)
    stats["raw_rows_read"] = int((~df["_master"].astype(bool)).sum())
    stats["master_rows_read"] = int(df["_master"].astype(bool).sum())
    df = _clean(df, opts, stats)
    when = _parse_dates(df["Last Call Date"], opts.dayfirst)
    df["_ts"] = when.map(lambda d: d.timestamp() if pd.notna(d) else 0.0)
    df["Last Call Date"] = when.dt.strftime("%Y-%m-%d %H:%M").fillna(
        df["Last Call Date"]
    )

    if opts.keep_latest:
        raw_mask = ~df["_master"].astype(bool) & (df["Contact ID"] != "")
        raw_ids = df[raw_mask].sort_values("_ts", ascending=False, kind="stable")
        keep = raw_ids.drop_duplicates("Contact ID", keep="first").index
        drop = raw_ids.index.difference(keep)
        stats["older_records_dropped"] = len(drop)
        df = df.drop(index=drop)

    progress(0.1, f"Merging duplicates across {len(df):,} rows")
    records = df.to_dict("records")
    del df
    merged = merge(records, stats, opts.validate_phones, progress)
    stats["duplicates_merged"] = len(records) - len(merged)
    del records

    progress(0.82, "Screening DNCs")
    dnc_emails, dnc_phones = dnc_lookups(frames["dnc"])
    stats["dnc_list_emails"] = len(dnc_emails)
    stats["dnc_list_rows"] = sum(len(f) for f in frames["dnc"])
    kept, dnc_out, dropped = [], [], 0
    reasons: Counter = Counter()
    for rec in merged:
        if opts.drop_unusable and not is_useful(rec):
            dropped += 1
            continue
        why = screen_dnc(rec, dnc_emails, dnc_phones)
        if why:
            reasons[why] += 1
            rec["DNC List?"] = "Yes"
            if why.startswith("DNC list"):
                rec["Last Result Code"] = "Do Not Call"
                rec["Result Code Type"] = "Invalid"
            dnc_out.append(rec)
            if opts.dnc_action == "remove":
                continue
        kept.append(rec)
    stats["unusable_dropped"] = dropped
    stats["dnc_flagged"] = sum(reasons.values())
    for k, v in reasons.items():
        stats[f"dnc: {k}"] = v

    progress(0.88, "Standardizing regions")
    master = pd.DataFrame(kept, columns=MASTER_COLUMNS).fillna("")
    region_changes = 0
    if len(master):
        pairs = master[["Country", "Region"]].drop_duplicates()
        rmap = {(c, r): region_for(c, r) for c, r in pairs.itertuples(index=False)}
        new = pd.Series(
            [
                rmap[(c, r)]
                for c, r in zip(master["Country"], master["Region"], strict=True)
            ],
            index=master.index,
        )
        region_changes = int((new != master["Region"]).sum())
        master["Region"] = new
    stats["regions_standardized"] = region_changes
    stats["no_region"] = int((master["Region"] == "").sum()) if len(master) else 0
    stats["master_list_rows"] = len(master)
    dnc_df = pd.DataFrame(dnc_out, columns=MASTER_COLUMNS).fillna("")

    usable = [t for t in tables if t.status in ("OK", "Warning")]
    summary = {
        "mode": "production" if write_dir else "dry_run",
        "raw_files_used": sum(1 for t in usable if t.kind == "raw"),
        "files_excluded": sum(1 for t in tables if t.status == "Error"),
        **{k: int(v) for k, v in stats.items()},
        "phone_validation": "on" if (opts.validate_phones and phonenumbers) else "off",
        "seconds": round(time.time() - t0, 1),
    }
    result: dict[str, Any] = {
        "summary": summary,
        "files": [t.as_row() for t in tables],
        "zips": zips,
        "columns": MASTER_COLUMNS,
        "preview": master.head(preview_rows).to_dict("records"),
        "fingerprint": fingerprint(groups),
        "options": asdict(opts),
        "outputs": {},
    }
    if write_dir:
        progress(0.9, "Writing the Master List")
        result["outputs"] = write_outputs(
            Path(write_dir), master, dnc_df, result, groups, opts
        )
        result["summary"]["seconds"] = round(time.time() - t0, 1)
    progress(1.0, "Done")
    return result


def write_outputs(
    root: Path,
    master: pd.DataFrame,
    dnc_df: pd.DataFrame,
    result: dict[str, Any],
    groups: dict[str, list[str]],
    opts: BuildOptions,
) -> dict[str, str]:
    """Write a new, timestamped folder; never overwrite an earlier run."""
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = root / f"MatchLink_MasterList_{stamp}"
    k = 1
    while out.exists():
        k += 1
        out = root / f"MatchLink_MasterList_{stamp}_{k}"
    out.mkdir()
    files: dict[str, str] = {}
    p = out / "master_list.csv"
    master.to_csv(p, index=False, encoding="utf-8-sig")
    files["master_list"] = str(p)
    p = out / "dnc_contacts.csv"
    dnc_df.to_csv(p, index=False, encoding="utf-8-sig")
    files["dnc_contacts"] = str(p)
    if opts.excel_copy and len(master) <= EXCEL_MAX_ROWS:
        p = out / "master_list.xlsx"
        _write_xlsx_fast(p, master)
        files["master_list_xlsx"] = str(p)
    p = out / "run_report.xlsx"
    write_report(p, result)
    files["run_report"] = str(p)
    manifest = {
        "tool": "MatchLink 2 Auto-Unzip",
        "created": datetime.now().isoformat(timespec="seconds"),
        "inputs": groups,
        "fingerprint": result["fingerprint"],
        "options": result["options"],
        "summary": result["summary"],
        "files": [
            {k: f[k] for k in ("label", "kind", "sha1", "status", "rows")}
            for f in result["files"]
        ],
        "outputs": {k: Path(v).name for k, v in files.items()},
    }
    p = out / "manifest.json"
    p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    files["manifest"] = str(p)
    files["folder"] = str(out)
    return files


def _write_xlsx_fast(path: Path, df: pd.DataFrame) -> None:
    from openpyxl import Workbook

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Master List")
    ws.append(list(df.columns))
    for row in df.itertuples(index=False):
        ws.append([str(v) for v in row])
    wb.save(path)


def write_report(path: Path | io.BytesIO, result: dict[str, Any]) -> None:
    """Summary, Files and Zips sheets for the audit trail."""
    summary = pd.DataFrame(
        [
            {"Item": k, "Value": v}
            for k, v in (result.get("summary") or result.get("totals") or {}).items()
        ]
    )
    files = pd.DataFrame(result.get("files", []))
    if len(files):
        cols = [
            "label",
            "kind",
            "status",
            "notes",
            "rows",
            "blank_rows",
            "contacts",
            "date_min",
            "date_max",
            "columns",
            "missing",
            "unmapped",
            "mapped",
            "folder",
            "encoding",
            "sha1",
        ]
        files = files[[c for c in cols if c in files]]
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        summary.to_excel(w, sheet_name="Summary", index=False)
        files.to_excel(w, sheet_name="Files", index=False)
        pd.DataFrame(result.get("zips", [])).to_excel(w, sheet_name="Zips", index=False)
        if "coverage" in result:
            pd.DataFrame(
                [
                    {"Master column": k, "Files with it": v}
                    for k, v in result["coverage"].items()
                ]
            ).to_excel(w, sheet_name="Columns", index=False)
            pd.DataFrame(
                result.get("extra_columns", []),
                columns=["Campaign-specific column", "Files"],
            ).to_excel(w, sheet_name="Extra Columns", index=False)
