"""Tests for industry standardization and online research (no network)."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import matchlink.research as research_mod
from main import app
from matchlink import FormatOptions, run_pipeline
from matchlink.industry import INDUSTRIES, standardize_industry
from matchlink.research import (
    FIELDS,
    ClaudeResearcher,
    ResearchCache,
    ResearchRequest,
    ResearchResult,
    WikidataResearcher,
    build_researchers,
    research_companies,
)

# ------------------------------------------------------------- industry ----


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Computer Software", "Software"),
        ("Information Technology & Services", "Software"),
        ("Cybersecurity", "Software"),
        ("Banking", "Finance"),
        ("Financial Services", "Finance"),
        ("Insurance", "Insurance"),
        ("Hospital & Health Care", "Hospitals & Physicians Clinics"),
        ("Pharmaceuticals", "Healthcare Services"),
        ("Telecommunications", "Telecommunications"),
        ("telecommunications industry", "Telecommunications"),
        ("Internet Service Provider", "Telecommunications"),
        ("Logistics & Supply Chain", "Transportation"),
        ("Oil & Energy", "Energy, Utilities & Waste"),
        ("Real Estate", "Real Estate"),
        ("Retail", "Retail"),
        ("Automotive", "Manufacturing"),
        ("automotive industry", "Manufacturing"),
        ("Higher Education", "Education"),
        ("Management Consulting", "Business Services"),
        ("Outsourcing/Offshoring", "Business Services"),
        ("conglomerate", "Holding Companies & Conglomerates"),
        ("Hospitality", "Hospitality"),
        ("Mining & Metals", "Minerals & Mining"),
        ("Non-profit Organization Management", "Organizations"),
        ("Government Administration", "Government"),
        ("Law Practice", "Law Firms & Legal Services"),
        ("Construction", "Construction"),
        ("Farming", "Agriculture"),
        ("SOFTWARE", "Software"),  # already standard, any case
        ("Energy, Utilities & Waste", "Energy, Utilities & Waste"),
    ],
)
def test_industry_maps(raw, expected):
    label, note = standardize_industry(raw)
    assert (label, note) == (expected, "")
    assert label in INDUSTRIES


@pytest.mark.parametrize(
    "raw,fragment",
    [
        ("Technology", "too general"),
        ("Other", "too general"),
        ("Underwater basket weaving", "not recognised"),
        ("Banking and Mining", "several industries"),
    ],
)
def test_industry_flags_instead_of_guessing(raw, fragment):
    label, note = standardize_industry(raw)
    assert label == ""
    assert fragment in note


@pytest.mark.parametrize("raw", [None, "", "  ", "N/A", "nan", "-"])
def test_industry_blank_is_silent(raw):
    assert standardize_industry(raw) == ("", "")


# ------------------------------------------------------------- wikidata ----


def _claim(value, year=None, rank="normal"):
    c = {"rank": rank, "mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}
    if year:
        c["qualifiers"] = {
            "P585": [{"datavalue": {"value": {"time": f"+{year}-00-00T00:00:00Z"}}}]
        }
    return c


def _fake_wikidata(entities, search_ids):
    calls = []

    def fetch(url, params):
        calls.append(params["action"])
        if params["action"] == "wbsearchentities":
            return {"search": [{"id": i} for i in search_ids]}
        ids = params["ids"].split("|")
        return {"entities": {i: entities[i] for i in ids if i in entities}}

    return fetch, calls


ACME = {
    "labels": {"en": {"value": "Acme Corporation"}},
    "aliases": {"en": [{"value": "ACME Corp"}]},
    "claims": {
        "P1128": [_claim({"amount": "+1200"}, 2019), _claim({"amount": "+3400"}, 2024)],
        "P2139": [
            _claim(
                {
                    "amount": "+750000000",
                    "unit": "http://www.wikidata.org/entity/Q4917",
                },
                2024,
            )
        ],
        "P452": [_claim({"id": "Q11661"})],
    },
}
ENTITIES = {
    "Q1": ACME,
    "Q4917": {"claims": {"P498": [_claim("USD")]}},
    "Q11661": {"labels": {"en": {"value": "information technology"}}},
    "Q2": {  # look-alike name, must not match
        "labels": {"en": {"value": "Acme Foods"}},
        "claims": {"P1128": [_claim({"amount": "+5"})]},
    },
}


def test_wikidata_exact_name_match_reads_latest_values():
    fetch, _ = _fake_wikidata(ENTITIES, ["Q2", "Q1"])
    res = WikidataResearcher(fetch=fetch).lookup("ACME CORP", None, set(FIELDS))
    assert res.employees == "3400 (2024)"  # latest P585 wins
    assert res.revenue == "USD 750000000 (2024)"
    assert res.industry == "information technology"
    assert res.sources["employee_size"] == "https://www.wikidata.org/wiki/Q1"
    assert res.provider["turnover"] == "Wikidata"


def test_wikidata_no_exact_match_returns_nothing():
    fetch, _ = _fake_wikidata(ENTITIES, ["Q2"])
    res = WikidataResearcher(fetch=fetch).lookup(
        "Acme Cyber Pte Ltd", None, set(FIELDS)
    )
    assert not (res.employees or res.revenue or res.industry)


def test_wikidata_two_exact_matches_is_skipped_not_guessed():
    twin = dict(ACME)
    fetch, _ = _fake_wikidata({**ENTITIES, "Q3": twin}, ["Q1", "Q3"])
    res = WikidataResearcher(fetch=fetch).lookup("Acme Corporation", None, set(FIELDS))
    assert res.employees == ""
    assert "2 items share this name" in res.error


def test_wikidata_non_usd_revenue_keeps_currency():
    eur = {
        **ACME,
        "claims": {
            "P2139": [
                _claim(
                    {
                        "amount": "+2000000000",
                        "unit": "http://www.wikidata.org/entity/Q4916",
                    }
                )
            ]
        },
    }
    ents = {"Q1": eur, "Q4916": {"claims": {"P498": [_claim("EUR")]}}}
    fetch, _ = _fake_wikidata(ents, ["Q1"])
    res = WikidataResearcher(fetch=fetch).lookup("Acme Corp", None, {"turnover"})
    assert res.revenue == "EUR 2000000000"


# --------------------------------------------------------------- claude ----


class _Block(SimpleNamespace):
    pass


class _FakeClaude:
    """Stands in for anthropic.Anthropic(); replays canned responses."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        return self.responses.pop(0)


