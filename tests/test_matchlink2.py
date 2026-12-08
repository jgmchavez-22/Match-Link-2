"""Tests for MatchLink 2: names, Company IDs, bands, hygiene, pipeline, API."""

from __future__ import annotations

import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from main import app
from matchlink import (
    FormatOptions,
    company_key,
    run_pipeline,
    standardize_company_name,
    standardize_employee_size,
    standardize_turnover,
)
from matchlink.bands import EMPLOYEE_BANDS, REVENUE_BANDS
from matchlink.hygiene import clean_email, clean_linkedin, clean_phone, is_junk


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# ---------------------------------------------------------------- names ----


@pytest.mark.parametrize(
    "raw,country,expected",
    [
        # Ground truth from g9-br-deck-review/sample_demo_lot.xlsx
        ("Apex Cyber Solutions Pte. Ltd.", "Singapore", "APEX CYBER SOLUTIONS PTE LTD"),
        (
            "Meridian Cloud Systems Private Limited",
            "Singapore",
            "MERIDIAN CLOUD SYSTEMS PTE LTD",
        ),
        ("Vertex FinTech Holdings Inc.", "Philippines", "VERTEX FINTECH HOLDINGS INC"),
        ("Northstar Logistics Sdn. Bhd.", "Malaysia", "NORTHSTAR LOGISTICS SDN BHD"),
        ("Pacific Retail Group Ltd.", "Hong Kong", "PACIFIC RETAIL GROUP LTD"),
        # More legal forms
        ("Infosys Private Limited", "India", "INFOSYS PVT LTD"),
        ("Acme P.T.E. L.T.D.", None, "ACME PTE LTD"),
        ("Tesla, Inc.", None, "TESLA INC"),
        ("Microsoft Corporation", None, "MICROSOFT CORP"),
        ("Foo Sendirian Berhad", None, "FOO SDN BHD"),
        ("Bar Proprietary Limited", None, "BAR PTY LTD"),
        ("Baz Company Limited", None, "BAZ CO LTD"),
        ("Qux Limited", None, "QUX LTD"),
        ("PT. Maju Jaya Indonesia", None, "PT MAJU JAYA INDONESIA"),
        ("  Extra   Spaces   Ltd  ", None, "EXTRA SPACES LTD"),
        ("Johnson & Johnson", None, "JOHNSON & JOHNSON"),
    ],
)
def test_standardize_company_name(raw, country, expected):
    assert standardize_company_name(raw, country)[0] == expected


def test_private_limited_without_country_is_flagged_not_guessed():
    name, notes = standardize_company_name("Meridian Private Limited", None)
    assert name == "MERIDIAN PRIVATE LIMITED"
    assert notes and "Private Limited" in notes[0]


def test_standardize_keeps_case_when_asked():
    assert standardize_company_name("Apex Pte. Ltd.", upper=False)[0] == "Apex PTE LTD"


@pytest.mark.parametrize("blank", [None, "", float("nan")])
def test_standardize_blank(blank):
    assert standardize_company_name(blank) == ("", [])


def test_company_key_groups_legal_variants():
    a = company_key("Meridian Cloud Systems Private Limited", "Singapore")
    b = company_key("MERIDIAN CLOUD SYSTEMS PTE LTD")
    c = company_key("Meridian Cloud Systems")
    assert a == b == c == "MERIDIANCLOUDSYSTEMS"
    assert company_key("Johnson & Johnson") == company_key("Johnson and Johnson")


# ---------------------------------------------------------------- bands ----


def test_locked_brackets_match_doc03():
    assert [b[0] for b in EMPLOYEE_BANDS] == [
        "1-50",
        "51-200",
        "201-500",
        "501-1000",
        "1001-5000",
        "5001-10000",
        "10001-100000",
        "100000+",
    ]
    assert [b[0] for b in REVENUE_BANDS] == [
        "$250M - $500M",
        "$500M - $1B",
        "$1B - $10B",
        "$10B - $100B",
        "$100B+",
    ]


