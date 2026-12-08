"""Tests for EOC Break (End of Campaign report), ported from EOC-Break-FRVNT."""

from __future__ import annotations

import io
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import main
from matchlink import eoc

HEADER = [
    "CONTACT ID",
    "Result Code",
    "Country",
    "Company Name",
    "First Name",
    "Last Name",
    "Email",
    "Phone",
]
ROWS = [
    [
        "1",
        "Do Not Call",
        "SG",
        "Apex",
        "ANNA",
        "LIM",
        "Anna@Apex.com",
        "+65 6123 4567 ext 12",
    ],
    ["2", "Wrong   Number ", "SG", "Beta", "ben", "tan", "ben@beta.com", "6123"],
    ["3", "Call Back 5", "MY", "Gamma", "Cara", "Ng", "cara@gamma.com", ""],
    ["4", "Call Back 2", "MY", "Delta", "Dan", "Ho", "dan@delta.com", ""],
    ["5", "Interested", "PH", "Eps", "Eve", "Sy", "eve@eps.com", ""],
    ["5", "Interested", "PH", "Eps", "Eve", "Sy", "eve@eps.com", ""],  # dup id
    [
        "6",
        "No  Such   Person",
        "PH",
        "Zeta",
        "Zed",
        "Co",
        "EVE@eps.com",
        "",
    ],  # dup email
    ["7", "Unreachable", "TH", "Eta", "Ed", "Ko", "", ""],
    ["", "", "", "", "", "", "", ""],  # empty row
]


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, aoa in sheets.items():
            pd.DataFrame(aoa).to_excel(w, sheet_name=name, header=False, index=False)
    return buf.getvalue()


def _dirty_sheets():
    banner = [["Campaign export"] + [""] * 7, [""] * 8]
    return {"Notes": [["ignore me"]], "List": banner + [HEADER] + ROWS}


# ------------------------------------------------------------ classification ----


@pytest.mark.parametrize(
    "code,cat",
    [
        ("Do Not Call", "DNC"),
        ("Wrong Number", "Invalid"),
        ("No Such Person", "Invalid"),
        ("Refused (block by gatekeeper)", "Invalid"),
        ("Resigned, no replacement", "Invalid"),
        ("Unreachable", "Unreachable"),
        ("unreachable", "Unreachable"),
        ("Call Back 3", "Unreachable"),
        ("Call Back 22", "Unreachable"),
        ("call back 10", "Unreachable"),
        ("Call Back 2", "Cleansed"),
        ("Call Back 23", "Cleansed"),
        ("Interested", "Cleansed"),
    ],
)
def test_default_category(code, cat):
    assert eoc.default_category(code) == cat


def test_overrides_win_and_bad_values_ignored():
    recs = [{"Result Code": "Interested"}, {"Result Code": "Wrong Number"}]
    classes = eoc.classify_codes(recs, {"Interested": "DNC", "Wrong Number": "Bogus"})
    assert classes == {"Interested": "DNC", "Wrong Number": "Invalid"}


# ------------------------------------------------------------------ parsing ----


def test_dirty_mode_finds_header_cleans_and_dedupes():
    p = eoc.parse(_dirty_sheets())
    assert p.sheet == "List"  # "List" tab preferred
    assert p.mapping["Result Code"] == "Result Code"
    assert p.mapping["LinkedIn URL"] == ""
    c = p.cleaning
    assert c["bannerRowsSkipped"] == 2
    assert c["emptyRowsRemoved"] == 1
    assert c["resultCodesNormalized"] == 1
    assert c["duplicatesByContactId"] == 1 and c["duplicatesByEmail"] == 1
    assert len(p.records) == 6
    first = p.records[0]
    assert first["Email"] == "anna@apex.com"
    assert first["Phone"] == "+65 6123 4567"
    assert (first["First Name"], first["Last Name"]) == ("Anna", "Lim")
    assert p.records[1]["First Name"] == "Ben"


def test_standard_mode_keeps_data_as_is():
    sheets = {"List": [HEADER] + ROWS}
    p = eoc.parse(sheets, dirty=False)
    assert len(p.records) == 8  # only the blank row dropped, duplicates kept
    assert p.records[0]["Email"] == "Anna@Apex.com"
    assert p.records[1]["Result Code"] == "Wrong   Number"
    assert p.cleaning == {}


def test_aliases_and_fuzzy_mapping():
    headers = [
        "contact_id",
        "Call Status",
        "Organisation Name",
        "E-mail",
        "Mobile",
        "Job Title (current)",
    ]
    m = eoc.auto_map_columns(headers)
    assert m["CONTACT ID"] == "contact_id"
    assert m["Result Code"] == "Call Status"
    assert m["Email"] == "E-mail"
    assert m["Phone 2"] == "Mobile"
    assert m["Job Title"] == ""
    matched = eoc.fuzzy_auto_map(headers, m)
    assert m["Job Title"] == "Job Title (current)"
    assert {"col": "Job Title", "header": "Job Title (current)"} in matched


def test_manual_mapping_is_used():
    sheets = {"List": [["Status", "Org"], ["Do Not Call", "Apex"]]}
    p = eoc.parse(sheets, mapping={"Result Code": "Status", "Company Name": "Org"})
    assert p.records[0]["Result Code"] == "Do Not Call"
    assert p.records[0]["Company Name"] == "Apex"


def test_campaign_and_filename():
    assert eoc.campaign_from_filename("List Q4 APAC Cyber.xlsx") == "Q4 APAC Cyber"
    assert eoc.campaign_from_filename("FRVNT_Wave2.csv") == "FRVNT_Wave2"
    assert (
        eoc.report_filename("Q4: APAC/Cyber")
        == "End of Campaign Report - Q4 APAC Cyber.xlsx"
    )
    assert eoc.report_filename("").startswith("End of Campaign Report - 20")


