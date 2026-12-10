"""Auto-Unzip: scan, dry run and production run of raw Incall zips."""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from matchlink import rawfeed

HEADER = (
    "Contact ID,Company Name,First Name,Last Name,Business Email,Direct Tel,Mobile,"
    "Address Country,Region,Job Title,Last Campaign Result Code,"
    "Last Campaign Result Code Type,Call Date\n"
)


def _csv(rows: list[str]) -> bytes:
    return (HEADER + "".join(r + "\n" for r in rows)).encode()


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


@pytest.fixture
def raw(tmp_path):
    """Three folders of zips, like the 60-file raw drop."""
    a, b, c = tmp_path / "Folder 1", tmp_path / "Folder 2", tmp_path / "Folder 3"
    wave1 = _csv(
        [
            # older record for C1 (dropped by keep-latest)
            "C1,Apex Logistics Pte. Ltd.,Jane,Tan,jane.tan@apex.com,+65 6123 4567,,"
            "Singapore,,IT Director,Busy,Callback,3/1/2026 10:00",
            "C2,Zeta Corp,Bob,Lee,bob.lee@zeta.com,+65 9123 4567,,Singapore,,CIO,"
            "Not Interested,Completed,3/2/2026 11:00",
            ",,,,,,,,,,,,",
            ",,,,,,,,,,,,",
        ]
    )
    wave2 = _csv(
        [
            "C1,Apex Logistics Pte. Ltd.,Jane,Tan,jane.tan@apex.com,+65 6123 4567,,"
            "Singapore,,Head of IT,Interested,Completed,4/1/2026 09:30",
            # different Contact ID, same email as C2 -> merged into one contact
            "C9,Zeta Corp,Bob,Lee,bob.lee@zeta.com,,+65 9123 4567,Singapore,,CIO,"
            "Busy,Callback,4/2/2026 12:00",
            # on the DNC list by phone (written another way there)
            "C3,Omega Ltd,Ann,Ng,ann.ng@omega.com,+60 3-2141 2345,,Malaysia,,CFO,"
            "Busy,Callback,4/3/2026 12:00",
            # no phone -> unusable
            "C4,Nophone Ltd,Tim,Ho,tim.ho@nophone.com,,,Singapore,,CTO,Busy,Callback,"
            "4/3/2026 12:00",
        ]
    )
    _zip(
        a / "wave1.zip", {"wave1.csv": wave1, "readme.txt": b"hello", "logo.png": b"x"}
    )
    _zip(b / "wave2.zip", {"export/wave2.csv": wave2})
    _zip(c / "copy_of_wave1.zip", {"wave1_copy.csv": wave1})  # same content
    _zip(c / "headerless.zip", {"data.csv": b"C7,Foo,Al,Bo,al@foo.com,+6561111111\n"})
    (c / "broken.zip").write_bytes(b"not a zip at all")
    dnc = tmp_path / "dnc.csv"
    dnc.write_text("Email,Phone\nnobody@x.com,0060321412345\n", encoding="utf-8")
    return {"folders": [str(a), str(b), str(c)], "dnc": str(dnc), "root": tmp_path}


def test_scan_audits_without_writing(raw):
    before = sorted(p.name for p in raw["root"].rglob("*"))
    res = rawfeed.scan(raw["folders"], dnc=[raw["dnc"]])
    assert sorted(p.name for p in raw["root"].rglob("*")) == before  # read-only
    t = res["totals"]
    assert t["folders"] == 3
    assert t["zips"] == 5 and t["zip_errors"] == 1
    assert t["files"] == 5 and t["skipped"] == 2
    by = {f["label"]: f for f in res["files"]}
    assert by["wave1.zip/wave1.csv"]["status"] == "Warning"  # blank rows
    assert by["wave1.zip/wave1.csv"]["blank_rows"] == 2
    assert by["wave1.zip/wave1.csv"]["rows"] == 2
    assert by["wave2.zip/export/wave2.csv"]["status"] == "OK"
    assert by["copy_of_wave1.zip/wave1_copy.csv"]["status"] == "Skipped"
    assert "same content" in by["copy_of_wave1.zip/wave1_copy.csv"]["notes"]
    assert by["headerless.zip/data.csv"]["status"] == "Error"
    assert by["wave1.zip/readme.txt"]["status"] == "Skipped"
    assert t["errors"] == 1 and t["rows"] == 6 and t["blank_rows"] == 2
    assert t["dnc_files"] == 1 and t["dnc_rows"] == 1
    zips = {Path(z["zip"]).name: z for z in res["zips"]}
    assert zips["broken.zip"]["status"] == "Error"
    assert "logo.png" in zips["wave1.zip"]["notes"]
    assert res["coverage"]["Contact ID"] == 2
    buf = io.BytesIO()
    rawfeed.write_report(buf, res)
    assert buf.getvalue()[:2] == b"PK"


