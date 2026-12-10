"""
MatchLink 2 API — all-in-one formatter.

Keeps every original Match-Link endpoint (/api/parse-headers, /api/template,
/api/download) working exactly as before, and adds:

* /api/analyze  — headers, row count and auto-detected columns
* /api/format   — company name standardization, Company ID assignment,
                  employee size + turnover banding, contact hygiene, review
                  flags, edit log and company registry, plus the original
                  Cleaned Name / LEFT 25/15/10 helper columns.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from matchlink import (
    FormatOptions,
    detect_columns,
    eoc,
    gems,
    get_column_letter,
    rawfeed,
    run_pipeline,
)
from matchlink import __version__ as ML_VERSION
from matchlink.checklists import DEFAULT_EXCLUDED, TitleScreener, parse_list
from matchlink.ids import load_registry_rows
from matchlink.names import clean_company_name, standardize_legal_suffixes
from matchlink.research import claude_configured
from matchlink.sheetdb import DB_COLUMNS, SheetDatabase, connection_mode

# CODE_DIR holds the page and bundled files. APP_DIR holds what MatchLink writes
# (settings, research cache, output); in the portable exe that is the folder the
# exe sits in, since the code itself is unpacked to a temporary folder.
CODE_DIR = Path(__file__).resolve().parent


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return CODE_DIR


APP_DIR = _app_dir()
RESEARCH_CACHE = str(APP_DIR / "research_cache.json")
CONFIG_PATH = APP_DIR / "matchlink_config.json"


def load_config() -> dict[str, Any]:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def get_title_lists() -> dict[str, list[str]]:
    t = load_config().get("title_lists") or {}
    return {
        "approved": list(t.get("approved", [])),
        "excluded": list(t.get("excluded", DEFAULT_EXCLUDED)),
        "target_keywords": list(t.get("target_keywords", [])),
    }


def get_title_screener() -> TitleScreener:
    return TitleScreener(**get_title_lists())


def get_database() -> SheetDatabase | None:
    db = load_config().get("database") or {}
    if not db.get("url"):
        return None
    try:
        return SheetDatabase(db["url"], db.get("token", ""))
    except ValueError:
        return None


__all__ = [
    "BoundedResultStore",
    "app",
    "clean_company_name",
    "get_column_letter",
    "get_file_type",
    "load_dataframe",
    "parse_headers",
    "standardize_legal_suffixes",
]

app = FastAPI(
    title="MatchLink 2 API",
    version=ML_VERSION,
    description=(
        "All-in-one formatter: company name standardization, Company ID "
        "assignment, employee size and turnover banding, contact hygiene, and "
        "Excel lookup helper columns."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def revalidate_page_files(request: Request, call_next):
    """The page and its scripts/styles are re-checked on every load (a quick
    304 when unchanged), so an update shows up on a normal reload instead of
    the browser running a stale cached copy."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


class BoundedResultStore:
    """Thread-safe bounded in-memory store with TTL to prevent memory exhaustion."""

    def __init__(self, max_items: int = 100, ttl_seconds: int = 1800) -> None:
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._store: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def _evict_expired(self) -> None:
        now = time.time()
        expired = [
            k
            for k, v in self._store.items()
            if now - v.get("created_at", 0) > self.ttl_seconds
        ]
        for k in expired:
            self._store.pop(k, None)

    def set(self, key: str, data: bytes, fmt: str, filename: str = "") -> None:
        self._evict_expired()
        if len(self._store) >= self.max_items:
            self._store.popitem(last=False)
        self._store[key] = {
            "data": data,
            "format": fmt,
            "filename": filename,
            "created_at": time.time(),
        }

    def get(self, key: str) -> dict[str, Any] | None:
        self._evict_expired()
        return self._store.get(key)

    def pop(self, key: str) -> dict[str, Any] | None:
        self._evict_expired()
        return self._store.pop(key, None)

    def __contains__(self, key: str) -> bool:
        self._evict_expired()
        return key in self._store


results_store = BoundedResultStore(max_items=100, ttl_seconds=1800)
# EOC Break: uploaded / fetched source files kept between analyze and report
eoc_sources = BoundedResultStore(max_items=20, ttl_seconds=3600)