@pytest.mark.parametrize(
    "raw,expected",
    [
        (1, "1-50"),
        (50, "1-50"),
        (51, "51-200"),
        ("350", "201-500"),
        ("1,234", "1001-5000"),
        (1000.0, "501-1000"),
        ("5001", "5001-10000"),
        ("100000", "10001-100000"),
        ("100001", "100000+"),
        ("51-200", "51-200"),
        ("201 - 500 employees", "201-500"),
        ("250 to 499", "201-500"),
        ("1,001-5,000", "1001-5000"),
        ("20K-50K", "10001-100000"),
        ("12K", "10001-100000"),
        ("100,000+", "100000+"),
        ("250000+", "100000+"),
        ("approx. 300", "201-500"),
    ],
)
def test_employee_size_bands(raw, expected):
    band, note = standardize_employee_size(raw)
    assert band == expected
    assert note == ""


@pytest.mark.parametrize(
    "raw",
    ["11-500", "50 to 99", "10K-50K", "10,001+", "5000+", "lots", "0"],
)
def test_employee_size_ambiguous_is_flagged(raw):
    band, note = standardize_employee_size(raw)
    assert band == ""
    assert note


@pytest.mark.parametrize("raw", [None, "", "N/A", "-", float("nan")])
def test_employee_size_blank_is_silent(raw):
    assert standardize_employee_size(raw) == ("", "")


@pytest.mark.parametrize(
    "raw,unit,expected",
    [
        ("$300M", "units", "$250M - $500M"),
        ("$500M", "units", "$500M - $1B"),
        ("$1B", "units", "$1B - $10B"),
        ("1.2 billion", "units", "$1B - $10B"),
        ("USD 750 million", "units", "$500M - $1B"),
        ("45,000,000,000", "units", "$10B - $100B"),
        (250_000_000, "units", "$250M - $500M"),
        ("$100B+", "units", "$100B+"),
        ("$150B", "units", "$100B+"),
        ("$500M - $1B", "units", "$500M - $1B"),
        ("$1 to 5 Billion", "units", "$1B - $10B"),
        ("250M-500M", "units", "$250M - $500M"),
        ("750000", "thousands", "$500M - $1B"),
        ("2500", "millions", "$1B - $10B"),
    ],
)
def test_turnover_bands(raw, unit, expected):
    band, note = standardize_turnover(raw, unit)
    assert band == expected
    assert note == ""


@pytest.mark.parametrize(
    "raw,fragment",
    [
        ("$100M", "below $250M"),
        ("€2B", "not in USD"),
        ("PHP 5 billion", "not in USD"),
        ("SGD 300M", "not in USD"),
        ("$100M - $1B", "spans"),
        ("$5B - $50B", "spans"),
        ("$1B+", "open-ended"),
        ("big", "not recognised"),
    ],
)
def test_turnover_flags(raw, fragment):
    band, note = standardize_turnover(raw)
    assert band == ""
    assert fragment in note


# -------------------------------------------------------------- hygiene ----


def test_clean_phone():
    assert clean_phone("+65 6123 4567") == ("6561234567", "")
    assert clean_phone(6561234567.0) == ("6561234567", "")
    assert clean_phone("+1 (415) 555-0101 ext. 22")[0] == "14155550101"
    assert "scientific" in clean_phone("6.59E+09")[1]
    assert clean_phone("") == ("", "")


def test_clean_email_and_linkedin():
    assert clean_email("  Rachel.Tan@ApexCyber.SG ") == ("rachel.tan@apexcyber.sg", "")
    assert clean_email("not-an-email")[1]
    assert clean_linkedin("http://LinkedIn.com/in/Rachel-Tan/?trk=x") == (
        "https://www.linkedin.com/in/rachel-tan",
        "",
    )


def test_junk_tokens_but_not_region_na():
    assert is_junk("N/A") and is_junk("#REF!") and is_junk("TBD")
    assert not is_junk("NA")  # North America region code
    assert not is_junk("Acme")


# ------------------------------------------------------------- pipeline ----


