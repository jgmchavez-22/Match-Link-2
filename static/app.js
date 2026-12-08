// MatchLink 2 — All-in-One Formatter UI

const $ = (id) => document.getElementById(id);

const el = {
    inputSection: $('step-input'),
    loadingSection: $('step-loading'),
    resultsSection: $('step-results'),
    modeFormat: $('mode-format'),
    modeClassic: $('mode-classic'),
    modeEoc: $('mode-eoc'),
    modeRaw: $('mode-raw'),
    modeGems: $('mode-gems'),
    modeFervent: $('mode-fervent'),
    ferventPanel: $('fervent-panel'),
    gemsPanel: $('gems-panel'),
    rawPanel: $('raw-panel'),
    chkVerify: $('chk-verify'),
    chkVerifyMx: $('chk-verify-mx'),
    chkTitles: $('chk-titles'),
    mlPanel: $('ml-panel'),
    eocPanel: $('eoc-panel'),
    modeDesc: $('mode-desc'),
    toggleFile: $('toggle-file'),
    toggleText: $('toggle-text'),
    zoneFile: $('zone-file'),
    zoneText: $('zone-text'),
    inputFile: $('input-file-element'),
    infoFile: $('info-file'),
    txtArea: $('txt-area'),
    configBox: $('config-box'),
    rowsInfo: $('rows-info'),
    detectInfo: $('detect-info'),
    selCompany: $('select-company-col'),
    selCountry: $('select-country-col'),
    selEmployee: $('select-employee-col'),
    selTurnover: $('select-turnover-col'),
    selIndustry: $('select-industry-col'),
    dbStatus: $('db-status'),
    chkDbUse: $('chk-db-use'),
    chkDbSave: $('chk-db-save'),
    inputDbUrl: $('input-db-url'),
    inputDbToken: $('input-db-token'),
    btnDbConnect: $('btn-db-connect'),
    dbSettings: $('db-settings'),
    chkResearch: $('chk-research'),
    researchOpts: $('research-opts'),
    chkSrcWikidata: $('chk-src-wikidata'),
    chkSrcClaude: $('chk-src-claude'),
    claudeStatus: $('claude-status'),
    inputResearchLimit: $('input-research-limit'),
    researchLimitVal: $('research-limit-val'),
    selId: $('select-id-col'),
    selRevenueUnit: $('select-revenue-unit'),
    chkDedup: $('chk-dedup'),
    chkClean: $('chk-clean'),
    chkDupes: $('chk-dupes'),
    chkDnc: $('chk-dnc'),
    chkUpper: $('chk-upper'),
    chkMask: $('chk-mask'),
    chkMerge: $('chk-merge'),
    inputPrefix: $('input-prefix'),
    idExample: $('id-example'),
    inputFuzzy: $('input-fuzzy'),
    fuzzyVal: $('fuzzy-val'),
    inputRegistry: $('input-registry'),
    csvLabel: $('csv-label'),
    btnGenerate: $('btn-generate'),
    btnGenerateLabel: $('btn-generate-label'),
    btnRestart: $('btn-restart'),
    btnDownload: $('btn-download'),
    resultsTitle: $('results-title'),
    resultsDesc: $('results-desc'),
    metricsGrid: $('metrics-grid'),
    previewWrap: $('preview-wrap'),
    previewTable: $('preview-table'),
};

const state = {
    mode: 'format', // 'format' | 'classic' | 'eoc'
    inputMode: 'file', // 'file' | 'text'
    file: null,
    headers: [],
    downloadId: null,
};

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

document.addEventListener('DOMContentLoaded', () => {
    setupDragAndDrop();
    setupListeners();
    applyMode();
});

// ---------------------------------------------------------------- modes --