# ---------------------------------------------------------------------------
# File loading (original behaviour)
# ---------------------------------------------------------------------------


def get_file_type(file_name: str | None, content_type: str = "") -> str:
    file_name = (file_name or "").lower()
    content_type = (content_type or "").lower()

    ext = file_name.split(".")[-1] if "." in file_name else ""
    if ext == "csv" or "csv" in content_type:
        return "csv"
    elif ext in ["xlsx", "xls"] or "sheet" in content_type or "excel" in content_type:
        return "excel"
    elif (
        ext == "txt"
        or "text" in content_type
        or "plain" in content_type
        or file_name == "blob"
    ):
        return "text"
    return "text"


def parse_headers(
    file_bytes: bytes, file_name: str | None, content_type: str = ""
) -> list[str]:
    ftype = get_file_type(file_name, content_type)
    if ftype == "csv":
        df = pd.read_csv(io.BytesIO(file_bytes), nrows=2)
    elif ftype == "excel":
        df = pd.read_excel(io.BytesIO(file_bytes), nrows=2)
    elif ftype == "text":
        df = pd.DataFrame(columns=["Company Name"])
    else:
        raise ValueError("Unsupported file format. Please upload CSV, Excel, or TXT.")
    return [str(col) for col in df.columns]


def load_dataframe(
    file_bytes: bytes, file_name: str | None, content_type: str = ""
) -> pd.DataFrame:
    ftype = get_file_type(file_name, content_type)
    if ftype == "csv":
        return pd.read_csv(io.BytesIO(file_bytes))
    elif ftype == "excel":
        return pd.read_excel(io.BytesIO(file_bytes))
    elif ftype == "text":
        text = file_bytes.decode("utf-8", errors="ignore")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return pd.DataFrame({"Company Name": lines})
    else:
        raise ValueError("Unsupported file format. Please upload CSV, Excel, or TXT.")


def load_dataframe_as_text(
    file_bytes: bytes, file_name: str | None, content_type: str = ""
) -> pd.DataFrame:
    """MatchLink 2 loader: read every cell as text so phone numbers and IDs are
    never turned into floats / scientific notation."""
    ftype = get_file_type(file_name, content_type)
    if ftype == "csv":
        return pd.read_csv(io.BytesIO(file_bytes), dtype=str, keep_default_na=False)
    if ftype == "excel":
        return pd.read_excel(io.BytesIO(file_bytes), dtype=str, keep_default_na=False)
    return load_dataframe(file_bytes, file_name, content_type)


def _autosize(worksheet: Any, sample_rows: int = 300) -> None:
    for col in worksheet.iter_cols(max_row=min(worksheet.max_row, sample_rows)):
        max_len = max(len(str(c.value or "")) for c in col)
        worksheet.column_dimensions[col[0].column_letter].width = min(
            max(max_len + 3, 10), 60
        )


# ---------------------------------------------------------------------------
# Original endpoints
# ---------------------------------------------------------------------------


@app.post("/api/parse-headers")
async def api_parse_headers(file: UploadFile = File(...)) -> dict[str, list[str]]:
    try:
        content = await file.read()
        headers = parse_headers(content, file.filename, file.content_type or "")
        return {"headers": headers}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error parsing headers: {str(e)}")


