// MatchLink 2 — Auto-Unzip (raw zips -> Master List), three gated steps
(() => {
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
    if (!$('raw-panel')) return;

    const ui = {
        folders: $('raw-folders'), master: $('raw-master'), dnc: $('raw-dnc'), output: $('raw-output'),
        scan: $('raw-scan'), dry: $('raw-dry'), prod: $('raw-prod'),
        progressBox: $('raw-progress-box'), progress: $('raw-progress'), message: $('raw-message'),
        results: $('raw-results'), title: $('raw-results-title'), metrics: $('raw-metrics'),
        downloads: $('raw-downloads'), table: $('raw-table'),
        dryHint: $('raw-dry-hint'), prodHint: $('raw-prod-hint'),
    };
    const st = { scanJob: '', dryJob: '', inputsKey: '' };

    // uploads go to a server folder that is added to the list
    [['raw-upload', ui.folders], ['raw-master-upload', ui.master], ['raw-dnc-upload', ui.dnc]].forEach(([id, ta]) => {
        $(id).addEventListener('change', async (e) => {
            if (!e.target.files.length) return;
            const fd = new FormData();
            [...e.target.files].forEach((f) => fd.append('files', f));
            ui.message.textContent = `Uploading ${e.target.files.length} file(s)...`;
            ui.progressBox.classList.remove('hidden');
            const r = await fetch('/api/raw/upload', { method: 'POST', body: fd });
            const d = await r.json();
            if (!r.ok) { ui.message.textContent = `Upload failed: ${d.detail || r.status}`; return; }
            ta.value = (ta.value.trim() ? ta.value.trim() + '\n' : '') + d.path;
            ui.message.textContent = `Uploaded ${d.files.length} file(s).`;
            e.target.value = '';
            invalidate();
        });
    });

    const opts = () => ({
        keep_latest: $('raw-keep-latest').checked,
        standardize_companies: $('raw-std-co').checked,
        validate_phones: $('raw-phones').checked,
        drop_unusable: $('raw-drop').checked,
        dayfirst: $('raw-dayfirst').checked,
        dnc_action: $('raw-dnc-remove').checked ? 'remove' : 'flag',
        excel_copy: $('raw-xlsx').checked,
    });
    // The Excel copy only changes what production writes, so it never resets the dry run
    const inputsKey = () => {
        const { excel_copy: _xlsx, ...o } = opts();
        return JSON.stringify([ui.folders.value, ui.master.value, ui.dnc.value, o]);
    };
    // Enable each step only when the one before it is done, and say why when it isn't
    function refreshGates(busy = false) {
        const dryOk = !!st.dryJob && inputsKey() === st.inputsKey;
        ui.scan.disabled = busy;
        ui.dry.disabled = busy || !st.scanJob;
        ui.prod.disabled = busy || !dryOk;
        if (!dryOk) disarm();
        ui.dryHint.textContent = busy || st.scanJob ? '' : 'Run 01 Scan & Check first.';
        ui.prodHint.textContent = busy ? ''
            : dryOk ? 'Ready: uses the dry run above.'
            : st.dryJob ? 'Files or options changed since the dry run: run 02 again.'
            : 'Run 02 Dry run first. Production unlocks after it finishes.';
    }
    function invalidate() {
        if (inputsKey() !== st.inputsKey) st.dryJob = '';
        refreshGates();
    }
    document.querySelectorAll('#raw-panel textarea, #raw-panel input[type=checkbox]').forEach((n) =>
        n.addEventListener('change', invalidate));

    async function start(step) {
        window.ML2Zipper?.({ scan: ui.scan, dry_run: ui.dry, production: ui.prod }[step]);
        const fd = new FormData();
        fd.append('step', step);
        fd.append('raw', ui.folders.value);
        fd.append('master', ui.master.value);
        fd.append('dnc', ui.dnc.value);
        Object.entries(opts()).forEach(([k, v]) => fd.append(k, v));
        if (step === 'production') {
            fd.append('output_dir', ui.output.value);
            fd.append('dry_run_job', st.dryJob);
        }
        refreshGates(true);
        ui.progressBox.classList.remove('hidden');
        ui.progress.style.width = '0%';
        ui.message.textContent = 'Starting...';
        try {
            const r = await fetch('/api/raw/jobs', { method: 'POST', body: fd });
            const d = await r.json();
            if (!r.ok) throw new Error(d.detail || `Request failed (${r.status})`);
            const job = await poll(d.job_id);
            render(job);
            if (step === 'scan') { st.scanJob = job.id; st.dryJob = ''; }
            if (step === 'dry_run') { st.dryJob = job.id; st.inputsKey = inputsKey(); }
        } catch (e) {
            ui.message.textContent = `Error: ${e.message}`;
        } finally {
            refreshGates();
        }
    }

    async function poll(id) {
        for (;;) {
            const r = await fetch(`/api/raw/jobs/${id}`);
            const job = await r.json();
            ui.progress.style.width = `${Math.round(job.progress * 100)}%`;
            ui.message.textContent = job.message || job.status;
            if (job.status === 'done') return job;
            if (job.status === 'error') throw new Error(job.error);
            await new Promise((res) => setTimeout(res, 800));
        }
    }

    const metric = (label, value, tone) =>
        `<div class="metric-tile ${tone || ''}"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`;
    const n = (v) => (v ?? 0).toLocaleString();

    function render(job) {
        const res = job.result;
        ui.results.classList.remove('hidden');
        const dl = [`<a class="btn btn-secondary" href="/api/raw/jobs/${job.id}/file/report"><i class="fa-solid fa-file-excel"></i> <span>${job.step === 'scan' ? 'Audit report' : 'Run report'}</span></a>`];
        if (job.step === 'scan') {
            const t = res.totals;
            ui.title.textContent = '01 Scan & Check: read-only audit complete';
            ui.metrics.innerHTML = [
                metric('Folders', n(t.folders)), metric('Zips', n(t.zips), t.zip_errors ? 'warn' : ''),
                metric('Data files', n(t.files)), metric('OK', n(t.ok), 'ok'),
                metric('Warnings', n(t.warnings), t.warnings ? 'warn' : ''),
                metric('Errors (left out)', n(t.errors), t.errors ? 'warn' : 'ok'),
                metric('Rows', n(t.rows)), metric('Blank rows ignored', n(t.blank_rows)),
                metric('Contacts', n(t.contacts)),
                ...(t.master_files ? [metric('Master rows', n(t.master_rows))] : []),
                ...(t.dnc_files ? [metric('DNC list rows', n(t.dnc_rows))] : []),
            ].join('');
            ui.table.innerHTML = `<thead><tr><th>Status</th><th>File</th><th>Kind</th><th>Rows</th><th>Contacts</th><th>Dates</th><th>Notes</th></tr></thead><tbody>${
                res.files.map((f) => `<tr><td class="status-${esc(f.status)}">${esc(f.status)}</td><td>${esc(f.label)}</td><td>${esc(f.kind)}</td><td>${n(f.rows)}</td><td>${n(f.contacts)}</td><td>${esc(f.date_min)}${f.date_max && f.date_max !== f.date_min ? ' – ' + esc(f.date_max) : ''}</td><td>${esc(f.notes)}</td></tr>`).join('')}</tbody>`;
        } else {
            const s = res.summary;
            ui.title.textContent = job.step === 'production'
                ? '03 Production run complete: Master List written'
                : '02 Dry run complete: nothing was written';
            ui.metrics.innerHTML = [
                metric('Rows read', n(s.rows_read)),
                metric('Older records dropped', n(s.older_records_dropped)),
                metric('Duplicates merged', n(s.duplicates_merged)),
                metric('Unusable dropped', n(s.unusable_dropped)),
                metric('DNC flagged', n(s.dnc_flagged), s.dnc_flagged ? 'warn' : ''),
                metric('Company names standardized', n(s.company_names_standardized)),
                metric('Regions standardized', n(s.regions_standardized)),
                metric('Master List rows', n(s.master_list_rows), 'ok'),
                metric('Files left out', n(s.files_excluded), s.files_excluded ? 'warn' : ''),
                metric('Seconds', s.seconds),
            ].join('');
            const outs = res.outputs || {};
            if (outs.folder) {
                ui.title.textContent += ` to ${outs.folder}`;
                ['master_list', 'dnc_contacts', 'master_list_xlsx', 'manifest'].forEach((k) => {
                    if (outs[k]) dl.push(`<a class="btn btn-success" href="/api/raw/jobs/${job.id}/file/${k}"><i class="fa-solid fa-download"></i> <span>${k.replace(/_/g, ' ')}</span></a>`);
                });
            }
            const cols = res.columns;
            ui.table.innerHTML = `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${
                res.preview.map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join('')}</tr>`).join('')}</tbody>`;
        }
        ui.downloads.innerHTML = dl.join('');
    }

    ui.scan.addEventListener('click', () => start('scan'));
    ui.dry.addEventListener('click', () => start('dry_run'));
    // Two clicks instead of window.confirm(), which some embedded browsers block silently
    const prodLabel = ui.prod.querySelector('span');
    let armTimer = 0;
    function disarm() {
        clearTimeout(armTimer);
        armTimer = 0;
        ui.prod.classList.remove('armed');
        prodLabel.textContent = 'Run production';
    }
    ui.prod.addEventListener('click', () => {
        if (!armTimer) {
            const where = ui.output.value.trim() || './output';
            ui.prod.classList.add('armed');
            prodLabel.textContent = `Click again to write to ${where}`;
            ui.prodHint.textContent = 'A new folder is created; earlier runs are never overwritten.';
            armTimer = setTimeout(() => { disarm(); refreshGates(); }, 6000);
            return;
        }
        disarm();
        start('production');
    });
    refreshGates();
})();
