// MatchLink 2 — Fervent Lot Cleaner tab.
// Same steps and screens as contact-lot-cleaner's web app: load a lot, pick
// target countries or regions, paste excluded titles, clean and preview, review
// and restore deleted numbers, download the cleaned .xlsx. Everything runs in
// the browser; the lot is never sent to the server.
(() => {
    const panel = document.getElementById('fervent-panel');
    if (!panel) return;
    const $ = (id) => document.getElementById(id);
    const E = () => window.FerventEngine;
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));

    // The two libraries are about 1.1 MB, so they load the first time the tab opens.
    let vendor = null;
    function loadScript(src) {
        return new Promise((ok, fail) => {
            const s = document.createElement('script');
            s.src = src; s.onload = ok; s.onerror = () => fail(new Error(`Could not load ${src}`));
            document.head.appendChild(s);
        });
    }
    function ensureVendor() {
        if (!vendor) {
            vendor = Promise.all([
                typeof XLSX !== 'undefined' ? null : loadScript('/static/vendor/xlsx.full.min.js'),
                typeof libphonenumber !== 'undefined' ? null : loadScript('/static/vendor/libphonenumber-max.js'),
            ]).catch((err) => { vendor = null; throw err; });
        }
        return vendor;
    }
    window.ML2FerventOpen = () => { ensureVendor().catch(() => {}); };

    let RAW_ROWS = null, RAW_COLS = null, CLEANED = null, CLEANED_COLS = null, DELETED = [], FILE_BASE = 'contact_lot';
    const log = (m, err) => { $('fv-log').innerHTML = err ? `<span class="fv-err">${m}</span>` : m; };

    // ---- countries and regions ----
    const { COUNTRY_REGION, norm, countryToIso2 } = E();
    Object.keys(COUNTRY_REGION).sort().forEach((c) => {
        const o = document.createElement('option'); o.value = c; $('fv-country-list').appendChild(o);
    });
    const REGION_TO_COUNTRIES = {};
    Object.entries(COUNTRY_REGION).forEach(([country, region]) => {
        (REGION_TO_COUNTRIES[region] = REGION_TO_COUNTRIES[region] || []).push(country);
    });
    const ALL_REGIONS = Object.keys(REGION_TO_COUNTRIES).sort();
    const regionId = (r) => `fv-reg-${r.replace(/\W+/g, '_')}`;

    const parseCountries = () => $('fv-countries').value.split(',').map((s) => s.trim()).filter(Boolean);
    function setCountries(arr) {
        const seen = new Set(), out = [];
        arr.forEach((c) => { const k = norm(c); if (c && !seen.has(k)) { seen.add(k); out.push(c); } });
        $('fv-countries').value = out.join(', ');
        refreshCountryUI();
    }
    const addCountries = (list) => setCountries([...parseCountries(), ...list]);
    function removeCountries(list) {
        const drop = new Set(list.map(norm));
        setCountries(parseCountries().filter((c) => !drop.has(norm(c))));
    }
    function refreshCountryUI() {
        const list = parseCountries();
        const unknown = list.filter((c) => !countryToIso2(c));
        $('fv-ctry-status').innerHTML = list.length
            ? (unknown.length
                ? `<span class="fv-err">Unrecognized: ${esc(unknown.join(', '))}</span>`
                : `<span class="fv-ok">${list.length} target(s) recognized.</span>`)
            : '';
        const present = new Set(list.map(norm));
        let allOn = true;
        ALL_REGIONS.forEach((region) => {
            const cb = $(regionId(region));
            const on = REGION_TO_COUNTRIES[region].every((c) => present.has(norm(c)));
            cb.checked = on;
            cb.closest('.fv-region-chip').classList.toggle('on', on);
            if (!on) allOn = false;
        });
        $('fv-all-regions').checked = allOn;
    }
    ALL_REGIONS.forEach((region) => {
        const lbl = document.createElement('label');
        lbl.className = 'fv-region-chip';
        lbl.innerHTML = `<input type="checkbox" id="${regionId(region)}"> ${esc(region)} <span class="fv-cnt">${REGION_TO_COUNTRIES[region].length}</span>`;
        $('fv-region-chips').appendChild(lbl);
        lbl.querySelector('input').addEventListener('change', (e) => {
            if (e.target.checked) addCountries(REGION_TO_COUNTRIES[region]); else removeCountries(REGION_TO_COUNTRIES[region]);
        });
    });
    $('fv-all-regions').addEventListener('change', (e) => {
        const all = ALL_REGIONS.flatMap((r) => REGION_TO_COUNTRIES[r]);
        if (e.target.checked) addCountries(all); else removeCountries(all);
    });
    $('fv-countries').addEventListener('input', refreshCountryUI);

    // ---- file pickers ----
    const drop = $('fv-drop');
    drop.addEventListener('click', () => $('fv-file').click());
    drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('fv-file').click(); } });
    ['dragover', 'dragenter'].forEach((t) => drop.addEventListener(t, (ev) => { ev.preventDefault(); drop.classList.add('drag'); }));
    ['dragleave', 'drop'].forEach((t) => drop.addEventListener(t, (ev) => { ev.preventDefault(); drop.classList.remove('drag'); }));
    drop.addEventListener('drop', (ev) => { if (ev.dataTransfer.files.length) handleFile(ev.dataTransfer.files[0]); });
    $('fv-file').addEventListener('change', (ev) => { if (ev.target.files.length) handleFile(ev.target.files[0]); });
    $('fv-load-txt').addEventListener('click', () => $('fv-txt-file').click());
    $('fv-txt-file').addEventListener('change', (ev) => {
        const f = ev.target.files[0]; if (!f) return;
        const r = new FileReader();
        r.onload = () => {
            const lines = String(r.result).split(/\r?\n/).filter((l) => l.trim() && !l.trim().startsWith('#'));
            $('fv-excluded').value = lines.join('\n');
        };
        r.readAsText(f);
    });

    function handleFile(file) {
        FILE_BASE = file.name.replace(/\.[^.]+$/, '');
        const row = $('fv-file-row');
        row.classList.remove('hidden');
        row.innerHTML = `Reading <b>${esc(file.name)}</b> …`;
        $('fv-run').disabled = true; $('fv-download').disabled = true; log('');
        ensureVendor().then(() => readFile(file)).catch(() => {
            row.innerHTML = '<span class="fv-err">✗ The spreadsheet engine did not load. Reload the page and try again.</span>';
        });
    }
    function readFile(file) {
        const reader = new FileReader();
        reader.onerror = () => {
            $('fv-file-row').innerHTML = '<span class="fv-err">✗ Couldn\'t read the file. If it\'s open in Excel, close it first, then try again.</span>';
        };
        reader.onload = (e) => {
            try {
                const wb = XLSX.read(new Uint8Array(e.target.result), { type: 'array' });
                E().keepFullIntegers(wb);
                // use the first sheet that actually has rows
                let json = [], usedSheet = '';
                for (const name of wb.SheetNames) {
                    const arr = XLSX.utils.sheet_to_json(wb.Sheets[name], { header: 1, defval: '', raw: false, blankrows: false });
                    if (arr.length) { json = arr; usedSheet = name; break; }
                }
                if (!json.length) { $('fv-file-row').innerHTML = '<span class="fv-err">✗ The file has no data rows.</span>'; return; }
                RAW_COLS = E().uniqueHeaders(json[0].map((h) => String(h).trim()));
                RAW_ROWS = json.slice(1).map((arr) => { const o = {}; RAW_COLS.forEach((c, i) => { o[c] = arr[i] != null ? arr[i] : ''; }); return o; });
                $('fv-file-row').innerHTML = `<span class="fv-ok">✓ ${esc(file.name)}</span> — ${RAW_ROWS.length} rows, ${RAW_COLS.length} columns${wb.SheetNames.length > 1 ? ` (sheet "${esc(usedSheet)}")` : ''}.`;
                $('fv-run').disabled = false;
                log(`Detected columns: ${esc(RAW_COLS.join(', '))}`);
            } catch (err) {
                $('fv-file-row').innerHTML = `<span class="fv-err">✗ Could not parse the file: ${esc(err.message)}</span>`;
            }
        };
        reader.readAsArrayBuffer(file);
    }

    // ---- run ----
    $('fv-run').addEventListener('click', async () => {
        if (!RAW_ROWS) { log('Load a file first.', true); return; }
        try { await ensureVendor(); } catch { log('The phone-number engine did not load. Reload the page and try again.', true); return; }
        const targets = parseCountries();
        if (!targets.length) { log('Enter at least one target country or pick a region.', true); return; }
        const excluded = $('fv-excluded').value.split(/\r?\n/).map(norm).filter((l) => l && !l.startsWith('#'));
        try {
            const res = E().cleanData(RAW_ROWS, RAW_COLS, targets, excluded);
            CLEANED = res.rows; CLEANED_COLS = res.columns; DELETED = res.deletedPhones || [];
            renderSummary(CLEANED);
            renderDeleted(DELETED);
            renderTable(CLEANED, CLEANED_COLS);
            $('fv-download').disabled = false;
            log(`Cleaned ${CLEANED.length} rows — all shown below. Review, then download.`);
        } catch (err) { log(`Error while cleaning: ${esc(err.message)}`, true); }
    });

    const rcClass = (v) => {
        const { TAG_DNC_TITLE, TAG_OUTSIDE, TAG_NO_NUMBER } = E();
        return v === TAG_DNC_TITLE || v === TAG_NO_NUMBER ? 'dnc' : v === TAG_OUTSIDE ? 'out' : v === 'New' ? 'new' : '';
    };
    function renderSummary(rows) {
        const counts = {};
        rows.forEach((r) => { const k = r['Result Code'] || '(blank)'; counts[k] = (counts[k] || 0) + 1; });
        $('fv-chips').innerHTML = Object.entries(counts)
            .map(([k, v]) => `<span class="fv-chip ${rcClass(k)}">${esc(k)}: <b>${v}</b></span>`).join('');
        $('fv-summary').classList.remove('hidden');
    }
    function renderTable(rows, columns) {
        const cols = (columns || E().FINAL_ORDER).filter((c) => c !== '__rowIdx');
        const parts = [`<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>`];
        for (const row of rows) {
            parts.push(`<tr>${cols.map((c) => `<td class="${c === 'Result Code' ? `fv-rc-${rcClass(row[c])}` : ''}">${esc(row[c] || '')}</td>`).join('')}</tr>`);
        }
        parts.push('</tbody>');
        $('fv-table').innerHTML = parts.join('');
        $('fv-table-wrap').classList.remove('hidden');
    }

    // ---- Deleted Phone Numbers: search, filter, restore ----
    function renderDeleted(list) {
        const section = $('fv-deleted');
        if (!list.length) { section.classList.add('hidden'); return; }
        section.classList.remove('hidden');
        const { TAG_SWAPPED, restorePhone } = E();
        const rf = $('fv-del-reason');
        rf.innerHTML = '<option value="">All reasons</option>';
        const addReason = (r) => {
            if ([...rf.options].some((o) => o.value === r)) return;
            const o = document.createElement('option'); o.value = r; o.textContent = r; rf.appendChild(o);
        };
        list.forEach((d) => addReason(d.reason));

        const visible = () => {
            const q = norm($('fv-del-search').value), r = rf.value;
            return list.filter((d) => !d.__restored
                && (!q || norm(d.name).includes(q) || norm(d.company).includes(q) || d.number.includes(q))
                && (!r || d.reason === r));
        };
        function rebuild() {
            const shown = visible();
            $('fv-restore-all').disabled = shown.length === 0;
            const removed = list.filter((d) => d.reason !== TAG_SWAPPED).length, swappedOut = list.length - removed;
            $('fv-del-count').textContent = `${removed} number${removed === 1 ? ' was' : 's were'} removed during cleaning. `
                + (swappedOut ? `${swappedOut} swapped out by restore. ` : '')
                + `${list.filter((d) => d.__restored).length} restored.`;
            const rows = shown.map((d) => {
                const i = list.indexOf(d);
                return `<tr><td>${i + 1}</td><td>${esc(d.name || '—')}</td><td>${esc(d.company || '—')}</td>`
                    + `<td><code>${esc(d.number)}</code></td><td><span class="fv-reason">${esc(d.reason)}</span></td>`
                    + `<td><button type="button" class="fv-restore" data-idx="${i}">Restore</button></td></tr>`;
            });
            $('fv-del-table').innerHTML = '<thead><tr><th>#</th><th>Contact Name</th><th>Company</th><th>Removed Number</th><th>Reason</th><th>Action</th></tr></thead>'
                + `<tbody>${rows.join('')}</tbody>`;
        }
        function restore(idx) {
            const d = list[idx];
            if (!d || d.__restored) return;
            const row = CLEANED.find((r) => r.__rowIdx === d.rowIdx);
            if (row) {
                const swapped = restorePhone(row, d);
                if (swapped) { list.push(swapped); addReason(swapped.reason); }
            }
            d.__restored = true;
        }
        rebuild();
        $('fv-del-search').oninput = rebuild;
        rf.onchange = rebuild;
        $('fv-del-table').onclick = (e) => {
            const btn = e.target.closest('.fv-restore');
            if (!btn) return;
            restore(Number(btn.dataset.idx));
            rebuild(); renderTable(CLEANED, CLEANED_COLS);
        };
        $('fv-restore-all').onclick = () => {
            visible().forEach((d) => restore(list.indexOf(d)));
            rebuild(); renderTable(CLEANED, CLEANED_COLS);
        };
    }

    // ---- download ----
    $('fv-download').addEventListener('click', () => {
        if (!CLEANED) return;
        const cols = (CLEANED_COLS || E().FINAL_ORDER).filter((c) => c !== '__rowIdx');
        const aoa = [cols, ...CLEANED.map((r) => cols.map((c) => (r[c] == null ? '' : r[c])))];
        const wb = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(aoa), 'Cleaned');
        XLSX.writeFile(wb, `${FILE_BASE}_cleaned.xlsx`);
    });
})();
