# MatchLink 2 demo guide

A click-by-click demo of every tab, using the files in this folder. It takes about 15 minutes.

**All data here is fictional.** Every company, person, email and phone number is made up:

- Emails use the reserved `.example` domain, so they can never reach a real mailbox.
- UK numbers use Ofcom's drama ranges (`020 7946 0xxx`, `0161 / 0113 / 0117 496 0xxx`).
- US numbers use `555-01xx`, and Australian mobiles use the `0491 570 xxx` fictional range.
- Other numbers are invented. Don't dial them.

To rebuild the files, run this from the repo root: `python samples/demo/make_demo_data.py`. Each demo row has a **Demo note** column that says what it tests.

| File | Tab |
|---|---|
| `formatter_checklists_demo.xlsx` (22 rows) | All-in-One Formatter + AI Checklists |
| `title_lists/approved_titles.txt`, `excluded_titles.txt`, `target_keywords.txt` | Job Title Screener lists, and the Lot Cleaner exclusions |
| `lot_cleaner_demo_uk.xlsx` (18 rows) | Fervent Lot Cleaner |
| `auto_unzip/` (3 folders, 5 zips, `dnc_list.csv`) | Auto-Unzip |
| `../List FRVNT Wave 1 (demo).xlsx` | EOC Break |
| `../demo_lot_matchlink2.xlsx` | All-in-One Formatter (short version) |

Start the app with `MatchLink2.exe`, or with `run.bat`. The header has two links: the **G9 logo** opens g9outsourcing.com and the **MatchLink 2** wordmark opens the GitHub repo.

---

## 1. All-in-One Formatter + AI Checklists (about 4 min)

1. Open the **All-in-One Formatter** tab and upload `formatter_checklists_demo.xlsx`.
2. Under **AI Checklists & Gems**:
   - Keep **Check emails & LinkedIn** ticked.
   - Tick **Sort titles into Target / Not target / Review**.
   - Open **Title lists** and paste each file from `title_lists/` into its box (approved titles, excluded keywords, target keywords). Click **Save lists**.
3. Leave online research off (the companies are fictional, so research finds nothing), then click **Format Lot**.
4. Point out:
   - **Company IDs**: "Harbourline Freight Pte. Ltd." and "HARBOURLINE FREIGHT PTE LTD" share one ID. The typo "Harbourline Frieght" gets its own ID and a *Possible match* flag, because a near match is flagged, never merged. "Tidewater Logistics Corp." and "Corporation" share an ID.
   - **Email Check**:
     - *Check* for a gmail address, for a role mailbox (`info@`), for someone else's mailbox (`j.smith@` on Henry Cheung), and for a domain that doesn't match the company.
     - *Invalid* for a malformed address.
   - **LinkedIn Check**: *Invalid* for a company page in place of a person. `linkedin.com/in/...?trk=public` is tidied.
   - **Title Screen**:
     - *Target*: approved titles, keyword hits (`data`, `cloud`), and "Deputy CIO" (the deputy of an approved title).
     - *Not target*: intern, receptionist, assistant, student, retired.
     - *Review*: Procurement Lead, Network Engineer.
     - "Head of International Sales" is **not** excluded, because "intern" only matches as a whole word.
   - **Job titles are never changed.**
   - **DNC Flag** on the two rows whose `Status_Note` says DNC / Do not call.
   - **Duplicate Of** on Paolo Reyes's second row.
   - **Size and turnover**: "51 - 200 employees" and "12K" are banded. Non-USD turnover (MYR, PHP, AUD, INR) is flagged to convert first. A phone written as `9.18041E+11` is flagged as digits lost.
5. Download the workbook and show the Review Flags column and the edit log.

## 2. Fervent Lot Cleaner (about 3 min)

