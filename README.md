# MatchLink 2 // All-in-One Formatter

> One upload: standardized company names, auto-assigned Company IDs, employee size, turnover and industry standardized (with optional online lookup for blanks), cleaned contacts, review flags, and the original Match-Link `Cleaned Name` / `LEFT 25 / 15 / 10` helper columns, plus the **AI Checklists** (contact verification, job title screening). Also **EOC Break**, the End of Campaign report, and **Auto-Unzip**, which turns the raw Incall zips into one clean Master List.

MatchLink 2 builds on [Match-Link](https://github.com/jgmchavez-22/Match-Link) and keeps every original feature. It also includes [EOC-Break-FRVNT](https://github.com/jgmchavez-22/EOC-Break-FRVNT) as the **EOC Break** mode and [contact-lot-cleaner](https://github.com/jgmchavez-22/contact-lot-cleaner) as the **Fervent Lot Cleaner** mode. It adds the formatting steps from the G9 data-cleaning workflow proposal (Part A: UPDATING), so one lot comes out paste-ready for the masterlist and for the Part B database.

## Download

**[Download MatchLink2.exe](https://github.com/jgmchavez-22/Match-Link-2/releases/latest/download/MatchLink2.exe)** (Windows, portable, no install or Python needed). Double-click it and MatchLink 2 opens in your browser. Windows SmartScreen may warn the first time because the exe is not signed: choose **More info → Run anyway**. All versions are on the [Releases page](https://github.com/jgmchavez-22/Match-Link-2/releases). See [Portable exe](#portable-exe-no-python-needed) for details.

To try every tab with fictional data, follow the [demo guide](samples/demo/DEMO_GUIDE.md).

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
| 7b. Industry | Mapped to one of 23 standard industries (see below) | Workflow "standardized industry classifications" |
| 7c. Research blanks (optional) | Blank Employee Size, Turnover and Industry looked up online, one lookup per company. Only blank cells are filled; every filled cell is flagged "verify" with its source link. | Workflow "research and populate missing fields" |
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

### Industry

Mapped to one of these 23 industries (ZoomInfo's top-level list, the source the team evaluated):

`Agriculture` · `Business Services` · `Construction` · `Consumer Services` · `Education` · `Energy, Utilities & Waste` · `Finance` · `Government` · `Healthcare Services` · `Holding Companies & Conglomerates` · `Hospitality` · `Hospitals & Physicians Clinics` · `Insurance` · `Law Firms & Legal Services` · `Manufacturing` · `Media & Internet` · `Minerals & Mining` · `Organizations` · `Real Estate` · `Retail` · `Software` · `Telecommunications` · `Transportation`

| Input | Result |
|---|---|
| `Computer Software`, `IT & Services`, `Cybersecurity` | `Software` |
| `Banking`, `Financial Services` | `Finance` |
| `Hospital & Health Care` | `Hospitals & Physicians Clinics` |
| `Logistics & Supply Chain` | `Transportation` |
| `Technology`, `Other` | **flagged**: too general |
| `Banking and Mining` | **flagged**: matches several industries |

The list and its keyword rules live in [`matchlink/industry.py`](matchlink/industry.py).

### Researching blanks online

Tick **Research blank Employee Size, Turnover and Industry online**. For each company with a blank in any of the three:

1. **Wikidata** (free, no key). It accepts a Wikidata entry only when its name or alias matches the company exactly after legal suffixes are removed. If two entries match, it skips the company rather than pick one. It works well for large and listed companies; most small companies aren't on Wikidata.
2. **Claude web search** (optional, paid). It fills what Wikidata didn't find. It needs Anthropic credentials on the machine running MatchLink: run `ant auth login` or set `ANTHROPIC_API_KEY`. Claude is told to report only facts stated on a page it found, each with its URL, and to leave a field blank rather than estimate. Any fact without a source URL is thrown away.

What happens to the results:
- **Same bracket rules.** Researched values go through the same rules as typed ones, so a non-USD revenue or a range that spans two brackets is still flagged, not banded.
- **Nothing overwritten.** Original columns and typed values are never overwritten.
- **Flagged and logged.** Every filled cell gets a `Researched … ; verify` flag and appears in the Review Queue. Its URL goes in the **Research Sources** column, and the fill is recorded in the Edit Log.
- **Limit and cache.** At most N companies are looked up per run (default 25, set in the UI). Results are cached in `research_cache.json` for 90 days, so re-runs don't look the same company up again.
- **What gets sent.** Only company names and countries are sent to Wikidata or Anthropic. Contact data never is.

If a revenue column holds bare numbers in thousands (for example ZoomInfo's "Revenue (in 000s USD)"), set **Bare revenue numbers are in → USD thousands**.

### Output (strict column order)

`[all original columns]` → `Company ID` → `Standardized Company Name` → `Employee Size (Std)` → `Turnover (Std)` → `Industry (Std)` → `Cleaned Name (exact match, no spaces/chars)` → `by Left 25 Characters` → `by Left 15 Characters` → `by Left 10 Characters` → `Duplicate Of` → `DNC Flag` → `Research Sources` → `Review Flags`

- If you map an existing Company ID column, it is filled in place: blanks get new IDs and existing IDs are never changed. No second ID column is added.
- **Excel** export gives one workbook with six sheets: **Formatted List**, **Review Queue**, **Company Registry**, **Database Updates**, **Edit Log** and **Summary**.
- **CSV** export gives a `.zip` with the same six tables.

### Company Database (Google Sheet)

A Google Sheet is the team's master list of companies and Company IDs. Connect it in **Processing Options → Company Database → Connection settings**. The link is saved in `matchlink_config.json`, which is not committed.

**Before each run**, MatchLink 2 reads the sheet:
- **IDs stay the same.** A company already in the sheet keeps its Company ID, and new companies continue the numbering.
- **Blanks are filled.** Known Employee Size, Turnover and Industry fill blank cells. These are marked `Company database` in **Research Sources** and recorded in the Edit Log. Typed values are not replaced.

**After each run**, new and updated companies are written back:
- **IDs and names never change.** Company IDs and names already in the sheet are never changed.
- **Only blank fields are filled.** A blank field in the sheet is filled from the lot.
- **Differences are reported, not written.** If the lot has a different value from the sheet, the sheet keeps its value and the difference appears in the Summary as `database_conflicts`.
- **Every run lists the changes.** The download gets a **Database Updates** sheet with exactly the rows written, or the rows that would be written in read-only mode.

Sheet columns: `Company ID` · `Standardized Company Name` · `Match Key` · `Country` · `Employee Size` · `Turnover` · `Industry` · `Name Variants` · `Times Seen` · `First Seen` · `Last Updated` · `Source`.

There are two ways to connect:

| Connection | Reads | Saves | Setup |
|---|---|---|---|
| Sheet link | yes | no (copy rows from **Database Updates** by hand) | Share the sheet as "Anyone with the link can view" and paste its link |
| Apps Script web app | yes | yes | See below. The sheet can stay private. |

**Apps Script setup (once, by the sheet owner):**
1. Open the sheet, then **Extensions → Apps Script**.
2. Replace the code with [`apps_script/MatchLinkDB.gs`](apps_script/MatchLinkDB.gs) and set `TOKEN` to a long random value.
3. **Deploy → New deployment → Web app**. Set **Execute as: Me** and **Who has access: Anyone**, authorize when asked, and copy the URL ending in `/exec`.
4. In MatchLink 2, paste that URL and the same token, then click **Connect & test**.

Requests without the token are refused. The script creates a `Companies` tab with the headers on first save.

### Keeping Company IDs stable across lots

Upload the previous run's workbook (or its `Company Registry` sheet as CSV) in the **Company Registry** field.
- Companies already in the registry keep their ID and their registry name.
- New companies continue the numbering (`CMP_0000042`, `CMP_0000043`…).

---

## EOC Break (End of Campaign report)

EOC Break is a port of [EOC-Break-FRVNT](https://github.com/jgmchavez-22/EOC-Break-FRVNT) to Python. It keeps the same rules and the same workbook, so there is no separate HTML page or proxy server to run.

1. **Load the finished campaign list.** Upload an XLSX, XLS or CSV, or paste a Google Sheets link. The sheet must be shared as "Anyone with the link can view", because MatchLink 2 downloads it on the server and no CORS proxy is needed. A tab named `List` is picked first. The campaign name comes from the file name, with a leading `List ` removed, and can be edited.
2. **Map the columns.** Fourteen report columns are matched by exact name, then by alias, then (in dirty mode) by fuzzy match: `CONTACT ID`, `Result Code`, `Country`, `Region`, `Phone`, `Phone 2`, `LinkedIn URL`, `Company Name`, `First Name`, `Last Name`, `Full Name`, `Email`, `Addl Email`, `Job Title`. Only `Result Code` is required, and any mapping can be changed.
3. **Dirty data mode** (on by default):
   - Skips banner rows above the header and drops empty rows.
   - Removes duplicates, first by `CONTACT ID`, then by email.
   - Collapses extra spaces in result codes, strips phone extensions, lowercases emails, and fixes ALL-CAPS or all-lowercase names.
   - Shows a cleaning report of everything it changed.
4. **Classify the result codes.** You can change the category of any code.

   | Category | Default codes |
   |---|---|
   | Do Not Call | `Do Not Call` |
   | Invalid | `No Such Person`, `Refused (block by gatekeeper)`, `Resigned, no replacement`, `Wrong Number` |
   | Unreachable | `Unreachable`, `Call Back 3` to `Call Back 22` |
   | Cleansed (active) | everything else, including blank codes |

5. **Download** `End of Campaign Report - <campaign>.xlsx`:
   - **SUMMARY**: yellow pivot sections per category, each with Result Code, Count and Grand Total.
   - **DO NOT CALL** (red), **UNREACHABLE** (purple), **INVALID** (amber). Each has a title row, headers, filters and frozen panes. A tab is skipped when it has no records.
   - Optional: **CLEANSED** (blue), **ALL RECORDS** (grey, adds an `EOC Category` column) and **CLEANED SOURCE** (green, dirty mode only).

Easter egg: when you open the EOC Break tab, and again when the report downloads, it's smoke-break time. A lit cigarette slides into the corner and smoke curls up the screen for a few seconds.

Try it with `samples/List FRVNT Wave 1 (demo).xlsx`. It is a messy, fictional 49-row list with a banner, a duplicate, odd spacing and mixed casing.

---

## AI Checklists & Gems

The five checklists the team runs today, and where each one lives in MatchLink 2. The checks are rule-based: no LinkedIn login or scraping, and no test emails are sent.

| Checklist | In MatchLink 2 |
|---|---|
| **Contact Verification** (.md) | Formatter option **Check emails & LinkedIn**. Adds `Email Check` and `LinkedIn Check` columns (OK / Check / Invalid) and a review flag that says why. Email: format, personal domain (gmail…), role mailbox (info@, sales@…), email domain vs company domain or name, contact name vs email. Optional DNS lookup confirms the domain has a mail server; a timeout counts as unknown, not bad. LinkedIn: must be a `/in/` profile (company pages are Invalid), and the name should appear in the URL. |
| **Master List Cleanup** (.md) | **Auto-Unzip** tab (below). It removes duplicates and screens DNCs in the standard Master List format, and works on one master list on its own. |
| **Job Title Screener** (Gemini Gem) | Formatter option **Screen job titles**. Adds a `Title Screen` column: `Target (approved title)` for an exact match on the approved list (the VLOOKUP list), `Target (assistant/deputy of approved title)` for `Assistant X` / `Deputy X` when `X` is approved (the Gem's Deputy/Assistant rule; `Assistant to the CEO` is a support role and is not counted), `Not target (excluded: …)` for an excluded keyword (whole words: `intern` does not match `Internal`), `Target (keyword: …)`, or `Review`. The default excluded keywords are intern, student and retired. Edit the lists under **Title lists**; they are saved locally. **Job titles are never changed.** |
| **Company Revenue Finder** | `Turnover (Std)`: the 5 fixed tiers ($250M–$100B+). Blanks can be researched online. |
| **Company Size Finder** | `Employee Size (Std)`: the 8 bands. Every researched value carries its source link. |

### Gem Prompts (copy & paste)

The **Gem Prompts** tab holds the team prompts from *GAB's GEM MASTERLIST* (**Job Screener**, **Annual Revenue Estimator**, **Employee Size Estimator**), **G9 Transcription Pro** (second in the list) and **Domain Expansion - Unlimited Domain**, which finds the company domain from a company name or an email, one per line. It also has **Network Enhancer**, a Claude Code command for slow or dropping connections: it measures layer by layer (Wi-Fi/NIC, gateway, ISP, MTU, DNS, TCP) and stops for your approval before changing any setting. Save `network_enhancer.md` in `.claude/commands/` and run it as `/network_enhancer`. **G9 Transcription Pro** turns a meeting transcript, audio or video into a clean-read transcript, then adds a G9 Outsourcing summary, an action-item table and recommendations; its card has a **Transcrisper** button (opens https://transcrisper.com/): run the recording through Transcrisper first, then attach both the transcript and the video recording alongside the prompt. Each one has a **Copy** button and a **.md** download, and **Download all (.md)** saves them in one file. For the Revenue Estimator you can paste your companies/domains first; they go where the prompt says `[Insert Your List of Companies/Domains Here]`. The prompts live in [`matchlink/data/gems/`](matchlink/data/gems/); edit a file there to update a prompt. The revenue brackets and employee ranges in the prompts match `Turnover (Std)` and `Employee Size (Std)` exactly (a test checks this).

**Favorites:** tick the ☆ on a card and that Gem moves to the top (★). Untick it to put it back in its usual place. Favorites are kept in your browser, so each person has their own, and they stay after a reload.

Easter egg: copy or download the Domain Expansion prompt, or click its title, and a domain opens with the clip in `static/sfx/domain_expansion.mp3`. The domain closes when the clip ends, or on click or Esc. Without that file it falls back to a sound made in the browser.

---

## Fervent Lot Cleaner (dialer-ready contact lots)

From [contact-lot-cleaner](https://github.com/jgmchavez-22/contact-lot-cleaner), with the same rules as its web app. Load a contact lot (Excel or CSV), type the target countries or tick regions, paste the excluded job titles (or load a `.txt`), then **Clean & Preview**:

1. **Upload / Result Code.** `Upload` = `Yes`; `Result Code` = `New`, `DNC - Not Target Job Title`, `Number outside specified country` or `No Number`.
2. **Names.** `Full Name` is split into `First Name` / `Last Name` (or built from them).
3. **Phones.** Every number is checked with libphonenumber and written as digits with the country code. Up to 3 numbers in the target countries are kept (`Phone`, `Phone 2`, `Phone3`). If a contact's only number is outside the targets, it is kept, the contact is tagged, and Country / Region come from that number.
4. **Region** from the country (SEA, ANZ, NA, UKI, DACH, BAN, FSE, MEA, …).
5. **Job titles** matching an excluded word or phrase (whole words only, so "intern" does not match "International") are tagged DNC.
6. **Sort** by Phone, Phone 2, Phone3, Company Name, Country, with No Number rows last, and **dialer column order**. Other columns are kept on the right.

**Deleted Phone Numbers** lists every number left out, with the reason (outside target country, invalid, duplicate, over the 3-phone limit, digits lost in the source file). Search or filter it, and **Restore** a number (or **Restore All Visible**) to put it back in the contact's next free phone slot. If all 3 are full it takes `Phone3`, and the number it replaces is listed as *Swapped out by restore*. The preview and the download update right away. **Download cleaned .xlsx** saves `<file>_cleaned.xlsx`.

Everything runs in your browser: the lot is never sent to the server. The two libraries it uses are in `static/vendor/` (see its README) and load the first time the tab opens.

---

## Auto-Unzip (raw files → one Master List)

Point it at the raw-file folders (or upload the zips). Zips are read in memory: nothing is extracted to disk. Three steps, each with its own gate:

| Step | What happens | Gate |
|---|---|---|
| **01 Scan & Check Files** | Every zip in every folder (searched recursively) is opened and each CSV/Excel file is checked: header row found, columns mapped to the Master List, missing key columns, blank rows, date range, contact count. Files whose content is identical to another file are skipped. Corrupt zips and files without a header row are listed as errors and left out. Download the audit as Excel. | Read-only: nothing is written |
| **02 Auto-Unzip & Clean** | Full run in memory: junk blanked, emails lowercased, countries named consistently, company names standardized (`PTE. LTD.` → `PTE LTD`), phones checked per country and written in dialer format, only the latest record kept per Contact ID (by call date), duplicates merged across files (email, LinkedIn, Contact ID, name + company, or phone when the names agree), contacts with no phone or no name/email dropped, DNCs screened (DNC list by email or by phone in any format, plus `DNC List?` = Yes and result code `Do Not Call` in the source), and Region filled from Country using the G9 masterlists. Shows the counts and a preview. | Dry run: nothing is written |
| **03 Merge & Feed Part B** | Same run, written to a new folder `MatchLink_MasterList_<date_time>` in the output folder: `master_list.csv`, `dnc_contacts.csv`, `run_report.xlsx`, `manifest.json` (inputs, file checksums, options, counts) and optionally `master_list.xlsx`. Earlier runs are never overwritten. | Production: only after a finished dry run on the **same files and options**. If any file was added, removed or changed, or an option changed, run the dry run again. |

Easter egg: opening the Auto-Unzip tab, and every run (scan, dry run, production), starts with a zip sound and a zipper pulled open across the screen (`static/sfx/zipper.mp3`).

**Raw File_2026 on Google Drive.** The 60 zips sit in three folders: `Incall - Jan to May 2026 Campaigns`, `SAP Raw` and `All Other Campaigns`. Download the folders (or sync them with Google Drive for desktop) and list the three folder paths, or upload the zips on the page.

**Storage.** Set the output folder to the Synology share (e.g. `\\NAS\PartB\masterlist`) or to a Google Drive / GCS sync folder. Blank means `./output`.

**Safety.** Folder paths on the server can only be used from the computer running MatchLink 2. Anyone else has to upload the files. Set `MATCHLINK_ALLOW_LOCAL_PATHS=1` to allow paths from other machines on a trusted network.

**Dates.** Incall exports are read as month-first (`4/1/2026` = 1 April). Tick **Dates are day-first** if a file uses `31/12/2026`.

**Performance.** A synthetic run of 60 zips in 3 folders with 500,000 rows: Scan & Check about 7 s, dry run about 80 s on a desktop (500,000 rows in, 288,510 Master List rows out). Production adds the time to write the CSV files. The Excel copy is off by default because writing 500k rows to Excel is slow; CSV opens in Excel.

---

## Run it

**Windows:** double-click `run.bat`. It installs missing packages and opens http://localhost:8002.

**Manual:**
```bash
pip install -r requirements.txt
uvicorn main:app --port 8002
```

**Docker:** `docker compose up --build`, then open http://localhost:8002.

### Portable exe (no Python needed)

`MatchLink2.exe` is one file you can copy to any Windows PC (a USB stick, a shared drive) and double-click. A window opens with the address and your browser opens MatchLink 2; close the window to stop it. It runs only on that computer (127.0.0.1), on port 8002 or the next free port. Settings (`matchlink_config.json`), the research cache and the Auto-Unzip `output` folder are kept next to the exe, so keep it in a folder you can write to. The first start takes a few seconds while it unpacks. The fonts and icons load from the internet; offline, the page still works with plain fonts.

To build it, double-click `build_exe.bat` (or run `python -m PyInstaller matchlink2.spec --noconfirm`). The exe lands in `dist\MatchLink2.exe`. Windows SmartScreen may warn the first time because the exe is not signed: choose **More info → Run anyway**.

### G9 look

The page uses the G9 Outsourcing colors (red `#e8182f`, orange `#f26b3a`, yellow `#fbbf3c`, from the G9 logo and slides) and shows the G9 logo in the header, the browser tab and the exe icon. The colors are CSS variables at the top of `static/style.css`; the logo files are in `static/img/` (`g9-logo.png` is the original, `g9-logo-reversed.png` has white lettering for the dark page). In the header, the G9 logo links to [g9outsourcing.com](https://g9outsourcing.com/) and the **MatchLink 2** wordmark links to this repo; both open in a new tab.

Try it with `samples/demo_lot_matchlink2.xlsx`. It is the G9 sample demo lot plus Employees, Annual Revenue and Industry columns and two extra test rows: a re-spelled company and a typo'd company. Its companies are fictional, so online research finds nothing for them; try research on a few real company names.

For a full demo of every tab, use [`samples/demo/`](samples/demo/) and its [demo guide](samples/demo/DEMO_GUIDE.md). It includes a 22-row formatter lot that exercises each AI Checklist, the Job Title Screener lists, a UK lot for the Fervent Lot Cleaner, and a raw Incall drop for Auto-Unzip (three folders of zips, a duplicate zip, a corrupt zip and a DNC list). All of it is fictional, and `make_demo_data.py` rebuilds it.

The UI has six tabs:
- **All-in-One Formatter** (default), with the AI Checklists options
- **Classic Templater**: the original Match-Link output, unchanged
- **EOC Break**: the End of Campaign report (see above)
- **Auto-Unzip**: raw zips → one clean Master List (see above)
- **Fervent Lot Cleaner**: dialer-ready contact lots with the Deleted Phone Numbers review (see above)
- **Gem Prompts**: copy or download the team prompts, star your favorites (see above)

### API

| Endpoint | Purpose |
|---|---|
| `POST /api/analyze` | Headers, row count, auto-detected columns |
| `POST /api/format` | The all-in-one formatter. Form fields: `company_col` (required), `country_col`, `employee_col`, `turnover_col`, `industry_col`, `company_id_col`, `research` (true/false), `research_providers` (`wikidata`, `claude` or `wikidata,claude`), `research_limit`, `use_database`, `save_to_database`, `export_format` (`excel`/`csv`), `deduplicate`, `clean_contacts`, `flag_contact_dupes`, `flag_dnc`, `fuzzy_threshold` (0–100, 0 = off), `auto_merge_fuzzy`, `id_prefix`, `revenue_unit` (`units`/`thousands`/`millions`), `uppercase_names`, `mask_log`, `verify_contacts`, `verify_mx`, `screen_titles`, optional `registry_file` |
| `GET /api/gems` | Gem Prompts: id, title, text of each prompt |
| `GET /api/gems/{id}.md`, `GET /api/gems/all.md` | Download one prompt (optional `items`, one per line, fills the company list) or all of them as Markdown |
| `GET /api/title-lists`, `POST /api/title-lists` | Job Title Screener lists. Form fields `approved`, `excluded`, `target_keywords`, one entry per line |
| `POST /api/raw/upload` | Auto-Unzip: save uploaded zips/CSVs to a new server folder; returns its `path` |
| `POST /api/raw/jobs` | Auto-Unzip: start a job. Form fields: `step` (`scan`/`dry_run`/`production`), `raw`, `master`, `dnc` (paths, one per line), `output_dir`, `dry_run_job` (required for production), `dayfirst`, `keep_latest`, `standardize_companies`, `validate_phones`, `drop_unusable`, `dnc_action` (`flag`/`remove`), `excel_copy` |
| `GET /api/raw/jobs/{id}` | Job status, progress and result |
| `GET /api/raw/jobs/{id}/file/{key}` | `report` (audit/run report), `master_list`, `dnc_contacts`, `master_list_xlsx`, `manifest` |
| `GET /api/download/{id}` | Download a result (single use, 30-minute TTL) |
| `POST /api/parse-headers`, `POST /api/template` | Original Match-Link endpoints, unchanged |
| `GET /api/database`, `POST /api/database` | Database connection status; connect (form `url`, `token`) or disconnect (empty `url`) |
| `POST /api/eoc/analyze` | EOC Break: load a list (`file`, or `sheet_url`, or an earlier `source_id`) with optional `sheet`, `dirty`, `mapping` (JSON) and `overrides` (JSON, code → `Cleansed`/`DNC`/`Unreachable`/`Invalid`). Returns sheets, mapping, result-code counts with categories, the cleaning report and stats |
| `POST /api/eoc/report` | EOC Break: build the workbook. Form fields: `source_id`, `sheet`, `dirty`, `mapping`, `overrides`, `campaign`, `export_cleansed`, `export_all`, `export_cleaned_source`. Download it with `/api/download/{id}` |
| `GET /api/health` | Status, version, and whether Claude research credentials were found |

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
pytest --cov=. --cov-report=term-missing   # 251 tests: 30 original + 221 new (no network needed)
ruff check . && ruff format --check .
```

The Fervent Lot Cleaner engine runs in the browser, so its rules are checked with Node (`node tests/js/fervent_engine.test.js`); pytest runs that file when Node is installed and skips it otherwise.

**Performance:** a synthetic 100,000-row lot runs through the pipeline in about 21 seconds on a desktop.
- Near-match detection is skipped above 50,000 unique companies. The Summary says when this happens.
- Exact-key Company IDs are always assigned.

---

## Open items `[INPUT NEEDED]`

- **Company ID format.** Doc 03 confirms a `COMPANY ID` field in the raw Incall exports but does not document its format. MatchLink 2 defaults to `CMP_0000001`, mirroring the documented RECORD ID pattern `<PREFIX>_<7-digit>`. Set the prefix in the UI once the real format is confirmed.
- **Revenue under $250M.** The locked revenue brackets start at $250M, so smaller companies are flagged and get no bracket. Decide whether Part B needs a lower bracket.
- **Non-USD turnover.** It is flagged, not converted. If the team wants automatic conversion, an approved rate source and date are needed.
- **Industry list.** The docs don't fix a list, so MatchLink 2 uses ZoomInfo's 23 top-level industries. Confirm this, or supply the team's list and it can be swapped in [`matchlink/industry.py`](matchlink/industry.py).
- **Austria and Luxembourg regions.** The G9 masterlists file Austria under both BAN and DACH, and Luxembourg under more than one region. Auto-Unzip keeps whatever the row already says; for blank rows it uses the label seen most often. Confirm the right region for each.
- **Approved job titles.** The Job Title Screener starts with no approved titles and the lot-cleaner exclusions minus `assistant` (intern, student, retired), following the Gem's Deputy/Assistant rule. Paste the team's exact-title list from the Gem's Google Doc under **Title lists**.
- **Direct upload to GCS.** Auto-Unzip writes to a folder. Writing straight to a GCS bucket would need a bucket name and a service account; until then, point it at a synced folder.
- **Paid research.** Claude web search costs money per company looked up (search fees plus tokens). Agree a budget before turning it on for large lots.

---

## Project structure

```
matchlink-2/
├── main.py                 # FastAPI app: original + MatchLink 2 endpoints
├── matchlink/
│   ├── names.py            # original suffix/cleaning functions + display standardization + company key
│   ├── ids.py              # Company ID registry, minting, near-match detection
│   ├── bands.py            # locked employee-size and turnover brackets
│   ├── industry.py         # standard industry list + keyword mapping
│   ├── research.py         # online lookup for blanks (Wikidata, Claude web search)
│   ├── sheetdb.py          # Google Sheets company database (read, merge, save)
│   ├── eoc.py              # EOC Break: list parsing, cleaning, classification, report workbook
│   ├── rawfeed.py          # Auto-Unzip: scan, clean, keep latest, merge, DNC screen, outputs
│   ├── checklists.py       # Contact Verification + Job Title Screener
│   ├── gems.py             # Gem Prompts (copy / .md download)
│   ├── data/               # countries, G9 country → region table, result-code priorities, gems/*.md prompts
│   ├── hygiene.py          # junk, phone, email, LinkedIn, DNC, column detection
│   └── pipeline.py         # the all-in-one formatter
├── apps_script/MatchLinkDB.gs  # paste into the database sheet's Apps Script
├── static/                 # web UI (index.html, app.js, eoc.js, rawfeed.js, fervent.js + fervent_engine.js, domain_expansion.js, style.css, img/ G9 logo, vendor/)
├── tests/
│   ├── test_templater.py   # original Match-Link suite (unchanged)
│   ├── test_matchlink2.py  # MatchLink 2 suite
│   ├── test_research.py    # industry + research suite (stubbed, offline)
│   ├── test_database.py    # company database suite (stubbed, offline)
│   ├── test_eoc.py         # EOC Break suite
│   ├── test_rawfeed.py     # Auto-Unzip suite (synthetic zips, gates, API)
│   ├── test_checklists.py  # AI Checklists suite
│   ├── test_gems.py        # Gem Prompts suite
│   ├── test_portable.py    # G9 look + portable exe launcher
│   ├── test_fervent.py     # Fervent Lot Cleaner + Gem favorites (runs js/fervent_engine.test.js with Node)
│   └── js/                 # Node checks for the browser-side engine
├── samples/                # demo_lot_matchlink2.xlsx, List FRVNT Wave 1 (demo).xlsx
│   └── demo/               # DEMO_GUIDE.md + fictional demo files for every tab (make_demo_data.py rebuilds them)
├── portable.py / matchlink2.spec / build_exe.bat / g9.ico  # portable MatchLink2.exe
└── run.bat / run.sh / Dockerfile / docker-compose.yml
```

---

## Author & Attribution

Developed by **Jan Gabriel Chavez** ([@jgmchavez-22](https://github.com/jgmchavez-22)), Database Management & Workflow Automation Specialist. MatchLink 2 extends the original Match-Link (MIT License) and includes EOC-Break-FRVNT (EOC Buff). The page footer links to the GitHub profile.