function applyMode() {
    const fmt = state.mode === 'format';
    const isEoc = state.mode === 'eoc';
    const isRaw = state.mode === 'raw';
    const isGems = state.mode === 'gems';
    const isFv = state.mode === 'fervent';
    el.modeFervent.classList.toggle('active', isFv);
    el.ferventPanel.classList.toggle('hidden', !isFv);
    el.modeGems.classList.toggle('active', isGems);
    el.gemsPanel.classList.toggle('hidden', !isGems);
    el.modeRaw.classList.toggle('active', isRaw);
    el.rawPanel.classList.toggle('hidden', !isRaw);
    el.modeFormat.classList.toggle('active', fmt);
    el.modeClassic.classList.toggle('active', state.mode === 'classic');
    el.modeEoc.classList.toggle('active', isEoc);
    el.mlPanel.classList.toggle('hidden', isEoc || isRaw || isGems || isFv);
    if (isFv) {
        el.eocPanel.classList.add('hidden');
        el.rawPanel.classList.add('hidden');
        el.modeDesc.textContent = 'Fervent Lot Cleaner: turn a contact lot into a dialer-ready sheet. Pick the target countries or regions, paste excluded titles, then clean. Every removed phone number is listed with its reason and can be restored before you download. Runs in your browser; the lot never leaves your computer.';
        return;
    }
    if (isGems) {
        el.eocPanel.classList.add('hidden');
        el.rawPanel.classList.add('hidden');
        el.modeDesc.textContent = 'Gem Prompts: the team prompts from GAB\'s GEM MASTERLIST. Copy one into Gemini, ChatGPT or Claude, or download it as a .md file. Paste your company list first and it is put in the right place.';
        return;
    }
    if (isRaw) {
        el.eocPanel.classList.add('hidden');
        el.modeDesc.textContent = 'Auto-Unzip: point at the raw-file folders (or upload zips). 01 audits every zip read-only, 02 unzips, cleans, keeps the latest records, merges duplicates and screens DNCs as a dry run, and 03 writes one clean Master List to your storage folder (Synology or a GCP sync folder).';
        return;
    }
    el.eocPanel.classList.toggle('hidden', !isEoc);
    if (isEoc) {
        el.modeDesc.textContent = 'EOC Break: load the finished campaign list (file or Google Sheet). Result codes are sorted into Cleansed, Do Not Call, Unreachable and Invalid, you can reclassify any code, and you get the End of Campaign Report workbook with a SUMMARY and one tab per category.';
        return;
    }
    document.querySelectorAll('.format-only').forEach((n) => n.classList.toggle('hidden', !fmt));
    el.modeDesc.textContent = fmt
        ? 'Upload a lot (CSV/Excel) or paste company names. MatchLink 2 standardizes names, assigns Company IDs, bands employee size and turnover to the locked brackets, standardizes industry, can look up blanks online, cleans contacts, and flags anything unclear for human review.'
        : 'Original Match-Link templater: appends Cleaned Name (exact match, no spaces/chars) and Left 25 / 15 / 10 formula columns. Output is identical to Match-Link v1.';
    el.btnGenerateLabel.textContent = fmt ? 'Format Lot' : 'Generate Template';
    el.csvLabel.textContent = fmt ? 'CSV bundle (.zip)' : 'CSV Dataset (.csv)';
}

// ----------------------------------------------------------- file input --

function setupDragAndDrop() {
    const zone = el.zoneFile;
    zone.addEventListener('click', () => el.inputFile.click());
    el.inputFile.addEventListener('change', (e) => {
        if (e.target.files.length > 0) handleFileSelect(e.target.files[0]);
    });
    ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => {
        e.preventDefault(); e.stopPropagation(); zone.classList.add('border-color-active');
    }));
    ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => {
        e.preventDefault(); e.stopPropagation(); zone.classList.remove('border-color-active');
    }));
    zone.addEventListener('drop', (e) => {
        if (e.dataTransfer.files.length > 0) handleFileSelect(e.dataTransfer.files[0]);
    });
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024, sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