def test_dry_run_cleans_merges_and_screens(raw):
    res = rawfeed.build(raw["folders"], dnc=[raw["dnc"]])
    s = res["summary"]
    assert s["mode"] == "dry_run" and res["outputs"] == {}
    assert s["rows_read"] == 6
    assert s["older_records_dropped"] == 1
    assert s["duplicates_merged"] == 1
    assert s["unusable_dropped"] == 1
    assert s["dnc_flagged"] == 1 and s["dnc: DNC list (phone)"] == 1
    assert s["files_excluded"] == 1
    rows = {r["Email"]: r for r in res["preview"]}
    assert len(rows) == 3 == s["master_list_rows"]
    jane = rows["jane.tan@apex.com"]
    assert jane["Job Title"] == "Head of IT"  # latest record kept
    assert jane["Company Name"] == "APEX LOGISTICS PTE LTD"
    assert jane["Region"] != ""  # filled from the country
    assert jane["Last Call Date"] == "2026-04-01 09:30"
    assert jane["Phone 1"] == "6561234567"  # dialer format
    bob = rows["bob.lee@zeta.com"]
    assert set(bob["Contact ID"].split(";")) <= {"C2", "C9"}
    assert rows["ann.ng@omega.com"]["DNC List?"] == "Yes"
    assert rows["ann.ng@omega.com"]["Last Result Code"] == "Do Not Call"


def test_dnc_remove_option(raw):
    opts = rawfeed.BuildOptions(dnc_action="remove")
    res = rawfeed.build(raw["folders"], dnc=[raw["dnc"]], opts=opts)
    assert "ann.ng@omega.com" not in {r["Email"] for r in res["preview"]}
    assert res["summary"]["master_list_rows"] == 2


JANE = "C1,Apex,Jane,Tan,jane@apex.com,+65 6123 4567,,Singapore,,CIO,Busy,Callback,"


def test_master_list_alone_is_cleaned(tmp_path):
    m = tmp_path / "master.csv"
    m.write_bytes(
        _csv(
            [
                JANE,
                JANE,
                "C5,Apex,Do,Not,dnc@apex.com,+65 6999 1234,,Singapore,,CFO,Do Not Call,"
                "Invalid,",
            ]
        )
    )
    res = rawfeed.build([], master=[str(m)])
    s = res["summary"]
    assert s["duplicates_merged"] == 1
    assert s["dnc: result code Do Not Call"] == 1


def test_production_writes_new_folder_each_time(raw):
    out = raw["root"] / "out"
    opts = rawfeed.BuildOptions(excel_copy=True)
    r1 = rawfeed.build(raw["folders"], dnc=[raw["dnc"]], opts=opts, write_dir=str(out))
    r2 = rawfeed.build(raw["folders"], dnc=[raw["dnc"]], opts=opts, write_dir=str(out))
    f1, f2 = Path(r1["outputs"]["folder"]), Path(r2["outputs"]["folder"])
    assert f1 != f2 and f1.parent == f2.parent == out
    names = sorted(p.name for p in f1.iterdir())
    assert names == [
        "dnc_contacts.csv",
        "manifest.json",
        "master_list.csv",
        "master_list.xlsx",
        "run_report.xlsx",
    ]
    ml = pd.read_csv(f1 / "master_list.csv", dtype=str, encoding="utf-8-sig")
    assert list(ml.columns) == rawfeed.MASTER_COLUMNS and len(ml) == 3
    man = json.loads((f1 / "manifest.json").read_text(encoding="utf-8"))
    assert man["fingerprint"] == r1["fingerprint"]
    assert man["summary"]["master_list_rows"] == 3


def test_fingerprint_changes_with_files(raw):
    fp = rawfeed.fingerprint({"raw": raw["folders"]})
    assert fp == rawfeed.fingerprint({"raw": raw["folders"]})
    _zip(Path(raw["folders"][0]) / "new.zip", {"n.csv": _csv([])})
    assert fp != rawfeed.fingerprint({"raw": raw["folders"]})


# ------------------------------------------------------------------- API ----


