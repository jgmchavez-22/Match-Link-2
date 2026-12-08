"""Tests for the Google Sheets company database (no network)."""

from __future__ import annotations

import io
import json
from collections import Counter

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from matchlink import FormatOptions, run_pipeline
from matchlink.sheetdb import (
    DB_COLUMNS,
    SheetDatabase,
    build_updates,
    connection_mode,
)

SHEET = "https://docs.google.com/spreadsheets/d/AbC123_x/edit?usp=sharing"
SCRIPT = "https://script.google.com/macros/s/AKfy-123_abc/exec"

DB_ROWS = [
    {
        "Company ID": "CMP_0000041",
        "Standardized Company Name": "APEX CYBER SOLUTIONS PTE LTD",
        "Match Key": "APEXCYBERSOLUTIONS",
        "Country": "Singapore",
        "Employee Size": "201-500",
        "Turnover": "",
        "Industry": "Software",
        "Name Variants": "APEX CYBER SOLUTIONS PTE LTD",
        "Times Seen": "3",
        "First Seen": "2026-11-01",
        "Last Updated": "2026-11-01",
        "Source": "MatchLink 2",
    }
]


def _lot():
    return pd.DataFrame(
        {
            "Company Name": [
                "Apex Cyber Solutions Pte. Ltd.",
                "Beta Logistics Sdn Bhd",
            ],
            "Country": ["Singapore", "Malaysia"],
            "Employees": ["", "51-200"],
            "Revenue": ["$300M", ""],
            "Industry": ["Banking", "Logistics"],
        }
    )


def _opts():
    return FormatOptions(
        company_col="Company Name",
        country_col="Country",
        employee_col="Employees",
        turnover_col="Revenue",
        industry_col="Industry",
    )


# ------------------------------------------------------------ connection ----


def test_connection_mode():
    assert connection_mode(SHEET) == "sheet_link"
    assert connection_mode(SCRIPT) == "apps_script"
    assert connection_mode("https://example.com/x") == ""
    with pytest.raises(ValueError):
        SheetDatabase("not a link")


def test_sheet_link_reads_csv_export_and_is_read_only():
    seen = {}

    def get(url):
        seen["url"] = url
        return b"Company ID,Standardized Company Name\nCMP_0000001,ACME INC\n"

    db = SheetDatabase(SHEET + "#gid=77", http_get=get)
    assert db.fetch() == [
        {"Company ID": "CMP_0000001", "Standardized Company Name": "ACME INC"}
    ]
    assert "/d/AbC123_x/export?" in seen["url"] and "gid=77" in seen["url"]
    assert not db.can_write
    with pytest.raises(PermissionError):
        db.upsert([{"Company ID": "X"}])


def test_private_sheet_gives_clear_error():
    db = SheetDatabase(SHEET, http_get=lambda url: b"<!DOCTYPE html><html>sign in")
    with pytest.raises(PermissionError, match="Anyone with the link"):
        db.fetch()


def test_apps_script_read_and_upsert_send_token():
    sent = {}

    def get(url):
        sent["get"] = url
        return json.dumps({"ok": True, "rows": DB_ROWS}).encode()

    def post(url, payload):
        sent["post"] = payload
        return json.dumps({"ok": True, "added": 1, "updated": 1}).encode()

    db = SheetDatabase(SCRIPT, "s3cret", http_get=get, http_post=post)
    assert db.can_write
    assert db.fetch()[0]["Company ID"] == "CMP_0000041"
    assert "token=s3cret" in sent["get"]
    assert db.upsert([{"Company ID": "CMP_1"}]) == {"added": 1, "updated": 1}
    assert sent["post"]["token"] == "s3cret"
    assert sent["post"]["columns"] == DB_COLUMNS


def test_apps_script_bad_token_is_reported():
    db = SheetDatabase(
        SCRIPT, "wrong", http_get=lambda u: b'{"ok": false, "error": "bad token"}'
    )
    with pytest.raises(PermissionError, match="bad token"):
        db.fetch()


# ---------------------------------------------------------------- merge ----


def _company(cid, **kw):
    base = {
        "company_id": cid,
        "name": "NEW CO",
        "key": "NEWCO",
        "country": "Philippines",
        "variants": ["NEW CO"],
        "rows": 2,
        "Employee Size": Counter(),
        "Turnover": Counter(),
        "Industry": Counter(),
    }
    base.update(kw)
    return base