async function handleFileSelect(file) {
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['csv', 'xlsx', 'xls', 'txt'].includes(ext)) {
        alert('Please upload a spreadsheet (Excel/CSV) or plain text (TXT) file.');
        return;
    }
    state.file = file;
    el.zoneFile.classList.add('active');
    el.infoFile.textContent = `${file.name} (${formatBytes(file.size)})`;
    if (ext === 'txt') {
        el.configBox.classList.add('hidden');
        state.headers = [];
        el.btnGenerate.disabled = false;
        return;
    }
    await analyzeFile(file);
}

async function analyzeFile(file) {
    try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/analyze', { method: 'POST', body: fd });
        if (!res.ok) throw new Error((await res.json()).detail || 'Failed to read file.');
        const data = await res.json();
        state.headers = data.headers;
        populateSelectors(data.headers, data.detected);
        el.rowsInfo.textContent = `· ${data.rows.toLocaleString()} rows`;
        const d = data.detected;
        const bits = [];
        if (d.phones.length) bits.push(`phones: ${d.phones.join(', ')}`);
        if (d.emails.length) bits.push(`emails: ${d.emails.join(', ')}`);
        if (d.linkedin.length) bits.push(`LinkedIn: ${d.linkedin.join(', ')}`);
        if (d.job_title) bits.push(`job title (locked, never edited): ${d.job_title}`);
        el.detectInfo.textContent = bits.length ? `Auto-detected ${bits.join(' · ')}` : '';
        el.configBox.classList.remove('hidden');
        el.btnGenerate.disabled = false;
    } catch (e) {
        alert(`Error reading file: ${e.message}`);
        resetFileInput();
    }
}

function fillSelect(select, headers, value, optional) {
    select.innerHTML = (optional ? '<option value="">— none —</option>' : '<option value="">-- Select Column --</option>')
        + headers.map((h) => `<option value="${esc(h)}">${esc(h)}</option>`).join('');
    if (value) select.value = value;
}

function populateSelectors(headers, det) {
    fillSelect(el.selCompany, headers, det.company, false);
    fillSelect(el.selCountry, headers, det.country, true);
    fillSelect(el.selEmployee, headers, det.employee_size, true);
    fillSelect(el.selTurnover, headers, det.turnover, true);
    fillSelect(el.selIndustry, headers, det.industry, true);
    fillSelect(el.selId, headers, det.company_id, true);
}

function resetFileInput() {
    state.file = null;
    state.headers = [];
    el.inputFile.value = '';
    el.zoneFile.classList.remove('active');
    el.infoFile.textContent = 'No file selected (Supports CSV, XLSX, XLS, TXT)';
    el.configBox.classList.add('hidden');
    el.btnGenerate.disabled = true;
}

function handleTextAreaInput() {
    if (state.inputMode !== 'text') return;
    const text = el.txtArea.value.trim();
    if (text) {
        const blob = new Blob([text], { type: 'text/plain' });
        state.file = new File([blob], 'pasted_companies.txt', { type: 'text/plain' });
        state.headers = [];
        el.btnGenerate.disabled = false;
    } else {
        state.file = null;
        el.btnGenerate.disabled = true;
    }
}

// ------------------------------------------------------------ listeners --