def _report(**fields):
    base = {
        "employee_count": "",
        "employee_source_url": "",
        "annual_revenue": "",
        "revenue_source_url": "",
        "industry": "",
        "industry_source_url": "",
        "notes": "",
    }
    base.update(fields)
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[_Block(type="tool_use", name="report_company_facts", input=base)],
    )


def test_claude_reads_report_and_drops_unsourced_facts():
    fake = _FakeClaude(
        [
            SimpleNamespace(stop_reason="pause_turn", content=[_Block(type="text")]),
            _report(
                employee_count="350",
                employee_source_url="https://example.com/about",
                annual_revenue="USD 300 million (2024)",
                revenue_source_url="",  # no source -> not accepted
                industry="Cybersecurity software",
                industry_source_url="https://example.com/",
            ),
        ]
    )
    res = ClaudeResearcher(client=fake).lookup("APEX CYBER", "Singapore", set(FIELDS))
    assert res.employees == "350"
    assert res.revenue == ""
    assert res.industry == "Cybersecurity software"
    assert res.sources["employee_size"] == "https://example.com/about"
    req = fake.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["fallbacks"] == "default"
    assert any(t.get("type") == "web_search_20260209" for t in req["tools"])
    assert "Singapore" in req["messages"][0]["content"]
    # paused turn was sent back before the report arrived
    assert len(fake.requests) == 2