def test_csv_input_reads_as_one_sheet():
    csv = b"Result Code,Company Name\nDo Not Call,Apex\n"
    sheets = eoc.read_sheets(csv, "Wave 3.csv")
    assert list(sheets) == ["Wave 3"]
    assert eoc.parse(sheets).records[0]["Company Name"] == "Apex"


# ----------------------------------------------------------------- workbook ----


def test_workbook_tabs_colours_and_summary():
    p = eoc.parse(_dirty_sheets())
    classes = eoc.classify_codes(p.records)
    data, counts = eoc.build_workbook(
        p.records,
        classes,
        export_cleansed=True,
        export_all=True,
        export_cleaned_source=True,
    )
    assert counts == {"Cleansed": 2, "DNC": 1, "Unreachable": 2, "Invalid": 1}
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == [
        "SUMMARY",
        "DO NOT CALL",
        "UNREACHABLE",
        "INVALID",
        "CLEANSED",
        "ALL RECORDS",
        "CLEANED SOURCE",
    ]
    dnc = wb["DO NOT CALL"]
    assert dnc["A1"].value == "DO NOT CALL"
    assert dnc["A1"].fill.fgColor.rgb == "FFFF0000"
    assert [c.value for c in dnc[2]] == eoc.EXTRACT_COLS
    assert dnc["B3"].value == "Do Not Call"
    assert dnc.freeze_panes == "A3"
    assert wb["INVALID"]["A1"].fill.fgColor.rgb == "FFFFC000"
    assert wb["ALL RECORDS"].cell(2, 15).value == "EOC Category"
    assert wb["CLEANED SOURCE"]["A1"].fill.fgColor.rgb == "FF375623"
    summary = [[c.value for c in row] for row in wb["SUMMARY"].iter_rows()]
    titles = [summary[i - 1][0] for i, r in enumerate(summary) if r[0] == "Result Code"]
    assert titles == ["Active / Cleansed", "Do Not Call", "Unreachable", "Invalid"]
    totals = [r[1] for r in summary if r[0] == "Grand Total"]
    assert totals == [2, 1, 2, 1]


def test_empty_categories_skip_their_tab():
    recs = [{"Result Code": "Interested"}]
    data, _ = eoc.build_workbook(recs, eoc.classify_codes(recs))
    assert load_workbook(io.BytesIO(data)).sheetnames == ["SUMMARY"]


# ---------------------------------------------------------------- google sheet --


def test_google_sheet_export_url_and_private_sheet():
    seen = {}

    def get(url):
        seen["url"] = url
        return b"PK\x03\x04..."

    eoc.fetch_google_sheet(
        "https://docs.google.com/spreadsheets/d/Ab_1/edit#gid=9", get
    )
    assert (
        seen["url"]
        == "https://docs.google.com/spreadsheets/d/Ab_1/export?format=xlsx&gid=9"
    )
    with pytest.raises(PermissionError):
        eoc.fetch_google_sheet(
            "https://docs.google.com/spreadsheets/d/Ab_1/edit",
            lambda u: b"<!DOCTYPE html>",
        )
    with pytest.raises(ValueError):
        eoc.fetch_google_sheet("https://example.com/sheet")


# --------------------------------------------------------------------- api ----


def test_api_analyze_reclassify_and_report():
    client = TestClient(main.app)
    files = {
        "file": (
            "List FRVNT Wave 1.xlsx",
            _xlsx(_dirty_sheets()),
            "application/vnd.ms-excel",
        )
    }
    r = client.post("/api/eoc/analyze", files=files)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["campaign"] == "FRVNT Wave 1"
    assert d["sheet"] == "List" and d["sheet_names"] == ["Notes", "List"]
    assert d["stats"]["counts"] == {
        "Cleansed": 2,
        "DNC": 1,
        "Unreachable": 2,
        "Invalid": 1,
    }
    codes = {c["code"]: c for c in d["codes"]}
    assert codes["Wrong Number"]["category"] == "Invalid"  # whitespace collapsed

    over = json.dumps({"Interested": "DNC"})
    r2 = client.post(
        "/api/eoc/analyze", data={"source_id": d["source_id"], "overrides": over}
    )
    assert r2.json()["stats"]["counts"]["DNC"] == 2

    r3 = client.post(
        "/api/eoc/report",
        data={
            "source_id": d["source_id"],
            "overrides": over,
            "campaign": d["campaign"],
            "export_all": "true",
        },
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["filename"] == "End of Campaign Report - FRVNT Wave 1.xlsx"
    dl = client.get(f"/api/download/{r3.json()['download_id']}")
    assert dl.status_code == 200
    assert (
        "End of Campaign Report - FRVNT Wave 1.xlsx"
        in dl.headers["content-disposition"]
    )
    wb = load_workbook(io.BytesIO(dl.content))
    assert wb.sheetnames == [
        "SUMMARY",
        "DO NOT CALL",
        "UNREACHABLE",
        "INVALID",
        "ALL RECORDS",
    ]
    assert wb["DO NOT CALL"].max_row == 4  # title + header + 2 records


def test_api_requires_result_code_and_input():
    client = TestClient(main.app)
    assert client.post("/api/eoc/analyze").status_code == 400
    files = {"file": ("x.csv", b"Company,Country\nApex,SG\n", "text/csv")}
    r = client.post("/api/eoc/analyze", files=files)
    assert r.status_code == 400 and "Result Code" in r.json()["detail"]
    assert client.post("/api/eoc/report", data={"source_id": "nope"}).status_code == 404