function setupListeners() {
    el.modeFormat.addEventListener('click', () => { state.mode = 'format'; applyMode(); });
    el.modeClassic.addEventListener('click', () => { state.mode = 'classic'; applyMode(); });
    // easter eggs fire the moment these tabs are pressed
    el.modeEoc.addEventListener('click', () => { state.mode = 'eoc'; applyMode(); window.ML2SmokeBreak?.(); });
    el.modeRaw.addEventListener('click', () => { state.mode = 'raw'; applyMode(); window.ML2Zipper?.(el.modeRaw); });
    el.modeGems.addEventListener('click', () => { state.mode = 'gems'; applyMode(); });
    el.modeFervent.addEventListener('click', () => { state.mode = 'fervent'; applyMode(); window.ML2FerventOpen?.(); });

    el.toggleFile.addEventListener('click', () => {
        state.inputMode = 'file';
        el.toggleFile.classList.add('active');
        el.toggleText.classList.remove('active');
        el.zoneFile.classList.remove('hidden');
        el.zoneText.classList.add('hidden');
        resetFileInput();
    });
    el.toggleText.addEventListener('click', () => {
        state.inputMode = 'text';
        el.toggleText.classList.add('active');
        el.toggleFile.classList.remove('active');
        el.zoneText.classList.remove('hidden');
        el.zoneFile.classList.add('hidden');
        el.configBox.classList.add('hidden');
        handleTextAreaInput();
    });
    el.txtArea.addEventListener('input', handleTextAreaInput);

    el.inputFuzzy.addEventListener('input', () => { el.fuzzyVal.textContent = el.inputFuzzy.value; });
    el.inputPrefix.addEventListener('input', () => {
        const p = (el.inputPrefix.value.trim() || 'CMP').toUpperCase();
        el.idExample.textContent = `${p}_0000001`;
    });

    el.btnGenerate.addEventListener('click', run);
    el.btnDownload.addEventListener('click', () => {
        if (state.downloadId) window.open(`/api/download/${state.downloadId}`, '_blank');
    });
    el.btnRestart.addEventListener('click', restart);
}

// ------------------------------------------------------------------ run --

async function run() {
    let companyCol = 'Company Name';
    if (state.inputMode === 'file' && state.headers.length > 0) {
        companyCol = el.selCompany.value;
        if (!companyCol) { alert('Please select the column containing company names.'); return; }
    }
    const format = document.querySelector('input[name="export-format"]:checked').value;

    el.inputSection.classList.add('hidden');
    el.loadingSection.classList.remove('hidden');

    try {
        const fd = new FormData();
        fd.append('file', state.file);
        fd.append('company_col', companyCol);
        fd.append('export_format', format);
        fd.append('deduplicate', el.chkDedup.checked);

        let url = '/api/template';
        if (state.mode === 'format') {
            url = '/api/format';
            const hasCols = state.headers.length > 0;
            fd.append('country_col', hasCols ? el.selCountry.value : '');
            fd.append('employee_col', hasCols ? el.selEmployee.value : '');
            fd.append('turnover_col', hasCols ? el.selTurnover.value : '');
            fd.append('industry_col', hasCols ? el.selIndustry.value : '');
            const providers = [];
            if (el.chkSrcWikidata.checked) providers.push('wikidata');
            if (el.chkSrcClaude.checked) providers.push('claude');
            fd.append('research', el.chkResearch.checked && providers.length > 0);
            fd.append('research_providers', providers.join(','));
            fd.append('research_limit', el.inputResearchLimit.value);
            fd.append('use_database', el.chkDbUse.checked);
            fd.append('verify_contacts', el.chkVerify.checked);
            fd.append('verify_mx', el.chkVerifyMx.checked);
            fd.append('screen_titles', el.chkTitles.checked);
            fd.append('save_to_database', el.chkDbSave.checked);
            fd.append('company_id_col', hasCols ? el.selId.value : '');
            fd.append('revenue_unit', el.selRevenueUnit.value);
            fd.append('clean_contacts', el.chkClean.checked);
            fd.append('flag_contact_dupes', el.chkDupes.checked);
            fd.append('flag_dnc', el.chkDnc.checked);
            fd.append('uppercase_names', el.chkUpper.checked);
            fd.append('mask_log', el.chkMask.checked);
            fd.append('auto_merge_fuzzy', el.chkMerge.checked);
            fd.append('fuzzy_threshold', el.inputFuzzy.value);
            fd.append('id_prefix', el.inputPrefix.value.trim() || 'CMP');
            if (el.inputRegistry.files.length > 0) fd.append('registry_file', el.inputRegistry.files[0]);
        }

        const res = await fetch(url, { method: 'POST', body: fd });
        if (!res.ok) throw new Error((await res.json()).detail || 'Processing failed.');
        const data = await res.json();
        state.downloadId = data.download_id;
        showResults(data, format);
    } catch (e) {
        alert(`Error: ${e.message}`);
        el.loadingSection.classList.add('hidden');
        el.inputSection.classList.remove('hidden');
    }
}

