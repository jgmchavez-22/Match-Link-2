"""AI Checklists: Contact Verification and the Job Title Screener."""

from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

import main
from matchlink.checklists import (
    MxChecker,
    TitleScreener,
    base_domain,
    check_email,
    check_linkedin,
    domain_matches_company,
    parse_list,
)
from matchlink.pipeline import FormatOptions, run_pipeline


def test_base_domain():
    assert base_domain("https://www.apex.com.sg/about") == "apex.com.sg"
    assert base_domain("jane@mail.apex.co.uk") == "apex.co.uk"
    assert base_domain("apex.com") == "apex.com"


def test_domain_matches_company():
    assert domain_matches_company("apexlogistics.com", "Apex Logistics Pte Ltd")
    assert domain_matches_company(
        "dbs.com", "Development Bank of Singapore"
    )  # initials
    assert not domain_matches_company("zeta.com", "Apex Logistics Pte Ltd")


def test_check_email_ok_and_flags():
    assert check_email("") == ("", [])
    assert check_email(
        "jane.tan@apex.com", first="Jane", last="Tan", company="Apex Pte Ltd"
    ) == ("OK", [])
    status, notes = check_email("jane@gmail.com", first="Jane", last="Tan")
    assert status == "Check" and "personal email domain" in notes[0]
    status, notes = check_email("info@apex.com", first="Jane", company="Apex")
    assert status == "Check" and any("role mailbox" in n for n in notes)
    assert not any("name not found" in n for n in notes)  # role boxes skip that
    status, notes = check_email(
        "jane.tan@zeta.com", first="Jane", last="Tan", company="Apex Logistics"
    )
    assert status == "Check" and "does not look like the company" in notes[0]
    status, notes = check_email(
        "jane.tan@zeta.com", first="Jane", last="Tan", company_domain="www.apex.com"
    )
    assert "differs from company domain apex.com" in notes[0]
    status, notes = check_email(
        "bob.lee@apex.com", first="Jane", last="Tan", company="Apex"
    )
    assert status == "Check" and notes == ["contact name not found in the email"]
    assert check_email("jtan@apex.com", first="Jane", last="Tan")[0] == "OK"
    assert check_email("not-an-email", first="Jane")[0] == "Invalid"


class _FakeAnswer(list):
    pass


class _FakeResolver:
    lifetime = 0

    def resolve(self, domain, rtype):
        import dns.resolver

        if domain == "good.com":
            return _FakeAnswer([1])
        raise dns.resolver.NXDOMAIN()


def test_mx_checker_marks_dead_domains_invalid():
    mx = MxChecker(resolver=_FakeResolver())
    mx.prefetch(["good.com", "dead-domain.com"])
    assert mx.cache == {"good.com": True, "dead-domain.com": False}
    assert check_email("jane@good.com", first="Jane", mx=mx)[0] == "OK"
    status, notes = check_email("jane@dead-domain.com", first="Jane", mx=mx)
    assert status == "Invalid" and notes[-1] == "dead-domain.com has no mail server"


def test_check_linkedin():
    assert check_linkedin("") == ("", [])
    assert check_linkedin(
        "https://www.linkedin.com/in/jane-tan-123", first="Jane", last="Tan"
    ) == ("OK", [])
    assert (
        check_linkedin("linkedin.com/in/xyz-9", first="Jane", last="Tan")[0] == "Check"
    )
    status, notes = check_linkedin("https://linkedin.com/company/apex")
    assert status == "Invalid" and "company page" in notes[0]
    assert check_linkedin("https://example.com/jane")[0] == "Invalid"


