/**
 * MatchLink 2 company database: Google Apps Script web app.
 *
 * Setup (once, by the sheet owner):
 *   1. Open the database Google Sheet > Extensions > Apps Script.
 *   2. Replace the editor contents with this file and set TOKEN below to a
 *      long random value (the same value goes into MatchLink 2).
 *   3. Deploy > New deployment > type "Web app".
 *        Execute as: Me    Who has access: Anyone
 *      Authorize when asked, then copy the web-app URL (ends in /exec).
 *   4. In MatchLink 2 > Company Database, paste the URL and the token.
 *
 * Only requests carrying the token can read or write. Rows are keyed by
 * Company ID: an existing ID's row is replaced, a new ID is appended.
 */

const TOKEN = 'CHANGE_ME';
const SHEET_NAME = 'Companies';

function sheet_(columns) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(SHEET_NAME);
  if (!sh) {
    const first = ss.getSheets()[0];
    if (first && first.getLastRow() === 0 && first.getLastColumn() === 0) {
      first.setName(SHEET_NAME);
      sh = first;
    } else {
      sh = ss.insertSheet(SHEET_NAME);
    }
  }
  if (columns && columns.length) {
    const lastCol = sh.getLastColumn();
    const header = lastCol ? sh.getRange(1, 1, 1, lastCol).getValues()[0] : [];
    const missing = columns.filter((c) => header.indexOf(c) === -1);
    if (missing.length) {
      sh.getRange(1, header.length + 1, 1, missing.length).setValues([missing]);
      sh.setFrozenRows(1);
    }
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function authorized_(token) {
  return TOKEN !== 'CHANGE_ME' && token === TOKEN;
}

function doGet(e) {
  if (!authorized_(e.parameter.token)) return json_({ ok: false, error: 'bad token' });
  const sh = sheet_(null);
  const values = sh.getDataRange().getDisplayValues();
  if (values.length < 1 || values[0].join('') === '') return json_({ ok: true, rows: [] });
  const header = values[0];
  const rows = values.slice(1)
    .filter((r) => r.join('') !== '')
    .map((r) => {
      const o = {};
      header.forEach((h, i) => { if (h) o[h] = r[i]; });
      return o;
    });
  return json_({ ok: true, rows: rows });
}

function doPost(e) {
  let body;
  try {
    body = JSON.parse(e.postData.contents);
  } catch (err) {
    return json_({ ok: false, error: 'bad JSON' });
  }
  if (!authorized_(body.token)) return json_({ ok: false, error: 'bad token' });
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    const sh = sheet_(body.columns || []);
    const header = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0];
    const idCol = header.indexOf('Company ID');
    if (idCol === -1) return json_({ ok: false, error: 'no Company ID column' });
    const last = sh.getLastRow();
    const ids = last > 1
      ? sh.getRange(2, idCol + 1, last - 1, 1).getDisplayValues().map((r) => String(r[0]).trim())
      : [];
    const where = {};
    ids.forEach((id, i) => { if (id) where[id] = i + 2; });
    let added = 0;
    let updated = 0;
    const toAppend = [];
    (body.rows || []).forEach((row) => {
      const id = String(row['Company ID'] || '').trim();
      if (!id) return;
      const line = header.map((h) => {
        const v = row[h] === undefined || row[h] === null ? '' : row[h];
        // Store text that looks like a formula as plain text.
        return typeof v === 'string' && /^[=+\-@]/.test(v) ? "'" + v : v;
      });
      if (where[id]) {
        sh.getRange(where[id], 1, 1, header.length).setValues([line]);
        updated++;
      } else {
        toAppend.push(line);
        added++;
      }
    });
    if (toAppend.length) {
      sh.getRange(sh.getLastRow() + 1, 1, toAppend.length, header.length).setValues(toAppend);
    }
    return json_({ ok: true, added: added, updated: updated });
  } finally {
    lock.releaseLock();
  }
}