def test_claude_refusal_and_errors_are_reported_not_raised():
    fake = _FakeClaude([SimpleNamespace(stop_reason="refusal", content=[])])
    res = ClaudeResearcher(client=fake).lookup("X", None, set(FIELDS))
    assert res.error == "Claude declined this lookup"

    class Boom:
        beta = SimpleNamespace(
            messages=SimpleNamespace(
                create=lambda **k: (_ for _ in ()).throw(ValueError())
            )
        )

    res = ClaudeResearcher(client=Boom()).lookup("X", None, set(FIELDS))
    assert res.error.startswith("Claude lookup failed")


def test_claude_nudges_once_then_gives_up():
    text = SimpleNamespace(stop_reason="end_turn", content=[_Block(type="text")])
    fake = _FakeClaude([text, text])
    res = ClaudeResearcher(client=fake).lookup("X", None, set(FIELDS))
    assert res.error == "Claude did not report results"
    assert len(fake.requests) == 2


def test_build_researchers_without_credentials(monkeypatch):
    monkeypatch.setattr(research_mod, "claude_configured", lambda: False)
    rs, problems = build_researchers(["wikidata", "claude", "bogus"])
    assert [r.name for r in rs] == ["Wikidata"]
    assert any("no Anthropic credentials" in p for p in problems)
    assert any("Unknown research provider" in p for p in problems)


# ---------------------------------------------------------- orchestration ----


class _Stub:
    def __init__(self, name, data, fail=False):
        self.name = name
        self.data = data
        self.fail = fail
        self.calls = []

    def lookup(self, company, country, need):
        self.calls.append(company)
        if self.fail:
            raise RuntimeError("down")
        d = self.data.get(company, {})
        res = ResearchResult(
            employees=d.get("employees", ""),
            revenue=d.get("revenue", ""),
            industry=d.get("industry", ""),
        )
        for f, attr in (
            ("employee_size", "employees"),
            ("turnover", "revenue"),
            ("industry", "industry"),
        ):
            if getattr(res, attr):
                res.sources[f] = f"https://{self.name.lower()}.example/{company}"
                res.provider[f] = self.name
        return res


def test_second_provider_only_fills_gaps_and_cache_skips_repeat(tmp_path):
    first = _Stub("A", {"ACME": {"employees": "300"}})
    second = _Stub("B", {"ACME": {"employees": "999", "industry": "Banking"}})
    cache_file = tmp_path / "cache.json"
    reqs = [ResearchRequest("ACME", "ACME", None, set(FIELDS))]
    out = research_companies(reqs, [first, second], ResearchCache(cache_file))
    r = out["ACME"]
    assert r.employees == "300" and r.provider["employee_size"] == "A"
    assert r.industry == "Banking" and r.provider["industry"] == "B"
    assert cache_file.exists()
    # second run: served from cache, no new calls
    research_companies(reqs, [first, second], ResearchCache(cache_file))
    assert first.calls == ["ACME"] and second.calls == ["ACME"]


def test_provider_crash_is_contained():
    out = research_companies(
        [ResearchRequest("K", "K", None, set(FIELDS))], [_Stub("A", {}, fail=True)]
    )
    assert "A lookup failed" in out["K"].error


# -------------------------------------------------------------- pipeline ----


def _lot():
    return pd.DataFrame(
        {
            "Company Name": ["Acme Corp", "ACME CORPORATION", "Beta Ltd", "Gamma Inc"],
            "Country": ["Singapore"] * 4,
            "Employees": ["", "", "350", ""],
            "Revenue": ["", "", "", ""],
            "Industry": ["", "Computer Software", "", "Other"],
        }
    )


def _opts(**kw):
    base = dict(
        company_col="Company Name",
        country_col="Country",
        employee_col="Employees",
        turnover_col="Revenue",
        industry_col="Industry",
        research=True,
    )
    base.update(kw)
    return FormatOptions(**base)


STUB_DATA = {
    "ACME CORP": {"employees": "1,234 (2024)", "revenue": "USD 1.2 billion (FY2024)"},
    "BETA LTD": {
        "employees": "50000",
        "revenue": "SGD 400 million",
        "industry": "Banking",
    },
    "GAMMA INC": {"employees": "11-500", "industry": "Logistics"},
}