function metric(label, value, tone) {
    return `<div class="metric-tile ${tone || ''}"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`;
}

function showResults(data, format) {
    el.loadingSection.classList.add('hidden');
    el.resultsSection.classList.remove('hidden');
    el.resultsSection.classList.add('animate-slide-up');

    if (state.mode === 'classic') {
        el.resultsTitle.textContent = 'Templating Complete!';
        el.resultsDesc.textContent = "Appended 'Cleaned Name (exact match, no spaces/chars)', 'by Left 25 Characters', 'by Left 15 Characters' and 'by Left 10 Characters'.";
        el.metricsGrid.innerHTML = metric('Records processed', data.total_records.toLocaleString());
        el.previewWrap.classList.add('hidden');
    } else {
        const s = data.summary;
        el.resultsTitle.textContent = 'Formatting Complete!';
        el.resultsDesc.textContent = format === 'csv'
            ? 'Download a .zip with formatted_list, review_queue, company_registry, edit_log and summary CSVs.'
            : 'Download a workbook with Formatted List, Review Queue, Company Registry, Edit Log and Summary sheets.';
        el.metricsGrid.innerHTML = [
            metric('Rows out', s.rows_out.toLocaleString()),
            metric('Exact duplicates removed', s.exact_duplicates_removed.toLocaleString()),
            metric('Companies (IDs)', s.companies_in_lot.toLocaleString()),
            metric('New IDs minted', s.new_company_ids.toLocaleString()),
            metric('Existing IDs reused', s.existing_company_ids_reused.toLocaleString()),
            metric('Employee size banded', s.employee_size_banded.toLocaleString()),
            metric('Turnover banded', s.turnover_banded.toLocaleString()),
            metric('Industry mapped', s.industry_mapped.toLocaleString()),
            ...(s.research && s.research !== 'off' ? [
                metric('Companies researched', s.companies_researched.toLocaleString()),
                metric('Filled by research', (s.researched_employee_size + s.researched_turnover + s.researched_industry).toLocaleString(), 'warn'),
            ] : []),
            ...(s.database && s.database !== 'off' ? [
                metric('Known in database', s.database_ids_reused.toLocaleString()),
                metric('New to database', s.database_new_companies.toLocaleString()),
                metric('Filled from database', s.database_fields_filled.toLocaleString()),
            ] : []),
            ...(s.emails_checked !== undefined ? [
                metric('Emails to check', `${s.emails_to_check.toLocaleString()} of ${s.emails_checked.toLocaleString()}`, s.emails_to_check ? 'warn' : 'ok'),
                metric('LinkedIn to check', `${s.linkedin_to_check.toLocaleString()} of ${s.linkedin_checked.toLocaleString()}`, s.linkedin_to_check ? 'warn' : 'ok'),
            ] : []),
            ...(s.titles_target !== undefined ? [
                metric('Target titles', s.titles_target.toLocaleString(), 'ok'),
                metric('Not target', s.titles_not_target.toLocaleString()),
                metric('Titles to review', s.titles_review.toLocaleString(), s.titles_review ? 'warn' : ''),
            ] : []),
            metric('Contact duplicates', s.contact_duplicates.toLocaleString(), s.contact_duplicates ? 'warn' : ''),
            metric('DNC rows', s.dnc_rows.toLocaleString(), s.dnc_rows ? 'warn' : ''),
            metric('Possible company matches', s.possible_company_matches.toLocaleString(), s.possible_company_matches ? 'warn' : ''),
            metric('Rows needing review', s.rows_needing_review.toLocaleString(), s.rows_needing_review ? 'warn' : 'ok'),
            metric('Cell edits logged', s.cell_edits_logged.toLocaleString()),
        ].join('');
        if (s.research && s.research !== 'off') {
            el.resultsDesc.textContent += ` Research ${s.research}.`;
            if (s.companies_not_researched_over_limit) {
                el.resultsDesc.textContent += ` ${s.companies_not_researched_over_limit} more companies were not looked up (over the limit).`;
            }
            if (s.research_problems && s.research_problems.length) {
                el.resultsDesc.textContent += ` ${s.research_problems.length} lookup problem(s); see the Summary sheet.`;
            }
        }
        if (s.database && s.database !== 'off') {
            el.resultsDesc.textContent += s.database_rows_added || s.database_rows_updated
                ? ` Company database: ${s.database_rows_added} added, ${s.database_rows_updated} updated.`
                : ' Company database: nothing saved.';
            if (s.database_problem) el.resultsDesc.textContent += ` ${s.database_problem}`;
            if (s.database_conflicts && s.database_conflicts.length) {
                el.resultsDesc.textContent += ` ${s.database_conflicts.length} value(s) differ from the database (kept database values; see Summary).`;
            }
        }
        if (s.near_match_check && s.near_match_check.startsWith('skipped')) {
            el.resultsDesc.textContent += ` Note: near-match check ${s.near_match_check}.`;
        }
        renderPreview(data.preview_columns, data.preview);
    }

    const zip = state.mode === 'format' && format === 'csv';
    el.btnDownload.innerHTML = format === 'csv'
        ? `<i class="fa-solid ${zip ? 'fa-file-zipper' : 'fa-file-csv'}"></i> <span>Download ${zip ? 'CSV Bundle' : 'CSV Dataset'}</span>`
        : '<i class="fa-solid fa-file-excel"></i> <span>Download Excel Workbook</span>';
}