1. Open the **Fervent Lot Cleaner** tab and load `lot_cleaner_demo_uk.xlsx`.
2. Set the target country to **United Kingdom**.
3. Click **Load .txt file…** and pick `title_lists/excluded_titles.txt`.
4. Click **Clean & Preview**. Expected results:

   | Result code | Rows |
   |---|---|
   | New | 10 |
   | DNC - Not Target Job Title | 4 (intern, trainee, assistant, retired) |
   | Number outside specified country | 2 |
   | No Number | 2 |

   - Ethan Brooks is a US contact.
   - Ava Mitchell is listed as UK but has only an Australian number, so her Country switches to Australia.
   - Sophie Turner has no number. Charlotte Hughes's only number was `4.47701E+11`.
5. Point out:
   - Numbers are written in dialer format with the country code (`442079460101`).
   - "No +44" and "+44 (0)" numbers are read correctly.
   - Two numbers in one cell (`/` or `;`) are split.
   - "Head of International Partnerships" stays *New*.
6. Open **Deleted Phone Numbers**. It lists 5 numbers:

   | Contact | Reason |
   |---|---|
   | Isla Murray | Duplicate number |
   | George Evans | Exceeds 3-phone limit (his fourth number) |
   | Charlotte Hughes | Digits lost in source file |
   | Lucas Green | Outside target country (a US number) |
   | Mia Cooper | Invalid number (`12345`) |

   **Restore** George Evans's number: it swaps into `Phone3`, and the number it replaces is listed as *Swapped out by restore*.
7. Click **Download cleaned .xlsx**.

The lot is cleaned in the browser; the file is never sent to the server.

## 3. Auto-Unzip (about 4 min)

1. Open the **Auto-Unzip** tab.
2. In **Raw file folders**, enter the three folders, one per line (use the full path on your PC):
   ```
   ...\samples\demo\auto_unzip\Incall - Jan to Mar 2026
   ...\samples\demo\auto_unzip\Incall - Apr to May 2026
   ...\samples\demo\auto_unzip\SAP Raw
   ```
   Or use **or upload zips / CSVs** and pick the 5 zips.
3. Under **DNC list(s)**, enter or upload `auto_unzip\dnc_list.csv`.
4. Click **Run scan** (01 Scan & Check, read-only). Expected:
   - 5 zips.
   - `corrupted_download.zip` is an *Error* (corrupt zip).
   - `copy_of_incall_jan_mar_2026.zip` is *Skipped* (same content as the Jan–Mar export).
   - `readme.txt` is *Skipped*.
   - The Jan–Mar CSV shows a *Warning* for 2 blank rows.
   - 22 contact rows are read and the DNC list has 3 rows.
   - Download the audit as Excel.
5. Click **Run dry run** (02 Auto-Unzip & Clean, nothing written). Expected: **16 Master List rows** from 22 raw rows.

   | Step | Count | Contacts |
   |---|---|---|
   | Older records dropped (latest call date wins) | 3 | Grace Ong keeps *Lead - Hot* from April over January's *Busy now* |
   | Duplicates merged | 1 | Kelvin Teo has two Contact IDs with the same email |
   | Contacts with no phone dropped | 2 | |
   | DNC by email | 1 | Daniel Lee |
   | DNC by phone | 1 | Nurul Aziz; the DNC list writes the number as `0060321008001` |

   - Company names are standardized ("Pte. Ltd." → "PTE LTD"), phones are in dialer format, and Region is filled (SEA, East Asia, ANZ, South Asia, NA).
6. Optional: click **Run production** (03 Merge & Feed Part B). It writes `MatchLink_MasterList_<date_time>` with `master_list.csv`, `dnc_contacts.csv`, `run_report.xlsx` and `manifest.json` to the output folder. Change any file or option and it asks for a new dry run first.

## 4. EOC Break (about 2 min)

1. Open the **EOC Break** tab and upload `samples/List FRVNT Wave 1 (demo).xlsx`. It has a banner row, a duplicate, odd spacing and mixed casing.
2. Map the result-code column, check the categories, enter a campaign name and generate the report.
3. Show the yellow SUMMARY pivots and the DO NOT CALL / UNREACHABLE / INVALID tabs. Enjoy the smoke break.

## 5. Gem Prompts (about 1 min)

1. Open **Gem Prompts** and star a favorite.
2. Paste a few company names into the Revenue Estimator and click **Copy**. Or show **Download all (.md)**.

No data is needed for this tab.