@app.post("/api/template")
async def api_template(
    file: UploadFile = File(...),
    company_col: str = Form(...),
    export_format: str = Form("excel"),
    deduplicate: bool = Form(True),
) -> dict[str, Any]:
    """Original Match-Link templater, unchanged output."""
    try:
        content = await file.read()
        df = load_dataframe(content, file.filename, file.content_type or "")

        if company_col not in df.columns:
            if "Company Name" in df.columns:
                company_col = "Company Name"
            else:
                available = list(df.columns)
                raise ValueError(
                    f"Column '{company_col}' not found in file. Available: {available}"
                )

        if deduplicate:
            df = df.drop_duplicates().reset_index(drop=True)
        else:
            df = df.reset_index(drop=True)

        cleaned_col_name = "Cleaned Name (exact match, no spaces/chars)"
        df[cleaned_col_name] = df[company_col].apply(clean_company_name)

        cleaned_col_idx = list(df.columns).index(cleaned_col_name) + 1
        col_letter = get_column_letter(cleaned_col_idx)

        df["by Left 25 Characters"] = [
            f"=LEFT({col_letter}{i}, 25)" for i in range(2, len(df) + 2)
        ]
        df["by Left 15 Characters"] = [
            f"=LEFT({col_letter}{i}, 15)" for i in range(2, len(df) + 2)
        ]
        df["by Left 10 Characters"] = [
            f"=LEFT({col_letter}{i}, 10)" for i in range(2, len(df) + 2)
        ]

        download_id = str(uuid.uuid4())

        if export_format == "csv":
            csv_buffer = io.StringIO()
            df.to_csv(csv_buffer, index=False)
            results_store.set(download_id, csv_buffer.getvalue().encode("utf-8"), "csv")
        else:
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name="Templated List", index=False)
                _autosize(writer.book["Templated List"])
            output.seek(0)
            results_store.set(download_id, output.getvalue(), "excel")

        return {"download_id": download_id, "total_records": len(df)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Templating failed: {str(e)}")


# ---------------------------------------------------------------------------
# MatchLink 2 endpoints
# ---------------------------------------------------------------------------


def _db_status(db: SheetDatabase | None) -> dict[str, Any]:
    if db is None:
        return {"configured": False, "mode": "", "can_write": False, "url": ""}
    shown = db.url if db.mode == "sheet_link" else db.url[:60] + "..."
    return {
        "configured": True,
        "mode": db.mode,
        "can_write": db.can_write,
        "url": shown,
    }


@app.get("/api/gems")
async def api_gems() -> dict[str, Any]:
    """The copy-paste Gem prompts (GAB's GEM MASTERLIST)."""
    return {
        "source": gems.SOURCE,
        "placeholder": gems.PLACEHOLDER,
        "gems": gems.list_gems(),
    }


@app.get("/api/gems/{filename}")
async def api_gem_download(filename: str, items: str = "") -> Response:
    """Download one prompt as <id>.md (optional `items` fills the list), or all.md."""
    gem_id = filename.removesuffix(".md")
    if gem_id == "all":
        text, name = gems.all_markdown(), "gem_prompts.md"
    else:
        try:
            text = gems.fill(gems.get_text(gem_id), items)
        except KeyError:
            raise HTTPException(404, "Unknown prompt") from None
        name = f"{gem_id}.md"
    return Response(
        text.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.get("/api/gems-sfx")
async def api_gems_sfx() -> dict[str, Any]:
    """Easter egg: your own Domain Expansion clip, if static/sfx has one."""
    clip = STATIC_DIR / "sfx" / "domain_expansion.mp3"
    return {"url": "/static/sfx/domain_expansion.mp3" if clip.is_file() else None}


@app.get("/api/title-lists")
async def api_title_lists() -> dict[str, Any]:
    return get_title_lists()


@app.post("/api/title-lists")
async def api_title_lists_save(
    approved: str = Form(""),
    excluded: str = Form(""),
    target_keywords: str = Form(""),
) -> dict[str, Any]:
    """Save the Job Title Screener lists (one entry per line)."""
    cfg = load_config()
    cfg["title_lists"] = {
        "approved": parse_list(approved),
        "excluded": parse_list(excluded),
        "target_keywords": parse_list(target_keywords),
    }
    save_config(cfg)
    return get_title_lists()


@app.get("/api/database")
async def api_database_status() -> dict[str, Any]:
    return _db_status(get_database())


@app.post("/api/database")
async def api_database_connect(
    url: str = Form(""), token: str = Form("")
) -> dict[str, Any]:
    """Save the database connection after checking it can be read."""
    url, token = url.strip(), token.strip()
    if not url:
        cfg = load_config()
        cfg.pop("database", None)
        save_config(cfg)
        return _db_status(None)
    if not connection_mode(url):
        raise HTTPException(
            400,
            "Use a Google Sheets link or an Apps Script web-app URL ending in /exec.",
        )
    try:
        db = SheetDatabase(url, token)
        rows = await asyncio.to_thread(db.fetch)
    except Exception as e:
        raise HTTPException(400, f"Could not read the database: {e}")
    cfg = load_config()
    cfg["database"] = {"url": url, "token": token}
    save_config(cfg)
    return {**_db_status(db), "companies": len(rows)}


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": ML_VERSION,
        "claude_research_configured": claude_configured(),
    }


@app.post("/api/analyze")
async def api_analyze(file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        content = await file.read()
        df = load_dataframe_as_text(content, file.filename, file.content_type or "")
        headers = [str(c) for c in df.columns]
        return {
            "headers": headers,
            "rows": len(df),
            "detected": detect_columns(headers),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error reading file: {str(e)}")


def _read_registry(content: bytes, filename: str | None) -> list[tuple[str, str]]:
    ftype = get_file_type(filename)
    if ftype == "excel":
        sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, dtype=str)
        df = sheets.get("Company Registry", next(iter(sheets.values())))
    elif ftype == "csv":
        df = pd.read_csv(io.BytesIO(content), dtype=str)
    else:
        raise ValueError("Company registry must be CSV or Excel.")
    headers = [str(c) for c in df.columns]
    id_col = (
        "Company ID"
        if "Company ID" in headers
        else detect_columns(headers)["company_id"]
    )
    name_col = (
        "Standardized Company Name"
        if "Standardized Company Name" in headers
        else detect_columns(headers)["company"]
    )
    if not id_col or not name_col:
        raise ValueError(
            "Company registry needs a 'Company ID' column and a company name column."
        )
    return load_registry_rows(df.to_dict("records"), id_col, name_col)


def _blank(v: str | None) -> str | None:
    return v if v and v.strip() else None


def _json_safe(v: Any) -> Any:
    if isinstance(v, float) and math.isnan(v):
        return ""
    return v


@app.post("/api/format")
async def api_format(
    file: UploadFile = File(...),
    company_col: str = Form(...),
    country_col: str = Form(""),
    employee_col: str = Form(""),
    turnover_col: str = Form(""),
    industry_col: str = Form(""),
    company_id_col: str = Form(""),
    export_format: str = Form("excel"),
    deduplicate: bool = Form(True),
    clean_contacts: bool = Form(True),
    flag_contact_dupes: bool = Form(True),
    flag_dnc: bool = Form(True),
    fuzzy_threshold: int = Form(92),
    auto_merge_fuzzy: bool = Form(False),
    id_prefix: str = Form("CMP"),
    revenue_unit: str = Form("units"),
    uppercase_names: bool = Form(True),
    mask_log: bool = Form(True),
    research: bool = Form(False),
    research_providers: str = Form("wikidata"),
    research_limit: int = Form(25),
    use_database: bool = Form(True),
    save_to_database: bool = Form(True),
    verify_contacts: bool = Form(False),
    verify_mx: bool = Form(False),
    screen_titles: bool = Form(False),
    registry_file: UploadFile | None = File(None),
) -> dict[str, Any]:
    try:
        content = await file.read()
        df = load_dataframe_as_text(content, file.filename, file.content_type or "")
        if company_col not in df.columns and "Company Name" in df.columns:
            company_col = "Company Name"

        registry_pairs: list[tuple[str, str]] = []
        if registry_file is not None and registry_file.filename:
            reg_bytes = await registry_file.read()
            if reg_bytes:
                registry_pairs = _read_registry(reg_bytes, registry_file.filename)

        opts = FormatOptions(
            company_col=company_col,
            country_col=_blank(country_col),
            employee_col=_blank(employee_col),
            turnover_col=_blank(turnover_col),
            industry_col=_blank(industry_col),
            company_id_col=_blank(company_id_col),
            deduplicate=deduplicate,
            clean_contacts=clean_contacts,
            flag_contact_dupes=flag_contact_dupes,
            flag_dnc=flag_dnc,
            fuzzy_threshold=max(0, min(100, int(fuzzy_threshold))),
            auto_merge_fuzzy=auto_merge_fuzzy,
            id_prefix=id_prefix or "CMP",
            revenue_unit=revenue_unit
            if revenue_unit in ("units", "thousands", "millions")
            else "units",
            uppercase_names=uppercase_names,
            mask_log=mask_log,
            research=research,
            research_providers=[x for x in research_providers.split(",") if x.strip()],
            research_limit=max(0, min(500, int(research_limit))),
            research_cache_path=RESEARCH_CACHE,
            verify_contacts=verify_contacts,
            verify_mx=verify_contacts and verify_mx,
            title_screener=get_title_screener() if screen_titles else None,
        )
        # Online research can take a while; keep the server responsive.
        db = get_database() if use_database else None
        db_rows: list[dict[str, str]] = []
        db_error = ""
        if db is not None:
            try:
                db_rows = await asyncio.to_thread(db.fetch)
            except Exception as e:  # keep formatting even if the sheet is down
                db_error = f"Could not read company database: {e}"
        result = await asyncio.to_thread(
            run_pipeline, df, opts, registry_pairs, None, db_rows
        )
        db_saved: dict[str, Any] = {"added": 0, "updated": 0}
        if db is not None and not db_error and result.database_updates:
            if save_to_database and db.can_write:
                try:
                    db_saved = await asyncio.to_thread(
                        db.upsert, result.database_updates
                    )
                except Exception as e:
                    db_error = f"Could not save to company database: {e}"
            elif save_to_database:
                db_error = (
                    "Database is read-only (sheet link): new companies are listed "
                    "in the Database Updates sheet; connect the Apps Script to save."
                )
        result.summary.update(
            database=_db_status(db)["mode"] if db else "off",
            database_rows_added=db_saved.get("added", 0),
            database_rows_updated=db_saved.get("updated", 0),
            database_problem=db_error,
        )
        db_updates_df = pd.DataFrame(result.database_updates, columns=DB_COLUMNS)

        data = result.data
        review_cols = [
            c
            for c in [
                company_col,
                "Company ID" if "Company ID" in data.columns else opts.company_id_col,
                "Standardized Company Name",
                "Employee Size (Std)",
                "Turnover (Std)",
                "Industry (Std)",
                "Duplicate Of",
                "DNC Flag",
                "Research Sources",
                "Review Flags",
            ]
            if c and c in data.columns
        ]
        review = data.loc[data["Review Flags"] != "", review_cols].copy()
        review.insert(0, "Row", review.index + 2)

        summary_df = pd.DataFrame(
            [
                {"Metric": k, "Value": json.dumps(v) if isinstance(v, list) else v}
                for k, v in result.summary.items()
            ]
            + [
                {"Metric": f"column: {k}", "Value": json.dumps(v)}
                for k, v in result.columns_used.items()
            ]
        )

        download_id = str(uuid.uuid4())
        if export_format == "csv":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for name, frame in [
                    ("formatted_list.csv", data),
                    ("review_queue.csv", review),
                    ("company_registry.csv", result.registry),
                    ("database_updates.csv", db_updates_df),
                    ("edit_log.csv", result.edit_log),
                    ("summary.csv", summary_df),
                ]:
                    zf.writestr(name, frame.to_csv(index=False).encode("utf-8-sig"))
            results_store.set(download_id, buf.getvalue(), "zip")
        else:
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                for sheet, frame in [
                    ("Formatted List", data),
                    ("Review Queue", review),
                    ("Company Registry", result.registry),
                    ("Database Updates", db_updates_df),
                    ("Edit Log", result.edit_log),
                    ("Summary", summary_df),
                ]:
                    frame.to_excel(writer, sheet_name=sheet, index=False)
                    ws = writer.book[sheet]
                    ws.freeze_panes = "A2"
                    _autosize(ws)
            results_store.set(download_id, output.getvalue(), "excel2")

        preview_cols = [
            c
            for c in [
                company_col,
                "Company ID" if "Company ID" in data.columns else opts.company_id_col,
                "Standardized Company Name",
                opts.employee_col,
                "Employee Size (Std)",
                opts.turnover_col,
                "Turnover (Std)",
                opts.industry_col,
                "Industry (Std)",
                "Duplicate Of",
                "DNC Flag",
                "Research Sources",
                "Review Flags",
            ]
            if c and c in data.columns
        ]
        preview_cols = list(dict.fromkeys(preview_cols))
        preview = [
            {c: _json_safe(row[c]) for c in preview_cols}
            for _, row in data.head(25).iterrows()
        ]

        return {
            "download_id": download_id,
            "total_records": len(data),
            "summary": result.summary,
            "columns_used": result.columns_used,
            "preview_columns": preview_cols,
            "preview": preview,
            "format": "csv" if export_format == "csv" else "excel",
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Formatting failed: {str(e)}")


# ---------------------------------------------------------------------------
# EOC Break (End of Campaign report)
# ---------------------------------------------------------------------------


def _eoc_source(source_id: str) -> dict[str, Any]:
    src = eoc_sources.get(source_id)
    if not src:
        raise HTTPException(404, "The list has expired. Load it again.")
    return src


def _eoc_parse(src: dict[str, Any], sheet: str, dirty: bool, mapping: str = ""):
    sheets = eoc.read_sheets(src["data"], src["filename"])
    m = json.loads(mapping) if mapping else None
    return eoc.parse(sheets, sheet or None, dirty=dirty, mapping=m)


def _eoc_view(parsed, overrides: dict[str, str] | None = None) -> dict[str, Any]:
    classes = eoc.classify_codes(parsed.records, overrides)
    codes = [
        {
            "code": code,
            "count": n,
            "category": classes.get(code, "Cleansed"),
            "default": eoc.default_category(code)
            if code != eoc.BLANK_CODE
            else "Cleansed",
        }
        for code, n in eoc.code_counts(parsed.records)
    ]
    missing = [c for c, v in parsed.mapping.items() if not v]
    return {
        "sheet_names": parsed.sheet_names,
        "sheet": parsed.sheet,
        "headers": [h for h in parsed.headers if h],
        "mapping": parsed.mapping,
        "unmapped": missing,
        "codes": codes,
        "cleaning": parsed.cleaning,
        "stats": eoc.stats(parsed.records, classes),
        "preview": parsed.records[:50],
        "columns": eoc.EXTRACT_COLS,
    }


@app.post("/api/eoc/analyze")
async def api_eoc_analyze(
    file: UploadFile | None = File(None),
    sheet_url: str = Form(""),
    source_id: str = Form(""),
    sheet: str = Form(""),
    dirty: bool = Form(True),
    mapping: str = Form(""),
    overrides: str = Form(""),
) -> dict[str, Any]:
    """Load a call list (upload, Google Sheet link, or earlier source_id)."""
    try:
        if source_id:
            src = _eoc_source(source_id)
        else:
            if file is not None and file.filename:
                data, name = await file.read(), file.filename
            elif sheet_url.strip():
                data = await asyncio.to_thread(
                    eoc.fetch_google_sheet, sheet_url.strip()
                )
                name = "Google Sheet.xlsx"
            else:
                raise HTTPException(400, "Upload a file or paste a Google Sheets link.")
            source_id = uuid.uuid4().hex
            eoc_sources.set(source_id, data, "eoc", name)
            src = _eoc_source(source_id)
        parsed = await asyncio.to_thread(_eoc_parse, src, sheet, dirty, mapping)
        if not parsed.mapping.get("Result Code"):
            raise HTTPException(
                400,
                "No Result Code column found. Pick it under Column mapping, "
                "or check the sheet / header row.",
            )
        view = _eoc_view(parsed, json.loads(overrides) if overrides else None)
        campaign = (
            eoc.campaign_from_filename(src["filename"])
            if src["filename"] != "Google Sheet.xlsx"
            else ""
        )
        return {
            "source_id": source_id,
            "filename": src["filename"],
            "campaign": campaign,
            **view,
        }
    except HTTPException:
        raise
    except (ValueError, PermissionError, OSError) as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, f"Could not read the list: {e}")


@app.post("/api/eoc/report")
async def api_eoc_report(
    source_id: str = Form(...),
    sheet: str = Form(""),
    dirty: bool = Form(True),
    mapping: str = Form(""),
    overrides: str = Form(""),
    campaign: str = Form(""),
    export_cleansed: bool = Form(False),
    export_all: bool = Form(False),
    export_cleaned_source: bool = Form(False),
) -> dict[str, Any]:
    """Build the End of Campaign workbook with the chosen classification."""
    src = _eoc_source(source_id)
    try:
        parsed = await asyncio.to_thread(_eoc_parse, src, sheet, dirty, mapping)
        if not parsed.mapping.get("Result Code"):
            raise HTTPException(400, "Map the Result Code column first.")
        classes = eoc.classify_codes(
            parsed.records, json.loads(overrides) if overrides else None
        )
        data, counts = await asyncio.to_thread(
            eoc.build_workbook,
            parsed.records,
            classes,
            export_cleansed,
            export_all,
            export_cleaned_source and dirty,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Could not build the report: {e}")
    filename = eoc.report_filename(campaign)
    download_id = uuid.uuid4().hex
    results_store.set(download_id, data, "eoc", filename)
    return {
        "download_id": download_id,
        "filename": filename,
        "stats": eoc.stats(parsed.records, classes),
        "counts": counts,
    }


@app.get("/api/download/{download_id}")
async def api_download(download_id: str) -> StreamingResponse:
    stored = results_store.pop(download_id)
    if not stored:
        raise HTTPException(
            status_code=404,
            detail="File has expired or is invalid. Please run the templater again.",
        )

    file_bytes: bytes = stored["data"]
    fmt: str = stored["format"]

    if stored.get("filename"):
        from urllib.parse import quote

        fname = stored["filename"]
        ascii_name = fname.encode("ascii", "replace").decode().replace('"', "'")
        return StreamingResponse(
            io.BytesIO(file_bytes),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(fname)}"
            },
        )
    if fmt == "csv":
        media, fname = "text/csv", "templated_companies.csv"
    elif fmt == "excel2":
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        fname = "matchlink2_formatted.xlsx"
    elif fmt == "zip":
        media, fname = "application/zip", "matchlink2_output.zip"
    else:
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        fname = "templated_companies.xlsx"
    return StreamingResponse(
        io.BytesIO(file_bytes),
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


# ---------------------------------------------------------------------------
# Auto-Unzip (raw Incall zips -> Master List), run as background jobs
# ---------------------------------------------------------------------------

UPLOAD_ROOT = Path(tempfile.gettempdir()) / "matchlink2_uploads"
DEFAULT_OUTPUT = APP_DIR / "output"
RAW_JOBS: OrderedDict[str, dict[str, Any]] = OrderedDict()
_RAW_LOCK = threading.Lock()
_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def _local_paths_allowed(request: Request) -> bool:
    """Server folders can be read/written only by the person at this computer."""
    if os.environ.get("MATCHLINK_ALLOW_LOCAL_PATHS") == "1":
        return True
    host = request.client.host if request.client else ""
    return host in _LOCAL_HOSTS


def _split_paths(text: str) -> list[str]:
    return [ln.strip().strip('"') for ln in (text or "").splitlines() if ln.strip()]


def _check_paths(request: Request, paths: list[str]) -> None:
    if _local_paths_allowed(request):
        return
    root = UPLOAD_ROOT.resolve()
    for p in paths:
        if root not in Path(p).resolve().parents and Path(p).resolve() != root:
            raise HTTPException(
                403,
                "Folder paths on the server can only be used from this computer. "
                "Upload the files instead.",
            )


def _raw_options(form: dict[str, Any]) -> rawfeed.BuildOptions:
    def flag(name: str, default: bool) -> bool:
        v = form.get(name)
        return default if v is None else str(v).lower() in ("1", "true", "on", "yes")

    return rawfeed.BuildOptions(
        dayfirst=flag("dayfirst", False),
        keep_latest=flag("keep_latest", True),
        standardize_companies=flag("standardize_companies", True),
        validate_phones=flag("validate_phones", True),
        drop_unusable=flag("drop_unusable", True),
        dnc_action="remove" if form.get("dnc_action") == "remove" else "flag",
        excel_copy=flag("excel_copy", False),
    )


def _run_raw_job(job_id: str) -> None:
    job = RAW_JOBS[job_id]

    def progress(p: float, msg: str) -> None:
        job["progress"] = round(max(job["progress"], p), 3)
        job["message"] = msg

    try:
        with _RAW_LOCK:  # one heavy job at a time
            job["status"] = "running"
            a = job["args"]
            if job["step"] == "scan":
                res = rawfeed.scan(
                    a["raw"], a["master"], a["dnc"], a["options"].dayfirst, progress
                )
            else:
                res = rawfeed.build(
                    a["raw"],
                    a["master"],
                    a["dnc"],
                    a["options"],
                    write_dir=a["output_dir"] if job["step"] == "production" else None,
                    progress=progress,
                )
            buf = io.BytesIO()
            rawfeed.write_report(buf, res)
            job["report"] = buf.getvalue()
            job["result"] = res
            job["status"] = "done"
            job["progress"] = 1.0
    except Exception as e:  # reported to the page
        job["status"] = "error"
        job["error"] = str(e)
    finally:
        job["finished"] = time.time()


@app.post("/api/raw/upload")
async def api_raw_upload(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    """Save uploaded zips / CSVs into a new folder; returns that folder's path."""
    folder = UPLOAD_ROOT / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for f in files:
        name = re.sub(r"[^\w .()\-]", "_", Path(f.filename or "file").name)[:150]
        (folder / name).write_bytes(await f.read())
        names.append(name)
    return {"path": str(folder), "files": names}


@app.post("/api/raw/jobs")
async def api_raw_start(request: Request) -> dict[str, Any]:
    """Start step 'scan', 'dry_run' or 'production'."""
    form = dict(await request.form())
    step = str(form.get("step", ""))
    if step not in ("scan", "dry_run", "production"):
        raise HTTPException(400, "step must be scan, dry_run or production")
    raw = _split_paths(str(form.get("raw", "")))
    master = _split_paths(str(form.get("master", "")))
    dnc = _split_paths(str(form.get("dnc", "")))
    if not raw and not master:
        raise HTTPException(400, "Add at least one raw folder (or a master list).")
    _check_paths(request, raw + master + dnc)
    for p in raw + master + dnc:
        if not Path(p).exists():
            raise HTTPException(400, f"Not found: {p}")
    opts = _raw_options(form)
    output_dir = ""
    if step == "production":
        output_dir = str(form.get("output_dir", "")).strip().strip('"')
        if output_dir:
            if not _local_paths_allowed(request):
                raise HTTPException(
                    403, "Only this computer can choose an output folder."
                )
        else:
            output_dir = str(DEFAULT_OUTPUT)
        # Gate: production only after a finished dry run on the same files and options
        dry = RAW_JOBS.get(str(form.get("dry_run_job", "")))
        if not dry or dry["step"] != "dry_run" or dry["status"] != "done":
            raise HTTPException(409, "Run the dry run (step 02) first.")
        current = await asyncio.to_thread(
            rawfeed.fingerprint, {"raw": raw, "master": master, "dnc": dnc}
        )
        if dry["result"]["fingerprint"] != current:
            raise HTTPException(
                409, "The files changed since the dry run. Run it again."
            )
        # The Excel copy only changes what production writes, not the result
        dry_opts = dataclasses.replace(
            dry["args"]["options"], excel_copy=opts.excel_copy
        )
        if dry_opts != opts:
            raise HTTPException(409, "Options changed since the dry run. Run it again.")
    job_id = uuid.uuid4().hex
    RAW_JOBS[job_id] = {
        "id": job_id,
        "step": step,
        "status": "queued",
        "progress": 0.0,
        "message": "Waiting to start",
        "error": "",
        "result": None,
        "report": None,
        "started": time.time(),
        "finished": None,
        "args": {
            "raw": raw,
            "master": master,
            "dnc": dnc,
            "options": opts,
            "output_dir": output_dir,
        },
    }
    while len(RAW_JOBS) > 30:
        RAW_JOBS.popitem(last=False)
    threading.Thread(target=_run_raw_job, args=(job_id,), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/raw/jobs/{job_id}")
async def api_raw_job(job_id: str) -> dict[str, Any]:
    job = RAW_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    return {
        k: job[k]
        for k in ("id", "step", "status", "progress", "message", "error", "result")
    }


@app.get("/api/raw/jobs/{job_id}/file/{key}")
async def api_raw_file(job_id: str, key: str):
    job = RAW_JOBS.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(404, "Not ready")
    if key == "report":
        name = {"scan": "scan_audit", "dry_run": "dry_run_report"}.get(
            job["step"], "run_report"
        )
        return StreamingResponse(
            io.BytesIO(job["report"]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )
    path = (job["result"].get("outputs") or {}).get(key)
    if not path or key == "folder" or not Path(path).is_file():
        raise HTTPException(404, "No such output")
    return FileResponse(path, filename=Path(path).name)


STATIC_DIR = CODE_DIR / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def read_root() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
