# MatchLink 2 // All-in-One Formatter

> One upload: standardized company names, auto-assigned Company IDs, employee size and turnover bands, cleaned contacts, review flags, and the original Match-Link `Cleaned Name` / `LEFT 25 / 15 / 10` helper columns.

MatchLink 2 builds on [Match-Link](https://github.com/jgmchavez-22/Match-Link) and keeps every original feature. It adds the formatting steps from the G9 data-cleaning workflow proposal (Part A: UPDATING), so one lot comes out paste-ready for the masterlist and for the Part B database.

---

## What it does

| Step | What happens | Source of the rule |
|---|---|---|
| 1. Exact duplicates | Optional removal of identical rows (original toggle) | Match-Link v1 |
| 2. Hygiene | Junk (`N/A`, `TBD`, `#REF!`, `#N/A`, `-`…) is blanked. Phones become digits only, never scientific notation. Emails are trimmed and lowercased. LinkedIn URLs are canonicalized. **Job titles are never touched.** | Workflow .md rules; Doc 03 §3D; Job Screener VLOOKUP rule |
| 3. Company name standardization | `Apex Cyber Solutions Pte. Ltd.` → `APEX CYBER SOLUTIONS PTE LTD`; `Sdn. Bhd.` → `SDN BHD`; `Corporation` → `CORP`; `Tesla, Inc.` → `TESLA INC`; `PT. ABC` → `PT ABC` | Sample demo lot "Masterlist Account Name" |
| 4. Company ID | Rows for the same company share one ID (e.g. `CMP_0000001`). Existing IDs and uploaded registry IDs are kept. New IDs continue the sequence. | Doc 03 §2 (deterministic keys, immutable IDs) |
| 5. Near matches | Typos like `Meridian Cloud Systms` are **flagged** "Possible match", not merged. Auto-merge is opt-in. | Doc 03 §5 (never auto-merge) |
| 6. Employee size | Mapped to the 8 locked brackets | Doc 03 §3A / Gem masterlist |
| 7. Turnover | Mapped to the 5 locked USD brackets | Doc 03 §3B / Gem masterlist |
| 8. Contacts | Duplicate email/LinkedIn/phone → `Duplicate Of: Row N (email)`. DNC markers → `DNC Flag` | Workflow dedupe + DNC screening |
| 9. Original helpers | `Cleaned Name (exact match, no spaces/chars)` + `=LEFT(...,25/15/10)` live formulas, byte-for-byte the same as v1 | Match-Link v1 |
| 10. Audit | Every cell edit goes to the **Edit Log**, with phones and emails masked by default. A **Review Queue** sheet lists every flagged row. | Workflow "log every edit", "mask sensitive data" |

### "Private Limited" depends on the country

Following Tessa's review note, `Private Limited` becomes:
- `PTE LTD` when Country is Singapore
- `PVT LTD` when Country is India

For any other country, or when no country is given, it is **left as written and flagged** rather than guessed.

### Locked brackets

**Employee size (8):** `1-50` · `51-200` · `201-500` · `501-1000` · `1001-5000` · `5001-10000` · `10001-100000` · `100000+`

**Turnover / annual revenue (5, USD):** `$250M - $500M` · `$500M - $1B` · `$1B - $10B` · `$10B - $100B` · `$100B+`

A value gets a bracket **only if it fits entirely inside one**. These cases are left blank and flagged for review:

| Input | Result |
|---|---|
| `350`, `1,234`, `12K`, `approx. 300` | banded |
| `51-200`, `250 to 499`, `1,001-5,000 employees` | banded (range fits one bracket) |
| `11-500`, `50 to 99`, `10,001+` | **flagged**: spans two brackets |
| `$300M`, `1.2 billion`, `USD 750 million`, `$1 to 5 Billion` | banded |
| `$100M` | **flagged**: below $250M, no locked bracket |
| `€2B`, `PHP 5 billion`, `SGD 300M` | **flagged**: not USD; no exchange rate is assumed |
| `$1B+` | **flagged**: open-ended |

If a revenue column holds bare numbers in thousands (for example ZoomInfo's "Revenue (in 000s USD)"), set **Bare revenue numbers are in → USD thousands**.

### Output (strict column order)

`[all original columns]` → `Company ID` → `Standardized Company Name` → `Employee Size (Std)` → `Turnover (Std)` → `Cleaned Name (exact match, no spaces/chars)` → `by Left 25 Characters` → `by Left 15 Characters` → `by Left 10 Characters` → `Duplicate Of` → `DNC Flag` → `Review Flags`

- If you map an existing Company ID column, it is filled in place: blanks get new IDs and existing IDs are never changed. No second ID column is added.
- **Excel** export gives one workbook with five sheets: **Formatted List**, **Review Queue**, **Company Registry**, **Edit Log** and **Summary**.
- **CSV** export gives a `.zip` with the same five tables.

### Keeping Company IDs stable across lots

Upload the previous run's workbook (or its `Company Registry` sheet as CSV) in the **Company Registry** field.
- Companies already in the registry keep their ID and their registry name.
- New companies continue the numbering (`CMP_0000042`, `CMP_0000043`…).

---

## Run it

**Windows:** double-click `run.bat`. It installs missing packages and opens http://localhost:8002.

**Manual:**
```bash
pip install -r requirements.txt
uvicorn main:app --port 8002
```

**Docker:** `docker compose up --build`, then open http://localhost:8002.

Try it with `samples/demo_lot_matchlink2.xlsx`. It is the G9 sample demo lot plus Employees and Annual Revenue columns and two extra test rows: a re-spelled company and a typo'd company.

The UI has two modes:
- **All-in-One Formatter** (default)
- **Classic Templater**: the original Match-Link output, unchanged

### API

| Endpoint | Purpose |
|---|---|
| `POST /api/analyze` | Headers, row count, auto-detected columns |
| `POST /api/format` | The all-in-one formatter. Form fields: `company_col` (required), `country_col`, `employee_col`, `turnover_col`, `company_id_col`, `export_format` (`excel`/`csv`), `deduplicate`, `clean_contacts`, `flag_contact_dupes`, `flag_dnc`, `fuzzy_threshold` (0–100, 0 = off), `auto_merge_fuzzy`, `id_prefix`, `revenue_unit` (`units`/`thousands`/`millions`), `uppercase_names`, `mask_log`, optional `registry_file` |
| `GET /api/download/{id}` | Download a result (single use, 30-minute TTL) |
| `POST /api/parse-headers`, `POST /api/template` | Original Match-Link endpoints, unchanged |
| `GET /api/health` | Status + version |

The core is also usable without the web app:

```python
from matchlink import run_pipeline, FormatOptions

result = run_pipeline(
    df,
    FormatOptions(
        company_col="Company Name",
        country_col="Country",
        employee_col="Employees",
        turnover_col="Revenue",
    ),
)
result.data, result.edit_log, result.registry, result.summary
```

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest --cov=. --cov-report=term-missing   # 120 tests: 30 original + 90 new
ruff check . && ruff format --check .
```

**Performance:** a synthetic 100,000-row lot runs through the pipeline in about 21 seconds on a desktop.
- Near-match detection is skipped above 50,000 unique companies. The Summary says when this happens.
- Exact-key Company IDs are always assigned.

---

## Open items `[INPUT NEEDED]`

- **Company ID format.** Doc 03 confirms a `COMPANY ID` field in the raw Incall exports but does not document its format. MatchLink 2 defaults to `CMP_0000001`, mirroring the documented RECORD ID pattern `<PREFIX>_<7-digit>`. Set the prefix in the UI once the real format is confirmed.
- **Revenue under $250M.** The locked revenue brackets start at $250M, so smaller companies are flagged and get no bracket. Decide whether Part B needs a lower bracket.
- **Non-USD turnover.** It is flagged, not converted. If the team wants automatic conversion, an approved rate source and date are needed.

---

## Project structure

```
matchlink-2/
├── main.py                 # FastAPI app: original + MatchLink 2 endpoints
├── matchlink/
│   ├── names.py            # original suffix/cleaning functions + display standardization + company key
│   ├── ids.py              # Company ID registry, minting, near-match detection
│   ├── bands.py            # locked employee-size and turnover brackets
│   ├── hygiene.py          # junk, phone, email, LinkedIn, DNC, column detection
│   └── pipeline.py         # the all-in-one formatter
├── static/                 # web UI (index.html, app.js, style.css)
├── tests/
│   ├── test_templater.py   # original Match-Link suite (unchanged)
│   └── test_matchlink2.py  # MatchLink 2 suite
├── samples/demo_lot_matchlink2.xlsx
└── run.bat / run.sh / Dockerfile / docker-compose.yml
```

---

## Author & Attribution

Developed by **Jan Gabriel Chavez** ([@jgmchavez-22](https://github.com/jgmchavez-22)), Database Management & Workflow Automation Specialist. MatchLink 2 extends the original Match-Link (MIT License).