def test_pipeline_fills_only_blank_cells_and_flags_them():
    stub = _Stub("Stub", STUB_DATA)
    res = run_pipeline(_lot(), _opts(), researchers=[stub])
    d = res.data
    # Acme: both rows researched once (one lookup per company)
    assert stub.calls.count("ACME CORP") == 1
    assert list(d["Employee Size (Std)"]) == ["1001-5000", "1001-5000", "201-500", ""]
    assert list(d["Turnover (Std)"])[:2] == ["$1B - $10B", "$1B - $10B"]
    # typed industry wins over research; blank one stays blank (stub has none)
    assert list(d["Industry (Std)"]) == ["", "Software", "Finance", "Transportation"]
    # typed employee size (Beta 350) is never overwritten by research (50000)
    assert d.loc[2, "Employee Size (Std)"] == "201-500"
    # non-USD and straddling researched values are flagged, not used
    assert "not in USD" in d.loc[2, "Review Flags"]
    assert "spans" in d.loc[3, "Review Flags"]
    assert (
        "Researched Employee Size (Std) = 1001-5000 from Stub"
        in d.loc[0, "Review Flags"]
    )
    assert d.loc[0, "Research Sources"] == "https://stub.example/ACME CORP"
    # original columns untouched
    assert list(d["Employees"]) == ["", "", "350", ""]
    s = res.summary
    assert s["companies_researched"] == 3
    assert s["researched_employee_size"] == 2
    assert s["researched_industry"] == 2
    log = res.edit_log
    assert (log["Rule"].str.startswith("Researched (Stub)")).sum() >= 4


def test_pipeline_research_limit_and_off_by_default():
    stub = _Stub("Stub", STUB_DATA)
    res = run_pipeline(_lot(), _opts(research_limit=1), researchers=[stub])
    assert stub.calls == ["ACME CORP"]
    assert res.summary["companies_not_researched_over_limit"] == 2

    stub2 = _Stub("Stub", STUB_DATA)
    res = run_pipeline(_lot(), _opts(research=False), researchers=[stub2])
    assert stub2.calls == []
    assert res.summary["research"] == "off"


def test_pipeline_research_without_providers_is_reported(monkeypatch):
    monkeypatch.setattr(research_mod, "claude_configured", lambda: False)
    res = run_pipeline(_lot(), _opts(research_providers=["claude"]))
    assert res.summary["research"].startswith("skipped")
    assert any("credentials" in p for p in res.summary["research_problems"])


def test_pipeline_industry_without_research():
    res = run_pipeline(_lot(), _opts(research=False))
    assert list(res.data["Industry (Std)"]) == ["", "Software", "", ""]
    assert "too general" in res.data.loc[3, "Review Flags"]
    assert res.summary["industry_mapped"] == 1


# ------------------------------------------------------------------- api ----


def _xlsx(df):
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def test_api_format_with_research(monkeypatch):
    import matchlink.pipeline as pipe

    monkeypatch.setattr(
        pipe, "build_researchers", lambda providers: ([_Stub("Stub", STUB_DATA)], [])
    )
    client = TestClient(app)
    files = {"file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel")}
    data = {
        "company_col": "Company Name",
        "country_col": "Country",
        "employee_col": "Employees",
        "industry_col": "Industry",
        "research": "true",
        "research_providers": "wikidata",
    }
    r = client.post("/api/format", files=files, data=data)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Industry (Std)" in body["preview_columns"]
    assert "Research Sources" in body["preview_columns"]
    assert body["summary"]["companies_researched"] == 3
    assert body["preview"][0]["Employee Size (Std)"] == "1001-5000"


def test_api_health_reports_claude_status():
    body = TestClient(app).get("/api/health").json()
    assert "claude_research_configured" in body
    assert body["version"] == "2.3.0"


def test_analyze_detects_industry_column():
    client = TestClient(app)
    files = {"file": ("lot.xlsx", _xlsx(_lot()), "application/vnd.ms-excel")}
    r = client.post("/api/analyze", files=files)
    assert r.json()["detected"]["industry"] == "Industry"