def _wait(c: TestClient, job_id: str) -> dict:
    for _ in range(200):
        j = c.get(f"/api/raw/jobs/{job_id}").json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_api_gated_flow(raw, monkeypatch):
    monkeypatch.setattr(main, "DEFAULT_OUTPUT", raw["root"] / "default_out")
    c = TestClient(main.app)
    form = {"raw": "\n".join(raw["folders"]), "dnc": raw["dnc"]}

    j = _wait(
        c, c.post("/api/raw/jobs", data={**form, "step": "scan"}).json()["job_id"]
    )
    assert j["status"] == "done" and j["result"]["totals"]["files"] == 5
    r = c.get(f"/api/raw/jobs/{j['id']}/file/report")
    assert (
        r.status_code == 200 and "scan_audit.xlsx" in r.headers["content-disposition"]
    )

    # Gate: no production before a dry run
    r = c.post(
        "/api/raw/jobs", data={**form, "step": "production", "dry_run_job": j["id"]}
    )
    assert r.status_code == 409 and "dry run" in r.json()["detail"]

    dry = _wait(
        c, c.post("/api/raw/jobs", data={**form, "step": "dry_run"}).json()["job_id"]
    )
    assert dry["status"] == "done" and dry["result"]["outputs"] == {}
    assert not (raw["root"] / "default_out").exists()

    # Gate: options must match the dry run
    r = c.post(
        "/api/raw/jobs",
        data={
            **form,
            "step": "production",
            "dry_run_job": dry["id"],
            "dnc_action": "remove",
        },
    )
    assert r.status_code == 409 and "Options changed" in r.json()["detail"]

    # Ticking "Also write an Excel copy" after the dry run does not reset the gate
    prod = _wait(
        c,
        c.post(
            "/api/raw/jobs",
            data={
                **form,
                "step": "production",
                "dry_run_job": dry["id"],
                "excel_copy": "true",
            },
        ).json()["job_id"],
    )
    assert prod["status"] == "done"
    assert prod["result"]["outputs"].get("master_list_xlsx")
    folder = Path(prod["result"]["outputs"]["folder"])
    assert folder.parent == raw["root"] / "default_out"
    r = c.get(f"/api/raw/jobs/{prod['id']}/file/master_list")
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbfRECORD ID")
    assert c.get(f"/api/raw/jobs/{prod['id']}/file/folder").status_code == 404

    # Gate: files changed since the dry run
    _zip(Path(raw["folders"][0]) / "late.zip", {"late.csv": _csv([])})
    r = c.post(
        "/api/raw/jobs", data={**form, "step": "production", "dry_run_job": dry["id"]}
    )
    assert r.status_code == 409 and "files changed" in r.json()["detail"]


def test_api_upload_and_validation(raw):
    c = TestClient(main.app)
    data = (Path(raw["folders"][1]) / "wave2.zip").read_bytes()
    up = c.post(
        "/api/raw/upload", files=[("files", ("wave 2.zip", data, "application/zip"))]
    )
    assert up.status_code == 200 and up.json()["files"] == ["wave 2.zip"]
    j = _wait(
        c,
        c.post("/api/raw/jobs", data={"step": "scan", "raw": up.json()["path"]}).json()[
            "job_id"
        ],
    )
    assert j["result"]["totals"]["rows"] == 4
    assert c.post("/api/raw/jobs", data={"step": "nope", "raw": "x"}).status_code == 400
    assert c.post("/api/raw/jobs", data={"step": "scan"}).status_code == 400
    r = c.post(
        "/api/raw/jobs", data={"step": "scan", "raw": str(raw["root"] / "missing")}
    )
    assert r.status_code == 400 and "Not found" in r.json()["detail"]
    assert c.get("/api/raw/jobs/unknown").status_code == 404


def test_api_server_paths_only_from_this_computer(raw, monkeypatch):
    monkeypatch.setattr(main, "_LOCAL_HOSTS", set())
    monkeypatch.delenv("MATCHLINK_ALLOW_LOCAL_PATHS", raising=False)
    c = TestClient(main.app)
    r = c.post("/api/raw/jobs", data={"step": "scan", "raw": raw["folders"][0]})
    assert r.status_code == 403
    data = (Path(raw["folders"][1]) / "wave2.zip").read_bytes()
    up = c.post(
        "/api/raw/upload", files=[("files", ("w.zip", data, "application/zip"))]
    )
    r = c.post("/api/raw/jobs", data={"step": "scan", "raw": up.json()["path"]})
    assert r.status_code == 200  # uploaded files are always allowed
