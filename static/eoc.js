// MatchLink 2 — EOC Break (End of Campaign report)
(() => {
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
    const CATS = [
        ['Cleansed', 'Cleansed (active)'],
        ['DNC', 'Do Not Call'],
        ['Unreachable', 'Unreachable'],
        ['Invalid', 'Invalid'],
    ];

    const ui = {
        srcFile: $('eoc-src-file'), srcSheet: $('eoc-src-sheet'),
        zone: $('eoc-zone'), file: $('eoc-file'), fileInfo: $('eoc-file-info'),
        sheetBox: $('eoc-sheet-box'), sheetUrl: $('eoc-sheet-url'), sheetLoad: $('eoc-sheet-load'),
        dirty: $('eoc-dirty'), status: $('eoc-status'), config: $('eoc-config'),
        rowsInfo: $('eoc-rows-info'), campaign: $('eoc-campaign'), sheet: $('eoc-sheet'),
        cleaning: $('eoc-cleaning'), mappingBox: $('eoc-mapping-box'), mapping: $('eoc-mapping'),
        unmapped: $('eoc-unmapped'), metrics: $('eoc-metrics'), codes: $('eoc-codes'),
        reset: $('eoc-reset'), xCleansed: $('eoc-x-cleansed'), xAll: $('eoc-x-all'),
        xSource: $('eoc-x-source'), xSourceLabel: $('eoc-x-source-label'),
        generate: $('eoc-generate'), done: $('eoc-done'),
    };
    if (!ui.zone) return;

    const st = { sourceId: '', overrides: {}, mapping: null, last: null };

    function setSource(kind) {
        ui.srcFile.classList.toggle('active', kind === 'file');
        ui.srcSheet.classList.toggle('active', kind === 'sheet');
        ui.zone.classList.toggle('hidden', kind !== 'file');
        ui.sheetBox.classList.toggle('hidden', kind !== 'sheet');
    }
    ui.srcFile.addEventListener('click', () => setSource('file'));
    ui.srcSheet.addEventListener('click', () => setSource('sheet'));

    ui.zone.addEventListener('click', () => ui.file.click());
    ui.file.addEventListener('change', (e) => { if (e.target.files[0]) loadNew({ file: e.target.files[0] }); });
    ['dragenter', 'dragover'].forEach((ev) => ui.zone.addEventListener(ev, (e) => {
        e.preventDefault(); ui.zone.classList.add('border-color-active');
    }));
    ['dragleave', 'drop'].forEach((ev) => ui.zone.addEventListener(ev, (e) => {
        e.preventDefault(); ui.zone.classList.remove('border-color-active');
    }));
    ui.zone.addEventListener('drop', (e) => { if (e.dataTransfer.files[0]) loadNew({ file: e.dataTransfer.files[0] }); });
    ui.sheetLoad.addEventListener('click', () => {
        const url = ui.sheetUrl.value.trim();
        if (!url) { ui.status.textContent = 'Paste a Google Sheets link first.'; return; }
        loadNew({ sheetUrl: url });
    });

    async function post(url, fields) {
        const fd = new FormData();
        Object.entries(fields).forEach(([k, v]) => { if (v !== undefined && v !== null) fd.append(k, v); });
        const r = await fetch(url, { method: 'POST', body: fd });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || `Request failed (${r.status})`);
        return d;
    }

    async function loadNew({ file, sheetUrl }) {
        st.sourceId = ''; st.overrides = {}; st.mapping = null;
        ui.done.textContent = '';
        ui.status.textContent = file ? `Reading ${file.name}...` : 'Downloading the Google Sheet...';
        if (file) ui.fileInfo.textContent = file.name;
        try {
            const d = await post('/api/eoc/analyze', {
                file: file || undefined, sheet_url: sheetUrl || '', dirty: ui.dirty.checked,
            });
            st.sourceId = d.source_id;
            ui.campaign.value = d.campaign || '';
            render(d);
        } catch (e) {
            ui.status.textContent = `Error: ${e.message}`;
            ui.config.classList.add('hidden');
        }
    }

    async function refresh(opts = {}) {
        if (!st.sourceId) return;
        ui.done.textContent = '';
        try {
            const d = await post('/api/eoc/analyze', {
                source_id: st.sourceId, sheet: ui.sheet.value, dirty: ui.dirty.checked,
                mapping: opts.keepMapping && st.mapping ? JSON.stringify(st.mapping) : '',
                overrides: JSON.stringify(st.overrides),
            });
            render(d);
        } catch (e) {
            ui.status.textContent = `Error: ${e.message}`;
        }
    }

    ui.sheet.addEventListener('change', () => { st.mapping = null; st.overrides = {}; refresh(); });
    ui.dirty.addEventListener('change', () => { st.mapping = null; refresh(); });

    function metric(label, value, tone) {
        return `<div class="metric-tile ${tone || ''}"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`;
    }

    function render(d) {
        st.last = d;
        st.mapping = d.mapping;
        ui.config.classList.remove('hidden');
        ui.status.textContent = `Loaded ${d.filename}.`;
        ui.rowsInfo.textContent = `(${d.stats.total.toLocaleString()} records)`;
        ui.sheet.innerHTML = d.sheet_names.map((n) => `<option ${n === d.sheet ? 'selected' : ''}>${esc(n)}</option>`).join('');
        ui.sheet.disabled = d.sheet_names.length < 2;

        const c = d.cleaning || {};
        const bits = [];
        if (c.bannerRowsSkipped) bits.push(`${c.bannerRowsSkipped} banner row(s) skipped`);
        if (c.emptyRowsRemoved) bits.push(`${c.emptyRowsRemoved} empty row(s) removed`);
        if (c.duplicatesRemoved) bits.push(`${c.duplicatesRemoved} duplicate(s) removed (${c.duplicatesByContactId} by Contact ID, ${c.duplicatesByEmail} by email)`);
        if (c.resultCodesNormalized) bits.push(`${c.resultCodesNormalized} result code(s) tidied`);
        if (c.phonesNormalized) bits.push(`${c.phonesNormalized} phone(s) cleaned`);
        if (c.emailsNormalized) bits.push(`${c.emailsNormalized} email(s) lower-cased`);
        if (c.namesNormalized) bits.push(`${c.namesNormalized} name(s) re-cased`);
        if (c.columnsFuzzyMatched && c.columnsFuzzyMatched.length) {
            bits.push(`fuzzy-matched: ${c.columnsFuzzyMatched.map((m) => `${m.col} ← "${m.header}"`).join(', ')}`);
        }
        ui.cleaning.textContent = ui.dirty.checked
            ? (bits.length ? `Cleaning: ${bits.join('; ')}.` : 'Cleaning: nothing needed.')
            : 'Standard mode: data used as-is.';

        // column mapping
        const opts = ['', ...d.headers];
        ui.mapping.innerHTML = d.columns.map((col) => `
            <div class="form-group">
                <label>${esc(col)}${col === 'Result Code' ? ' <span class="required">*</span>' : ''}</label>
                <div class="select-wrapper"><select data-col="${esc(col)}">
                    ${opts.map((h) => `<option value="${esc(h)}" ${h === (d.mapping[col] || '') ? 'selected' : ''}>${h ? esc(h) : '(not in list)'}</option>`).join('')}
                </select></div>
            </div>`).join('');
        ui.mapping.querySelectorAll('select').forEach((s) => s.addEventListener('change', () => {
            st.mapping[s.dataset.col] = s.value;
            refresh({ keepMapping: true });
        }));
        ui.unmapped.textContent = d.unmapped.length ? `— ${d.unmapped.length} not found: ${d.unmapped.join(', ')}` : '— all 14 matched';

        // stats
        const s = d.stats;
        ui.metrics.innerHTML = [
            metric('Total records', s.total.toLocaleString()),
            metric('Cleansed (active)', `${s.counts.Cleansed.toLocaleString()} · ${s.percent.Cleansed}%`, 'ok'),
            metric('Do Not Call', `${s.counts.DNC.toLocaleString()} · ${s.percent.DNC}%`, s.counts.DNC ? 'warn' : ''),
            metric('Unreachable', `${s.counts.Unreachable.toLocaleString()} · ${s.percent.Unreachable}%`, s.counts.Unreachable ? 'warn' : ''),
            metric('Invalid', `${s.counts.Invalid.toLocaleString()} · ${s.percent.Invalid}%`, s.counts.Invalid ? 'warn' : ''),
            metric('Excluded total', s.excluded.toLocaleString()),
        ].join('');

        // code table
        ui.codes.innerHTML = `<thead><tr><th>Result code</th><th>Records</th><th>Category</th></tr></thead><tbody>${
            d.codes.map((r) => {
                const blank = r.code === '(Blank Code)';
                const sel = blank ? '<span class="muted">Cleansed (blank codes stay active)</span>' : `<select data-code="${esc(r.code)}">${
                    CATS.map(([v, l]) => `<option value="${v}" ${v === r.category ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
                return `<tr class="${r.category !== r.default ? 'changed' : ''}"><td><span class="cat-pill cat-${r.category}"></span>${esc(r.code)}</td><td class="num">${r.count.toLocaleString()}</td><td>${sel}</td></tr>`;
            }).join('')}</tbody>`;
        ui.codes.querySelectorAll('select').forEach((sel) => sel.addEventListener('change', () => {
            const row = d.codes.find((r) => r.code === sel.dataset.code);
            if (row && sel.value === row.default) delete st.overrides[sel.dataset.code];
            else st.overrides[sel.dataset.code] = sel.value;
            refresh({ keepMapping: true });
        }));

        ui.xSourceLabel.classList.toggle('hidden', !ui.dirty.checked);
    }

    ui.reset.addEventListener('click', () => { st.overrides = {}; refresh({ keepMapping: true }); });

    ui.generate.addEventListener('click', async () => {
        if (!st.sourceId) return;
        ui.generate.disabled = true;
        ui.done.textContent = 'Building the report...';
        try {
            const d = await post('/api/eoc/report', {
                source_id: st.sourceId, sheet: ui.sheet.value, dirty: ui.dirty.checked,
                mapping: st.mapping ? JSON.stringify(st.mapping) : '',
                overrides: JSON.stringify(st.overrides),
                campaign: ui.campaign.value.trim(),
                export_cleansed: ui.xCleansed.checked,
                export_all: ui.xAll.checked,
                export_cleaned_source: ui.xSource.checked && ui.dirty.checked,
            });
            const a = document.createElement('a');
            a.href = `/api/download/${d.download_id}`;
            a.download = d.filename;
            document.body.appendChild(a); a.click(); a.remove();
            ui.done.textContent = `Downloaded "${d.filename}" — ${d.stats.excluded.toLocaleString()} excluded of ${d.stats.total.toLocaleString()}.`;
            window.ML2SmokeBreak?.(); // easter egg: smoke break
        } catch (e) {
            ui.done.textContent = `Error: ${e.message}`;
        } finally {
            ui.generate.disabled = false;
        }
    });
})();