function renderPreview(cols, rows) {
    if (!rows || !rows.length) { el.previewWrap.classList.add('hidden'); return; }
    const head = `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>`;
    const body = rows.map((r) => `<tr>${cols.map((c) => {
        const v = r[c] ?? '';
        const cls = c === 'Review Flags' && v ? ' class="flag"' : (c === 'DNC Flag' && v ? ' class="dnc"' : '');
        return `<td${cls}>${esc(v)}</td>`;
    }).join('')}</tr>`).join('');
    el.previewTable.innerHTML = head + `<tbody>${body}</tbody>`;
    el.previewWrap.classList.remove('hidden');
}

function restart() {
    state.file = null;
    state.headers = [];
    state.downloadId = null;
    state.inputMode = 'file';
    el.inputFile.value = '';
    el.inputRegistry.value = '';
    el.txtArea.value = '';
    el.zoneFile.classList.remove('active');
    el.infoFile.textContent = 'No file selected (Supports CSV, XLSX, XLS, TXT)';
    el.toggleFile.classList.add('active');
    el.toggleText.classList.remove('active');
    el.zoneFile.classList.remove('hidden');
    el.zoneText.classList.add('hidden');
    el.configBox.classList.add('hidden');
    el.btnGenerate.disabled = true;
    el.resultsSection.classList.add('hidden');
    el.inputSection.classList.remove('hidden');
    el.inputSection.classList.add('animate-slide-up');
    applyMode();
}

// ---- online research options ----
el.chkResearch.addEventListener('change', () => {
    el.researchOpts.classList.toggle('hidden', !el.chkResearch.checked);
});
el.inputResearchLimit.addEventListener('input', () => {
    el.researchLimitVal.textContent = el.inputResearchLimit.value;
});
fetch('/api/health').then((r) => r.json()).then((h) => {
    if (h.claude_research_configured) {
        el.claudeStatus.textContent = '(credentials found; paid per lookup)';
    } else {
        el.claudeStatus.textContent = '(no Anthropic credentials found on the server)';
        el.chkSrcClaude.checked = false;
        el.chkSrcClaude.disabled = true;
    }
}).catch(() => {});