def test_title_screener():
    s = TitleScreener(
        approved=["Chief Information Officer", "IT Director"],
        excluded=["intern", "assistant"],
        target_keywords=["head of it"],
    )
    assert s.active
    assert s.screen("chief information officer ") == "Target (approved title)"
    assert s.screen("IT  Director.") == "Target (approved title)"
    # Gem's Deputy/Assistant rule wins over an "assistant" exclusion
    assert s.screen("Assistant IT Director") == (
        "Target (assistant/deputy of approved title)"
    )
    assert s.screen("Deputy Chief Information Officer") == (
        "Target (assistant/deputy of approved title)"
    )
    assert (
        s.screen("Asst. IT Director") == "Target (assistant/deputy of approved title)"
    )
    assert s.screen("Assistant to the IT Director") == (
        "Not target (excluded: assistant)"
    )
    assert (
        s.screen("Internal Audit Manager") == "Review"
    )  # 'intern' is a whole word only
    assert s.screen("Regional Head of IT") == "Target (keyword: head of it)"
    assert s.screen("") == ""
    assert not TitleScreener(approved=[], excluded=[], target_keywords=[]).active


def test_parse_list():
    assert parse_list("a\n\n# note\n b \na") == ["a", "b"]


def _contacts() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Company Name": [
                "Apex Logistics Pte Ltd",
                "Apex Logistics Pte Ltd",
                "Zeta",
            ],
            "Country": ["Singapore"] * 3,
            "First Name": ["Jane", "Bob", "Ann"],
            "Last Name": ["Tan", "Lee", "Ng"],
            "Email": ["jane.tan@apexlogistics.com", "bob@gmail.com", "ann.ng@zeta.com"],
            "LinkedIn URL": [
                "https://linkedin.com/in/jane-tan",
                "",
                "https://linkedin.com/company/zeta",
            ],
            "Job Title": ["IT Director", "Marketing Intern", "Office Manager"],
        }
    )


def test_pipeline_adds_check_columns_without_changing_titles():
    df = _contacts()
    res = run_pipeline(
        df.copy(),
        FormatOptions(
            company_col="Company Name",
            country_col="Country",
            job_title_col="Job Title",
            verify_contacts=True,
            title_screener=TitleScreener(approved=["IT Director"]),
        ),
    )
    d = res.data
    assert list(d["Email Check"]) == ["OK", "Check", "OK"]
    assert list(d["LinkedIn Check"]) == ["OK", "", "Invalid"]
    assert list(d["Title Screen"]) == [
        "Target (approved title)",
        "Not target (excluded: intern)",
        "Review",
    ]
    assert list(d["Job Title"]) == list(df["Job Title"])  # never modified
    assert "Email check" in d.loc[1, "Review Flags"]
    assert "LinkedIn check" in d.loc[2, "Review Flags"]
    s = res.summary
    assert (s["emails_checked"], s["emails_to_check"]) == (3, 1)
    assert (s["linkedin_checked"], s["linkedin_to_check"]) == (2, 1)
    assert (s["titles_target"], s["titles_not_target"], s["titles_review"]) == (1, 1, 1)


def test_pipeline_without_checklists_adds_nothing():
    res = run_pipeline(_contacts(), FormatOptions(company_col="Company Name"))
    for col in ("Email Check", "LinkedIn Check", "Title Screen"):
        assert col not in res.data.columns
    assert "emails_checked" not in res.summary


def test_title_lists_api_roundtrip():
    c = TestClient(main.app)
    d = c.get("/api/title-lists").json()
    assert d["approved"] == [] and "intern" in d["excluded"]
    r = c.post(
        "/api/title-lists",
        data={
            "approved": "CIO\nIT Director\n",
            "excluded": "intern",
            "target_keywords": "",
        },
    )
    assert r.status_code == 200
    assert r.json() == {
        "approved": ["CIO", "IT Director"],
        "excluded": ["intern"],
        "target_keywords": [],
    }
    assert main.get_title_screener().screen("cio") == "Target (approved title)"


def test_default_lists_follow_the_gem():
    s = TitleScreener(approved=["IT Manager"])
    assert "assistant" not in s.excluded
    assert (
        s.screen("Assistant IT Manager")
        == "Target (assistant/deputy of approved title)"
    )
    assert s.screen("Executive Assistant") == "Review"
    assert s.screen("IT Intern") == "Not target (excluded: intern)"