def _lot() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Company Name": [
                "Apex Cyber Solutions Pte. Ltd.",
                "APEX CYBER SOLUTIONS PTE LTD",
                "Meridian Cloud Systems Private Limited",
                "Meridian Cloud Systms",
                "N/A",
            ],
            "Country": [
                "Singapore",
                "Singapore",
                "Singapore",
                "Singapore",
                "Singapore",
            ],
            "Job Title": ["Head of IT", "n/a", "CIO", "CTO", "TBD"],
            "Employees": ["350", "201-500", "11-500", "1,234", ""],
            "Revenue": ["$300M", "$300M", "€2B", "$1.5B", ""],
            "Email": ["a@x.com", "A@X.com ", "b@y.com", "c@z.com", "d@w.com"],
        }
    )


def test_pipeline_ids_bands_and_order():
    res = run_pipeline(
        _lot(),
        FormatOptions(
            company_col="Company Name",
            country_col="Country",
            employee_col="Employees",
            turnover_col="Revenue",
        ),
    )
    d = res.data
    # Same company, different spelling -> same ID and same standardized name
    assert d.loc[0, "Company ID"] == d.loc[1, "Company ID"] == "CMP_0000001"
    assert d.loc[2, "Company ID"] == "CMP_0000002"
    assert d.loc[3, "Company ID"] == "CMP_0000003"  # typo: NOT auto-merged
    assert "Possible match" in d.loc[3, "Review Flags"]
    assert d.loc[4, "Company ID"] == ""
    assert "Company name missing" in d.loc[4, "Review Flags"]
    assert d.loc[0, "Standardized Company Name"] == "APEX CYBER SOLUTIONS PTE LTD"
    # Bands
    assert list(d["Employee Size (Std)"]) == ["201-500", "201-500", "", "1001-5000", ""]
    assert list(d["Turnover (Std)"]) == [
        "$250M - $500M",
        "$250M - $500M",
        "",
        "$1B - $10B",
        "",
    ]
    assert "not in USD" in d.loc[2, "Review Flags"]
    # Job titles never touched (even junk-looking ones)
    assert list(d["Job Title"]) == ["Head of IT", "n/a", "CIO", "CTO", "TBD"]
    # Contact duplicate via normalised email
    assert d.loc[1, "Duplicate Of"] == "Row 2 (email)"
    # Strict column order
    tail = list(d.columns[-13:])
    assert tail == [
        "Company ID",
        "Standardized Company Name",
        "Employee Size (Std)",
        "Turnover (Std)",
        "Industry (Std)",
        "Cleaned Name (exact match, no spaces/chars)",
        "by Left 25 Characters",
        "by Left 15 Characters",
        "by Left 10 Characters",
        "Duplicate Of",
        "DNC Flag",
        "Research Sources",
        "Review Flags",
    ]
    # LEFT formulas point at the Cleaned Name column
    cleaned_idx = list(d.columns).index("Cleaned Name (exact match, no spaces/chars)")
    assert cleaned_idx == 11  # column L
    assert d.loc[0, "by Left 25 Characters"] == "=LEFT(L2, 25)"


def test_pipeline_auto_merge_when_enabled():
    res = run_pipeline(
        _lot(),
        FormatOptions(
            company_col="Company Name", country_col="Country", auto_merge_fuzzy=True
        ),
    )
    d = res.data
    assert d.loc[3, "Company ID"] == d.loc[2, "Company ID"]
    assert "Auto-merged" in d.loc[3, "Review Flags"]


def test_pipeline_registry_keeps_ids_stable():
    registry = [("CMP_0000041", "Meridian Cloud Systems Pte Ltd")]
    res = run_pipeline(
        _lot(),
        FormatOptions(
            company_col="Company Name", country_col="Country", fuzzy_threshold=0
        ),
        registry,
    )
    d = res.data
    assert d.loc[2, "Company ID"] == "CMP_0000041"
    # New IDs continue after the highest known number
    assert d.loc[0, "Company ID"] == "CMP_0000042"
    reg = res.registry.set_index("Company ID")
    assert reg.loc["CMP_0000041", "Source"] == "registry"
    # Registry name wins over this lot's spelling
    assert d.loc[2, "Standardized Company Name"] == "MERIDIAN CLOUD SYSTEMS PTE LTD"