// ---- company database (Google Sheet) ----
function showDbStatus(d) {
    if (!d.configured) {
        el.dbStatus.textContent = 'Not connected';
        el.chkDbUse.checked = false;
        el.chkDbUse.disabled = true;
        el.chkDbSave.checked = false;
        el.chkDbSave.disabled = true;
        el.dbSettings.open = true;
        return;
    }
    const kind = d.mode === 'apps_script' ? 'Apps Script (read + save)' : 'sheet link (read-only)';
    const count = d.companies !== undefined ? `, ${d.companies} companies` : '';
    el.dbStatus.textContent = `Connected: ${kind}${count}`;
    el.chkDbUse.disabled = false;
    el.chkDbUse.checked = true;
    el.chkDbSave.disabled = !d.can_write;
    el.chkDbSave.checked = d.can_write;
}
fetch('/api/database').then((r) => r.json()).then(showDbStatus).catch(() => {});
el.btnDbConnect.addEventListener('click', async () => {
    const fd = new FormData();
    fd.append('url', el.inputDbUrl.value.trim());
    fd.append('token', el.inputDbToken.value.trim());
    el.dbStatus.textContent = 'Connecting...';
    try {
        const r = await fetch('/api/database', { method: 'POST', body: fd });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || 'Could not connect');
        showDbStatus(d);
        el.inputDbToken.value = '';
    } catch (e) {
        el.dbStatus.textContent = `Error: ${e.message}`;
    }
});

// ---- Job Title Screener lists ----
(() => {
    const ta = { approved: $('ta-approved'), excluded: $('ta-excluded'), target_keywords: $('ta-target') };
    const info = $('title-lists-info');
    const show = (d) => {
        ta.approved.value = d.approved.join('\n');
        ta.excluded.value = d.excluded.join('\n');
        ta.target_keywords.value = d.target_keywords.join('\n');
        info.textContent = `(${d.approved.length} approved titles, ${d.excluded.length} excluded, ${d.target_keywords.length} target keywords)`;
    };
    fetch('/api/title-lists').then((r) => r.json()).then(show).catch(() => {});
    $('btn-save-titles').addEventListener('click', async () => {
        const fd = new FormData();
        Object.entries(ta).forEach(([k, node]) => fd.append(k, node.value));
        const r = await fetch('/api/title-lists', { method: 'POST', body: fd });
        if (r.ok) { show(await r.json()); $('titles-saved').textContent = 'Saved.'; }
        else $('titles-saved').textContent = 'Could not save.';
    });
})();