def test_build_updates_new_and_existing():
    lot = [
        _company("CMP_0000042", **{"Employee Size": Counter({"51-200": 2})}),
        _company(
            "CMP_0000041",
            name="APEX CYBER SOLUTIONS PTE LTD",
            variants=["APEX CYBER SOLUTIONS PTE LTD", "APEX CYBER PTE LTD"],
            rows=1,
            **{
                "Turnover": Counter({"$250M - $500M": 1}),
                "Industry": Counter({"Finance": 1}),
            },
        ),
    ]
    updates, conflicts = build_updates(DB_ROWS, lot, today="2026-12-08")
    new, old = updates
    assert new["Company ID"] == "CMP_0000042"
    assert new["Employee Size"] == "51-200"
    assert new["First Seen"] == "2026-12-08" and new["Times Seen"] == 2
    # existing: blank filled, conflicting value kept and reported
    assert old["Turnover"] == "$250M - $500M"
    assert old["Industry"] == "Software"
    assert old["Times Seen"] == 4
    assert old["First Seen"] == "2026-11-01"
    assert old["Name Variants"] == "APEX CYBER SOLUTIONS PTE LTD | APEX CYBER PTE LTD"
    assert len(conflicts) == 1 and "Industry" in conflicts[0]


# ------------------------------------------------------------- pipeline ----


def test_pipeline_reuses_database_ids_and_fills_blanks():
    res = run_pipeline(_lot(), _opts(), database_rows=DB_ROWS)
    d = res.data
    assert list(d["Company ID"]) == ["CMP_0000041", "CMP_0000042"]
    # blank employee size filled from the database
    assert d.loc[0, "Employee Size (Std)"] == "201-500"
    assert "Company database" in d.loc[0, "Research Sources"]
    # typed industry (Banking -> Finance) is kept, not replaced by the database
    assert d.loc[0, "Industry (Std)"] == "Finance"
    s = res.summary
    assert s["database_companies_loaded"] == 1
    assert s["database_ids_reused"] == 1
    assert s["database_new_companies"] == 1
    assert s["database_fields_filled"] == 1
    assert any("Industry" in c for c in s["database_conflicts"])
    ids = [u["Company ID"] for u in res.database_updates]
    assert ids == ["CMP_0000041", "CMP_0000042"]
    assert (
        "Rule" in res.edit_log
        and (res.edit_log["Rule"] == "From company database").any()
    )


def test_pipeline_without_database_still_lists_new_companies():
    res = run_pipeline(_lot(), _opts())
    assert [u["Company ID"] for u in res.database_updates] == [
        "CMP_0000001",
        "CMP_0000002",
    ]
    assert res.summary["database_companies_loaded"] == 0


# ------------------------------------------------------------------- api ----


def _xlsx(df):
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


class _FakeDB:
    mode = "apps_script"
    url = SCRIPT
    can_write = True

    def __init__(self):
        self.saved = None

    def fetch(self):
        return DB_ROWS

    def upsert(self, rows):
        self.saved = rows
        return {"added": 1, "updated": 1}


def _post_lot(client, **extra):
    files = {"file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel")}
    data = {
        "company_col": "Company Name",
        "country_col": "Country",
        "employee_col": "Employees",
        "turnover_col": "Revenue",
        "industry_col": "Industry",
        **extra,
    }
    return client.post("/api/format", files=files, data=data)


def test_api_format_reads_and_saves_database(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(main, "get_database", lambda: fake)
    client = TestClient(main.app)
    r = _post_lot(client)
    assert r.status_code == 200, r.text
    s = r.json()["summary"]
    assert s["database"] == "apps_script"
    assert s["database_rows_added"] == 1 and s["database_rows_updated"] == 1
    assert [u["Company ID"] for u in fake.saved] == ["CMP_0000041", "CMP_0000042"]
    # workbook has the Database Updates sheet
    dl = client.get(f"/api/download/{r.json()['download_id']}")
    sheets = pd.read_excel(io.BytesIO(dl.content), sheet_name=None)
    assert list(sheets["Database Updates"].columns) == DB_COLUMNS


def test_api_format_can_skip_saving(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(main, "get_database", lambda: fake)
    r = _post_lot(TestClient(main.app), save_to_database="false")
    assert r.status_code == 200
    assert fake.saved is None


def test_api_format_survives_database_outage(monkeypatch):
    class Down(_FakeDB):
        def fetch(self):
            raise OSError("timeout")

    monkeypatch.setattr(main, "get_database", lambda: Down())
    r = _post_lot(TestClient(main.app))
    assert r.status_code == 200
    assert "Could not read company database" in r.json()["summary"]["database_problem"]


def test_api_database_connect_and_clear(monkeypatch):
    monkeypatch.setattr(
        main.SheetDatabase, "fetch", lambda self: [{"Company ID": "CMP_0000001"}]
    )
    client = TestClient(main.app)
    assert client.get("/api/database").json()["configured"] is False
    r = client.post("/api/database", data={"url": SHEET})
    assert r.status_code == 200, r.text
    assert r.json()["companies"] == 1 and r.json()["mode"] == "sheet_link"
    assert client.get("/api/database").json()["configured"] is True
    bad = client.post("/api/database", data={"url": "https://example.com"})
    assert bad.status_code == 400
    assert client.post("/api/database", data={"url": ""}).json()["configured"] is False
