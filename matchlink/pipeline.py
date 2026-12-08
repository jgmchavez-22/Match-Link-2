"""
MatchLink 2 all-in-one formatter pipeline.

Order of operations (mirrors the workflow proposal's gates):
  1. Exact duplicate rows removed (original Match-Link toggle)
  2. Hygiene: junk values blanked, phones/emails/LinkedIn normalised (logged)
  3. Company name standardized + company key built
  4. Company IDs: registry -> existing IDs in the file -> new IDs minted
  5. Near-match companies flagged (or merged, if explicitly enabled)
  6. Employee size and turnover banded to the locked brackets; industry
     mapped to the standard list; blanks optionally researched online
  7. Contact duplicates (email / LinkedIn / phone) and DNC markers flagged
  8. Original Match-Link helper columns: Cleaned Name + LEFT 25/15/10 formulas
  9. Output in strict column order + Edit Log + Company Registry + Summary
Job titles are never modified.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .bands import standardize_employee_size, standardize_turnover
from .hygiene import (
    clean_email,
    clean_linkedin,
    clean_phone,
    detect_columns,
    has_dnc_marker,
    is_empty,
    is_junk,
)
from .ids import CompanyRegistry, fuzzy_candidates
from .industry import standardize_industry
from .names import clean_company_name, company_key, standardize_company_name
from .research import (
    ResearchCache,
    Researcher,
    ResearchRequest,
    build_researchers,
    research_companies,
)
from .sheetdb import DB_FIELDS, build_updates, empty_counters

CLEANED_COL = "Cleaned Name (exact match, no spaces/chars)"
LEFT_COLS = [
    ("by Left 25 Characters", 25),
    ("by Left 15 Characters", 15),
    ("by Left 10 Characters", 10),
]
NEW_COLS = [
    "Company ID",
    "Standardized Company Name",
    "Employee Size (Std)",
    "Turnover (Std)",
    "Industry (Std)",
]
TAIL_COLS = ["Duplicate Of", "DNC Flag", "Research Sources", "Review Flags"]
MAX_LOG_ROWS = 250_000
FUZZY_MAX_KEYS = 50_000


@dataclass
class FormatOptions:
    company_col: str
    country_col: str | None = None
    employee_col: str | None = None
    turnover_col: str | None = None
    industry_col: str | None = None
    company_id_col: str | None = None
    job_title_col: str | None = None
    deduplicate: bool = True
    clean_contacts: bool = True
    flag_contact_dupes: bool = True
    flag_dnc: bool = True
    fuzzy_threshold: int = 92  # 0 disables near-match detection
    auto_merge_fuzzy: bool = False
    id_prefix: str = "CMP"
    revenue_unit: str = "units"
    uppercase_names: bool = True
    mask_log: bool = True
    research: bool = False  # look up blank size / turnover / industry online
    research_providers: list[str] = field(default_factory=lambda: ["wikidata"])
    research_limit: int = 25  # max companies looked up per run
    research_cache_path: str | None = None
    verify_contacts: bool = False  # Contact Verification checklist
    verify_mx: bool = False  # also look up each email domain's mail server
    title_screener: Any = None  # checklists.TitleScreener (Job Title Screener)


@dataclass
class FormatResult:
    data: pd.DataFrame
    edit_log: pd.DataFrame
    registry: pd.DataFrame
    summary: dict[str, Any]
    columns_used: dict[str, Any]
    database_updates: list[dict[str, Any]] = field(default_factory=list)


def get_column_letter(col_idx: int) -> str:
    """1-based column index -> Excel letter (1 -> A, 27 -> AA)."""
    letter = ""
    while col_idx > 0:
        col_idx, remainder = divmod(col_idx - 1, 26)
        letter = chr(65 + remainder) + letter
    return letter


def _mask(value: Any) -> str:
    s = "" if value is None else str(value)
    if len(s) <= 4:
        return "*" * len(s)
    return s[:2] + "*" * (len(s) - 4) + s[-2:]


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return value


def _unique_name(name: str, existing: list[str]) -> str:
    if name not in existing:
        return name
    i = 2
    while f"{name} ({i})" in existing:
        i += 1
    return f"{name} ({i})"


def _run_checklists(opts, df, headers, email_cols, li_cols, job_col, canonical, flags):
    """Contact Verification and Job Title Screener (see checklists.py)."""
    from .checklists import MxChecker, check_email, check_linkedin
    from .hygiene import find_column

    n = len(df)
    cols: list[tuple[str, list[Any]]] = []
    summary: dict[str, Any] = {}
    if opts.verify_contacts:
        first_c = find_column(headers, ["first name", "firstname", "fname"])
        last_c = find_column(headers, ["last name", "lastname", "lname", "surname"])
        full_c = find_column(headers, ["full name", "fullname", "contact name"])
        dom_c = find_column(
            headers, ["domain", "website", "web site"], ["email", "linkedin"]
        )

        def val(col, i):
            return "" if not col or is_empty(df.at[i, col]) else str(df.at[i, col])

        emails = [
            next((val(c, i) for c in email_cols if val(c, i)), "") for i in range(n)
        ]
        mx = None
        if opts.verify_mx:
            mx = MxChecker()
            mx.prefetch(e.rsplit("@", 1)[1].lower() for e in emails if "@" in e)
        email_out, li_out = [""] * n, [""] * n
        for i in range(n):
            names = {
                "first": val(first_c, i),
                "last": val(last_c, i),
                "full": val(full_c, i),
            }
            st, notes = check_email(
                emails[i],
                company=canonical[i],
                company_domain=val(dom_c, i),
                mx=mx,
                **names,
            )
            email_out[i] = st
            flags[i].extend(f"Email check: {x}" for x in notes)
            li = next((val(c, i) for c in li_cols if val(c, i)), "")
            st, notes = check_linkedin(li, **names)
            li_out[i] = st
            flags[i].extend(f"LinkedIn check: {x}" for x in notes)
        cols += [("Email Check", email_out), ("LinkedIn Check", li_out)]
        summary.update(
            emails_checked=sum(1 for x in email_out if x),
            emails_to_check=sum(1 for x in email_out if x in ("Check", "Invalid")),
            linkedin_checked=sum(1 for x in li_out if x),
            linkedin_to_check=sum(1 for x in li_out if x in ("Check", "Invalid")),
            mail_server_lookup="on" if opts.verify_mx else "off",
        )
    screener = opts.title_screener
    if screener is not None and screener.active and job_col:
        titles = [screener.screen(df.at[i, job_col]) for i in range(n)]
        for i, t in enumerate(titles):
            if t == "Review":
                flags[i].append("Job title not on the approved list: review")
        cols.append(("Title Screen", titles))
        summary.update(
            titles_target=sum(1 for t in titles if t.startswith("Target")),
            titles_not_target=sum(1 for t in titles if t.startswith("Not target")),
            titles_review=sum(1 for t in titles if t == "Review"),
        )
    return cols, summary


def run_pipeline(
    df: pd.DataFrame,
    opts: FormatOptions,
    registry_pairs: list[tuple[str, str]] | None = None,
    researchers: list[Researcher] | None = None,
    database_rows: list[dict[str, str]] | None = None,
) -> FormatResult:
    if opts.company_col not in df.columns:
        raise ValueError(
            f"Column '{opts.company_col}' not found in file. "
            f"Available: {list(df.columns)}"
        )
    for label, col in [
        ("Country", opts.country_col),
        ("Employee size", opts.employee_col),
        ("Turnover", opts.turnover_col),
        ("Industry", opts.industry_col),
        ("Company ID", opts.company_id_col),
    ]:
        if col and col not in df.columns:
            raise ValueError(f"{label} column '{col}' not found in file.")

    headers = [str(c) for c in df.columns]
    detected = detect_columns(headers)
    job_col = opts.job_title_col or detected["job_title"]
    protected = {opts.company_col, job_col} - {None}

    rows_in = len(df)
    if opts.deduplicate:
        df = df.drop_duplicates().reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    df = df.astype(object)
    exact_dupes_removed = rows_in - len(df)

    n = len(df)
    flags: list[list[str]] = [[] for _ in range(n)]
    log: list[dict[str, Any]] = []
    log_truncated = False

    def add_log(
        i: int, col: str, before: Any, after: Any, rule: str, pii: bool
    ) -> None:
        nonlocal log_truncated
        if len(log) >= MAX_LOG_ROWS:
            log_truncated = True
            return
        b, a = _cell(before), _cell(after)
        if pii and opts.mask_log:
            b, a = _mask(b), _mask(a)
        log.append({"Row": i + 2, "Column": col, "Before": b, "After": a, "Rule": rule})

    # ---- 2. hygiene -----------------------------------------------------
    phone_cols = [c for c in detected["phones"] if c not in protected]
    email_cols = [c for c in detected["emails"] if c not in protected]
    li_cols = [c for c in detected["linkedin"] if c not in protected]
    edits = 0
    if opts.clean_contacts:
        for col in df.columns:
            if col == job_col:
                continue  # job titles are locked
            mask = df[col].map(is_junk)
            if not mask.any():
                continue
            for i in mask[mask].index:
                add_log(int(i), col, df.at[i, col], "", "Junk value blanked", False)
                edits += 1
            df.loc[mask, col] = ""
        for cols, fn, rule in [
            (phone_cols, clean_phone, "Phone cleaned to digits"),
            (email_cols, clean_email, "Email trimmed/lowercased"),
            (li_cols, clean_linkedin, "LinkedIn URL canonicalised"),
        ]:
            for col in cols:
                for i in range(n):
                    v = df.at[i, col]
                    if is_empty(v):
                        continue
                    new, note = fn(v)
                    if note:
                        flags[i].append(note)
                    if str(new) != str(v):
                        add_log(i, col, v, new, rule, True)
                        df.at[i, col] = new
                        edits += 1

    # ---- 3. names + keys -----------------------------------------------
    names = df[opts.company_col].tolist()
    countries = df[opts.country_col].tolist() if opts.country_col else [None] * n
    std_names: list[str] = []
    keys: list[str] = []
    for i in range(n):
        raw = names[i]
        if is_empty(raw) or is_junk(raw):
            std_names.append("")
            keys.append("")
            flags[i].append("Company name missing")
            continue
        std, notes = standardize_company_name(
            raw, countries[i], upper=opts.uppercase_names
        )
        flags[i].extend(notes)
        std_names.append(std)
        keys.append(company_key(raw, countries[i]))

    # ---- 4. registry + existing IDs ------------------------------------
    reg = CompanyRegistry(prefix=opts.id_prefix)
    registry_conflicts: list[str] = []
    for cid, rname in registry_pairs or []:
        k = company_key(rname)
        std, _ = standardize_company_name(rname, upper=opts.uppercase_names)
        note = reg.seed(cid, k, std, "registry")
        if note:
            registry_conflicts.append(note)
    # Company database (Google Sheet): same as a registry, plus known values.
    db_values: dict[str, dict[str, str]] = {}
    db_loaded = 0
    for row in database_rows or []:
        cid = str(row.get("Company ID", "") or "").strip()
        rname = str(row.get("Standardized Company Name", "") or "").strip()
        if not cid or not rname:
            continue
        db_loaded += 1
        std, _ = standardize_company_name(rname, upper=opts.uppercase_names)
        note = reg.seed(cid, company_key(rname), std, "registry")
        if note:
            registry_conflicts.append(f"Company database: {note}")
        db_values[cid] = {f: str(row.get(f, "") or "").strip() for f in DB_FIELDS}

    existing_ids = (
        df[opts.company_id_col].tolist() if opts.company_id_col else [None] * n
    )
    for i in range(n):
        cid = existing_ids[i]
        if keys[i] and not is_empty(cid):
            note = reg.seed(str(cid).strip(), keys[i], std_names[i], "input")
            if note:
                flags[i].append(note)

    # ---- 5. near matches ------------------------------------------------
    alias: dict[str, tuple[str, float]] = {}
    near: dict[str, tuple[str, float]] = {}
    near_status = "off"
    if opts.fuzzy_threshold and opts.fuzzy_threshold > 0:
        all_keys = keys + list(reg.by_key.keys())
        uniq = len({k for k in all_keys if k and len(k) >= 4})
        if uniq > FUZZY_MAX_KEYS:
            near_status = (
                f"skipped: {uniq:,} unique companies is over the "
                f"{FUZZY_MAX_KEYS:,} limit (exact-key IDs still assigned)"
            )
        else:
            near_status = f"on (threshold {opts.fuzzy_threshold})"
        near = fuzzy_candidates(all_keys, opts.fuzzy_threshold, FUZZY_MAX_KEYS)
        if opts.auto_merge_fuzzy:
            # Merge a key into its near match only when that match is already
            # known (registry / existing ID) or appears earlier in this lot.
            first_seen: dict[str, int] = {}
            for i, k in enumerate(keys):
                first_seen.setdefault(k, i)
            for k, (other, score) in near.items():
                if k in reg.by_key:
                    continue
                if other in reg.by_key or first_seen.get(other, 1e18) < first_seen.get(
                    k, 1e18
                ):
                    alias[k] = (other, score)

    # ---- assign ---------------------------------------------------------
    assigned: list[str] = [""] * n
    records = [None] * n
    for i in range(n):
        k = keys[i]
        if not k:
            continue
        if k in alias:
            other, score = alias[k]
            flags[i].append(
                f"Auto-merged with near match '{other}' (score {score:.0f})"
            )
            k = other
        rec = reg.assign(k, std_names[i])
        records[i] = rec
        assigned[i] = rec.company_id
        if opts.company_id_col and not is_empty(existing_ids[i]):
            assigned[i] = str(existing_ids[i]).strip()

    if not opts.auto_merge_fuzzy:
        for i in range(n):
            k = keys[i]
            if k and k in near:
                other, score = near[k]
                orec = reg.by_key.get(other)
                if orec and orec.company_id != assigned[i]:
                    flags[i].append(
                        f"Possible match: {orec.canonical_name or other} "
                        f"({orec.company_id}, score {score:.0f})"
                    )

    canonical = [rec.canonical_name if rec else "" for rec in records]

    # ---- 6. bands -------------------------------------------------------
    emp_out = [""] * n
    turn_out = [""] * n
    emp_ok = emp_flag = turn_ok = turn_flag = 0
    if opts.employee_col:
        for i, v in enumerate(df[opts.employee_col].tolist()):
            band, note = standardize_employee_size(v)
            emp_out[i] = band
            if band:
                emp_ok += 1
            if note:
                emp_flag += 1
                flags[i].append(note)
    if opts.turnover_col:
        for i, v in enumerate(df[opts.turnover_col].tolist()):
            band, note = standardize_turnover(v, opts.revenue_unit)
            turn_out[i] = band
            if band:
                turn_ok += 1
            if note:
                turn_flag += 1
                flags[i].append(note)
    ind_out = [""] * n
    ind_ok = ind_flag = 0
    if opts.industry_col:
        for i, v in enumerate(df[opts.industry_col].tolist()):
            label, note = standardize_industry(v)
            ind_out[i] = label
            if label:
                ind_ok += 1
            if note:
                ind_flag += 1
                flags[i].append(note)

    # ---- 6a. fill blanks from the company database --------------------
    src_out = [""] * n
    db_filled = 0
    outs_by_field = {
        "Employee Size": emp_out,
        "Turnover": turn_out,
        "Industry": ind_out,
    }
    for i in range(n):
        known = db_values.get(assigned[i])
        if not known:
            continue
        for f, (label, allowed) in DB_FIELDS.items():
            col = outs_by_field[f]
            if not col[i] and known[f] in allowed:
                col[i] = known[f]
                db_filled += 1
                add_log(i, label, "", known[f], "From company database", False)
                if "Company database" not in src_out[i]:
                    src_out[i] = "; ".join(
                        x for x in (src_out[i], "Company database") if x
                    )

    # ---- 6b. research blanks online ------------------------------------
    research_info = _research_blanks(
        opts,
        researchers,
        keys,
        canonical,
        countries,
        emp_out,
        turn_out,
        ind_out,
        flags,
        src_out,
        add_log,
    )

    # ---- 7. contact duplicates + DNC -----------------------------------
    dup_out = [""] * n
    if opts.flag_contact_dupes:
        seen: dict[tuple[str, str], int] = {}
        for i in range(n):
            hits = []
            ckeys: list[tuple[str, str]] = []
            for col in email_cols:
                e, _ = clean_email(df.at[i, col])
                if e:
                    ckeys.append(("email", e))
            for col in li_cols:
                li, _ = clean_linkedin(df.at[i, col])
                if li:
                    ckeys.append(("LinkedIn", li))
            for col in phone_cols:
                p, _ = clean_phone(df.at[i, col])
                if p and len(p) >= 7:
                    ckeys.append(("phone", p))
            for ck in ckeys:
                if ck in seen and seen[ck] != i:
                    hits.append((seen[ck], ck[0]))
                else:
                    seen.setdefault(ck, i)
            if hits:
                first = min(h[0] for h in hits)
                kinds = sorted({h[1] for h in hits if h[0] == first})
                dup_out[i] = f"Row {first + 2} ({', '.join(kinds)})"
    dnc_out = [""] * n
    if opts.flag_dnc:
        for col in detected["dnc_sources"]:
            for i, v in enumerate(df[col].tolist()):
                if has_dnc_marker(v):
                    dnc_out[i] = "DNC"

    # ---- 7b. checklists: contact verification + job title screener ----
    check_cols, check_summary = _run_checklists(
        opts, df, headers, email_cols, li_cols, job_col, canonical, flags
    )

    # ---- 8. assemble in strict column order ----------------------------
    out = df.copy()
    existing_cols = [str(c) for c in out.columns]

    if opts.company_id_col:
        id_col = opts.company_id_col
        for i in range(n):
            if is_empty(out.at[i, id_col]) and assigned[i]:
                add_log(i, id_col, "", assigned[i], "Company ID assigned", False)
                out.at[i, id_col] = assigned[i]
        id_values = None
    else:
        id_values = assigned

    plan: list[tuple[str, list[Any]]] = []
    if id_values is not None:
        plan.append(("Company ID", id_values))
    plan += [
        ("Standardized Company Name", canonical),
        ("Employee Size (Std)", emp_out),
        ("Turnover (Std)", turn_out),
        ("Industry (Std)", ind_out),
        (
            CLEANED_COL,
            [clean_company_name(x) if isinstance(x, str) else "" for x in names],
        ),
    ]
    for col_name, values in plan:
        final = _unique_name(col_name, existing_cols)
        out[final] = values
        existing_cols.append(final)
        if col_name == CLEANED_COL:
            cleaned_final = final

    letter = get_column_letter(existing_cols.index(cleaned_final) + 1)
    for col_name, width in LEFT_COLS:
        final = _unique_name(col_name, existing_cols)
        out[final] = [f"=LEFT({letter}{r}, {width})" for r in range(2, n + 2)]
        existing_cols.append(final)

    for col_name, values in [
        *check_cols,
        ("Duplicate Of", dup_out),
        ("DNC Flag", dnc_out),
        ("Research Sources", src_out),
        ("Review Flags", ["; ".join(dict.fromkeys(f)) for f in flags]),
    ]:
        final = _unique_name(col_name, existing_cols)
        out[final] = values
        existing_cols.append(final)

    # ---- 9. registry / summary -----------------------------------------
    reg_rows = []
    for rec in sorted(reg.by_id.values(), key=lambda r: r.company_id):
        variants = [v for v in rec.names if v]
        reg_rows.append(
            {
                "Company ID": rec.company_id,
                "Standardized Company Name": rec.canonical_name,
                "Match Key": rec.key,
                "Rows In This Lot": rec.rows,
                "Name Variants": " | ".join(variants),
                "Source": rec.source,
            }
        )
    registry_df = pd.DataFrame(
        reg_rows,
        columns=[
            "Company ID",
            "Standardized Company Name",
            "Match Key",
            "Rows In This Lot",
            "Name Variants",
            "Source",
        ],
    )

    companies_in_lot = len({a for a in assigned if a})
    summary = {
        "rows_in": rows_in,
        "rows_out": n,
        "exact_duplicates_removed": exact_dupes_removed,
        "companies_in_lot": companies_in_lot,
        "new_company_ids": sum(
            1 for r in reg.by_id.values() if r.source == "new" and r.rows
        ),
        "existing_company_ids_reused": sum(
            1 for r in reg.by_id.values() if r.source != "new" and r.rows
        ),
        "employee_size_banded": emp_ok,
        "employee_size_flagged": emp_flag,
        "turnover_banded": turn_ok,
        "turnover_flagged": turn_flag,
        "industry_mapped": ind_ok,
        "industry_flagged": ind_flag,
        **research_info,
        **check_summary,
        "contact_duplicates": sum(1 for d in dup_out if d),
        "dnc_rows": sum(1 for d in dnc_out if d),
        "rows_needing_review": sum(1 for f in flags if f),
        "cell_edits_logged": len(log),
        "edit_log_truncated": log_truncated,
        "registry_conflicts": registry_conflicts[:50],
        "near_match_check": near_status,
        "possible_company_matches": sum(
            1 for f in flags for x in f if x.startswith("Possible match")
        ),
    }
    columns_used = {
        "company": opts.company_col,
        "country": opts.country_col,
        "employee_size": opts.employee_col,
        "turnover": opts.turnover_col,
        "industry": opts.industry_col,
        "company_id": opts.company_id_col,
        "job_title_locked": job_col,
        "phones": phone_cols,
        "emails": email_cols,
        "linkedin": li_cols,
        "dnc_sources": detected["dnc_sources"] if opts.flag_dnc else [],
    }
    edit_log = pd.DataFrame(log, columns=["Row", "Column", "Before", "After", "Rule"])

    # ---- 10. company database updates ----------------------------------
    lot: dict[str, dict[str, Any]] = {}
    for i in range(n):
        cid = assigned[i]
        if not cid:
            continue
        c = lot.get(cid)
        if c is None:
            rec = records[i]
            c = lot[cid] = {
                "company_id": cid,
                "name": canonical[i],
                "key": rec.key if rec else keys[i],
                "country": "",
                "variants": [],
                "rows": 0,
                **empty_counters(),
            }
        c["rows"] += 1
        if not c["country"] and not is_empty(countries[i]):
            c["country"] = str(countries[i]).strip()
        if std_names[i]:
            c["variants"].append(std_names[i])
        for f, col in outs_by_field.items():
            if col[i]:
                c[f][col[i]] += 1
    db_updates, db_conflicts = build_updates(database_rows or [], list(lot.values()))
    existing_db_ids = {
        str(r.get("Company ID", "")).strip() for r in database_rows or []
    }
    summary.update(
        database_companies_loaded=db_loaded,
        database_ids_reused=sum(1 for cid in lot if cid in existing_db_ids),
        database_fields_filled=db_filled,
        database_new_companies=sum(
            1 for u in db_updates if u["Company ID"] not in existing_db_ids
        ),
        database_conflicts=db_conflicts[:50],
    )
    return FormatResult(out, edit_log, registry_df, summary, columns_used, db_updates)


_TRAILING_NOTE = re.compile(r"\s*\([^)]*\)\s*$")
_FIELD_LABEL = {
    "employee_size": "Employee Size (Std)",
    "turnover": "Turnover (Std)",
    "industry": "Industry (Std)",
}
_FIELD_ATTR = {
    "employee_size": "employees",
    "turnover": "revenue",
    "industry": "industry",
}


def _std_researched(f: str, raw: str) -> tuple[str, str]:
    if f == "industry":
        return standardize_industry(raw)
    value = _TRAILING_NOTE.sub("", raw)  # drop "(2024)" / "(FY2024)"
    if f == "employee_size":
        return standardize_employee_size(value)
    return standardize_turnover(value, "units")


def _research_blanks(
    opts: FormatOptions,
    researchers: list[Researcher] | None,
    keys: list[str],
    canonical: list[str],
    countries: list[Any],
    emp_out: list[str],
    turn_out: list[str],
    ind_out: list[str],
    flags: list[list[str]],
    src_out: list[str],
    add_log: Any,
) -> dict[str, Any]:
    """Fill blank Std cells from online lookups, one lookup per company."""
    info: dict[str, Any] = {
        "research": "off",
        "companies_researched": 0,
        "companies_not_researched_over_limit": 0,
        "researched_employee_size": 0,
        "researched_turnover": 0,
        "researched_industry": 0,
        "research_problems": [],
    }
    if not opts.research:
        return info
    problems: list[str] = []
    if researchers is None:
        researchers, problems = build_researchers(opts.research_providers)
    if not researchers:
        info["research"] = "skipped: no research provider available"
        info["research_problems"] = problems
        return info

    outs = {"employee_size": emp_out, "turnover": turn_out, "industry": ind_out}
    need: dict[str, set[str]] = {}
    first_row: dict[str, int] = {}
    for i, k in enumerate(keys):
        if not k:
            continue
        missing = {f for f, col in outs.items() if not col[i]}
        if missing:
            need.setdefault(k, set()).update(missing)
            first_row.setdefault(k, i)
    ordered = sorted(need, key=lambda k: first_row[k])
    chosen = ordered[: max(0, int(opts.research_limit))]
    info["companies_not_researched_over_limit"] = len(ordered) - len(chosen)

    reqs = []
    for k in chosen:
        i = first_row[k]
        c = countries[i]
        country = None if is_empty(c) else str(c).strip()
        reqs.append(ResearchRequest(k, canonical[i], country, need[k]))
    results = (
        research_companies(reqs, researchers, ResearchCache(opts.research_cache_path))
        if reqs
        else {}
    )

    counts = {f: 0 for f in outs}
    for k, res in results.items():
        if res.error:
            problems.append(f"{canonical[first_row[k]]}: {res.error}")
        for f, col in outs.items():
            raw = getattr(res, _FIELD_ATTR[f])
            if not raw:
                continue
            band, note = _std_researched(f, raw)
            who = res.provider.get(f, "online")
            url = res.sources.get(f, "")
            label = _FIELD_LABEL[f]
            for i, rk in enumerate(keys):
                if rk != k or col[i]:
                    continue
                if band:
                    col[i] = band
                    counts[f] += 1
                    add_log(i, label, "", band, f"Researched ({who}): {raw}", False)
                    flags[i].append(
                        f"Researched {label} = {band} from {who} ({raw}); verify"
                    )
                else:
                    flags[i].append(f"Researched {label} not used: {note or raw}")
                if url and url not in src_out[i]:
                    src_out[i] = "; ".join(x for x in (src_out[i], url) if x)

    info.update(
        research="on (" + ", ".join(r.name for r in researchers) + ")",
        companies_researched=len(results),
        researched_employee_size=counts["employee_size"],
        researched_turnover=counts["turnover"],
        researched_industry=counts["industry"],
        research_problems=problems[:50],
    )
    return info