def test_pipeline_existing_id_column_is_kept_and_filled():
    df = pd.DataFrame(
        {
            "Company Name": ["Acme Pte Ltd", "ACME PTE. LTD.", "Beta Inc"],
            "COMPANY ID": ["ACC_0000007", "", ""],
        }
    )
    res = run_pipeline(
        df,
        FormatOptions(
            company_col="Company Name", company_id_col="COMPANY ID", id_prefix="ACC"
        ),
    )
    d = res.data
    assert list(d["COMPANY ID"]) == ["ACC_0000007", "ACC_0000007", "ACC_0000008"]
    assert "Company ID" not in d.columns  # filled in place, no duplicate column
    assert (res.edit_log["Rule"] == "Company ID assigned").sum() == 2


def test_pipeline_conflicting_existing_ids_flagged():
    df = pd.DataFrame(
        {
            "Company Name": ["Acme Pte Ltd", "Acme Ltd"],
            "Company ID": ["CMP_0000001", "CMP_0000009"],
        }
    )
    res = run_pipeline(
        df, FormatOptions(company_col="Company Name", company_id_col="Company ID")
    )
    assert "conflict" in res.data.loc[1, "Review Flags"].lower()


def test_pipeline_masks_pii_in_log():
    df = pd.DataFrame({"Company Name": ["Acme"], "Phone": ["+65 6123 4567"]})
    res = run_pipeline(df, FormatOptions(company_col="Company Name"))
    assert res.data.loc[0, "Phone"] == "6561234567"
    row = res.edit_log.iloc[0]
    assert "*" in row["Before"] and "4567" not in row["Before"]


def test_pipeline_bad_column():
    with pytest.raises(ValueError):
        run_pipeline(pd.DataFrame({"A": [1]}), FormatOptions(company_col="Nope"))


# ------------------------------------------------------------------ API ----


def _xlsx(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def test_api_analyze_detects_columns(client):
    files = {"file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel")}
    r = client.post("/api/analyze", files=files)
    assert r.status_code == 200
    det = r.json()["detected"]
    assert det["company"] == "Company Name"
    assert det["employee_size"] == "Employees"
    assert det["turnover"] == "Revenue"
    assert det["country"] == "Country"


@pytest.mark.parametrize("fmt", ["excel", "csv"])
def test_api_format_roundtrip(client, fmt):
    files = {"file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel")}
    data = {
        "company_col": "Company Name",
        "country_col": "Country",
        "employee_col": "Employees",
        "turnover_col": "Revenue",
        "export_format": fmt,
    }
    r = client.post("/api/format", files=files, data=data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_records"] == 5
    assert body["summary"]["companies_in_lot"] == 3
    assert body["preview"][0]["Company ID"] == "CMP_0000001"
    dl = client.get(f"/api/download/{body['download_id']}")
    assert dl.status_code == 200
    if fmt == "excel":
        sheets = pd.read_excel(io.BytesIO(dl.content), sheet_name=None)
        assert list(sheets) == [
            "Formatted List",
            "Review Queue",
            "Company Registry",
            "Database Updates",
            "Edit Log",
            "Summary",
        ]
    else:
        assert dl.headers["content-type"] == "application/zip"


def test_api_format_with_registry_upload(client):
    reg = pd.DataFrame(
        {
            "Company ID": ["CMP_0000100"],
            "Standardized Company Name": ["APEX CYBER SOLUTIONS PTE LTD"],
        }
    )
    files = {
        "file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel"),
        "registry_file": ("reg.xlsx", _xlsx(reg), "application/vnd.ms-excel"),
    }
    r = client.post("/api/format", files=files, data={"company_col": "Company Name"})
    assert r.status_code == 200, r.text
    assert r.json()["preview"][0]["Company ID"] == "CMP_0000100"


def test_api_health(client):
    assert client.get("/api/health").json()["status"] == "ok"