// ---- Gem Prompts (copy / download .md) ----
(() => {
    const list = $('gems-list');
    if (!list) return;
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
    let placeholder = '';
    const filled = (g, card) => {
        const ta = card.querySelector('.gem-items');
        const items = ta ? ta.value.split('\n').map((s) => s.trim()).filter(Boolean) : [];
        return items.length ? g.text.replace(placeholder, items.join('\n')) : g.text;
    };
    async function copyText(text, btn) {
        try {
            await navigator.clipboard.writeText(text);
        } catch {
            const t = document.createElement('textarea');
            t.value = text; document.body.appendChild(t); t.select();
            document.execCommand('copy'); t.remove();
        }
        const label = btn.querySelector('span');
        const old = label.textContent;
        label.textContent = 'Copied';
        setTimeout(() => { label.textContent = old; }, 1500);
    }
    function download(name, text) {
        const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }));
        const a = document.createElement('a');
        a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    fetch('/api/gems').then((r) => r.json()).then((d) => {
        placeholder = d.placeholder;
        $('gems-source').textContent = `From ${d.source}`;
        list.innerHTML = d.gems.map((g) => `
            <div class="gem-card" data-id="${esc(g.id)}">
                <div class="gem-head">
                    <div class="gem-title">
                        <button type="button" class="gem-star" aria-pressed="false" title="Add to favorites" aria-label="Add ${esc(g.title)} to favorites"><i class="fa-regular fa-star"></i></button>
                        <div><h3>${esc(g.title)}</h3><p class="muted">${esc(g.note)}</p></div>
                    </div>
                    <div class="gem-actions">
                        <button type="button" class="btn btn-primary gem-copy"><i class="fa-solid fa-copy"></i> <span>Copy</span></button>
                        <button type="button" class="btn btn-secondary gem-dl"><i class="fa-solid fa-download"></i> <span>.md</span></button>
                        ${g.link ? `<a class="btn btn-secondary gem-link" href="${esc(g.link.url)}" target="_blank" rel="noopener noreferrer" title="Opens ${esc(g.link.url)} in a new tab"><i class="fa-solid fa-arrow-up-right-from-square"></i> <span>${esc(g.link.label)}</span></a>` : ''}
                    </div>
                </div>
                ${g.steps.length ? `<div class="gem-steps"><strong><i class="fa-solid fa-circle-info"></i> Before you use this Gem</strong><ol>${g.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol></div>` : ''}
                ${g.has_placeholder ? `<label class="muted">Your companies / domains <span>(optional, one per line; goes where the prompt says “Insert Your List”)</span></label>
                <textarea class="text-input gem-items" rows="3" placeholder="apex.com&#10;Zeta Corp"></textarea>` : ''}
                <pre class="gem-text">${esc(g.text)}</pre>
            </div>`).join('');
        d.gems.forEach((g) => {
            const card = list.querySelector(`.gem-card[data-id="${g.id}"]`);
            card.querySelector('.gem-copy').addEventListener('click', (e) => copyText(filled(g, card), e.currentTarget));
            card.querySelector('.gem-dl').addEventListener('click', () => download(g.filename, filled(g, card)));
            const ta = card.querySelector('.gem-items');
            if (ta) ta.addEventListener('input', () => { card.querySelector('.gem-text').textContent = filled(g, card); });
            card.querySelector('.gem-star').addEventListener('click', () => {
                const favs = loadFavs();
                if (favs.has(g.id)) favs.delete(g.id); else favs.add(g.id);
                saveFavs(favs);
                showFavs(d.gems.map((x) => x.id));
            });
        });
        showFavs(d.gems.map((x) => x.id));
    }).catch(() => { list.textContent = 'Could not load the prompts.'; });

    // Favorites: tick a star and the Gem moves to the top. Kept in this browser
    // (localStorage), so each person has their own.
    const FAV_KEY = 'ml2.gemFavorites';
    function loadFavs() {
        try { return new Set(JSON.parse(localStorage.getItem(FAV_KEY) || '[]')); } catch { return new Set(); }
    }
    function saveFavs(favs) {
        try { localStorage.setItem(FAV_KEY, JSON.stringify([...favs])); } catch { /* private mode: stars last until reload */ }
    }
    function showFavs(order) {
        const favs = loadFavs();
        const sorted = [...order.filter((id) => favs.has(id)), ...order.filter((id) => !favs.has(id))];
        sorted.forEach((id) => {
            const card = list.querySelector(`.gem-card[data-id="${id}"]`);
            const on = favs.has(id);
            const star = card.querySelector('.gem-star');
            const title = card.querySelector('h3').textContent;
            card.classList.toggle('is-fav', on);
            star.setAttribute('aria-pressed', String(on));
            star.title = on ? 'Remove from favorites' : 'Add to favorites';
            star.setAttribute('aria-label', `${on ? 'Remove' : 'Add'} ${title} ${on ? 'from' : 'to'} favorites`);
            star.querySelector('i').className = on ? 'fa-solid fa-star' : 'fa-regular fa-star';
            list.appendChild(card); // moving keeps anything typed in the card
        });
        const count = $('gems-fav-count');
        if (count) count.textContent = favs.size ? `★ ${favs.size} favorite${favs.size === 1 ? '' : 's'} pinned to the top` : 'Tick ☆ to pin a Gem to the top';
    }
})();
