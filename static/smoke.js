// MatchLink 2 — easter egg: after an EOC Break report downloads, it is smoke
// break time. A lit cigarette slides into the corner and smoke curls up the
// screen for a few seconds. Never blocks clicks.
(() => {
    const MS = 6500;
    let running = false;

    window.ML2SmokeBreak = () => {
        if (running) return;
        running = true;
        const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;

        const wrap = document.createElement('div');
        wrap.className = 'smoke-fx' + (reduced ? ' smoke-reduced' : '');
        wrap.setAttribute('aria-hidden', 'true');
        wrap.innerHTML = `
            <canvas class="smoke-canvas"></canvas>
            <div class="smoke-cig"><span class="ember"></span><span class="ash"></span><span class="paper"></span><span class="filter"></span></div>
            <div class="smoke-note">EOC Break: campaign closed, take five.</div>`;
        document.body.appendChild(wrap);
        requestAnimationFrame(() => wrap.classList.add('smoke-in'));

        let stopSmoke = () => {};
        if (!reduced) stopSmoke = smoke(wrap.querySelector('.smoke-canvas'), wrap.querySelector('.ember'));
        setTimeout(() => wrap.classList.add('smoke-out'), MS - 900);
        setTimeout(() => { stopSmoke(); wrap.remove(); running = false; }, MS);
    };

    function smoke(canvas, ember) {
        const c = canvas.getContext('2d');
        const dpr = devicePixelRatio || 1;
        const fit = () => { canvas.width = innerWidth * dpr; canvas.height = innerHeight * dpr; };
        fit();
        addEventListener('resize', fit);
        const parts = [];
        const start = performance.now();
        let last = start;
        let owed = 0; // particles due, released by time so slow frames still smoke
        let raf = 0;
        const frame = (now) => {
            const dt = Math.min(0.1, (now - last) / 1000);
            last = now;
            const t = (now - start) / 1000;
            const r = ember.getBoundingClientRect();
            const ex = (r.left + r.width / 2) * dpr;
            const ey = (r.top + r.height / 2) * dpr;
            // puffs: heavier smoke at 1.2 s and 3.4 s, a thin wisp otherwise
            const puff = Math.exp(-(((t - 1.2) / 0.35) ** 2)) + Math.exp(-(((t - 3.4) / 0.35) ** 2));
            const emitting = t > 0.5 && t < (MS - 1400) / 1000;
            owed += emitting ? (24 + puff * 110) * dt : 0;
            const n = Math.floor(owed);
            owed -= n;
            for (let i = 0; i < n; i++) {
                parts.push({
                    x: ex + (Math.random() - 0.5) * 4 * dpr, y: ey,
                    vx: (Math.random() - 0.5) * 16 * dpr, vy: -(48 + Math.random() * 36 + puff * 55) * dpr,
                    r: (4 + Math.random() * 3) * dpr, life: 0, max: 3.8 + Math.random() * 2.4,
                    phase: Math.random() * Math.PI * 2, a: 0.075 + puff * 0.05,
                });
            }
            c.clearRect(0, 0, canvas.width, canvas.height);
            for (let i = parts.length - 1; i >= 0; i--) {
                const p = parts[i];
                p.life += dt;
                if (p.life > p.max) { parts.splice(i, 1); continue; }
                const k = p.life / p.max;
                // curl: sideways drift that grows as the smoke rises
                p.x += (p.vx + Math.sin(p.phase + p.life * 1.8) * 46 * dpr * k) * dt;
                p.y += p.vy * dt;
                p.vy *= 0.997;
                p.r += 15 * dpr * dt;
                const alpha = p.a * (1 - k) * Math.min(1, p.life * 4);
                const g = c.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r);
                g.addColorStop(0, `rgba(225, 228, 235, ${alpha})`);
                g.addColorStop(1, 'rgba(225, 228, 235, 0)');
                c.fillStyle = g;
                c.beginPath(); c.arc(p.x, p.y, p.r, 0, Math.PI * 2); c.fill();
            }
            raf = requestAnimationFrame(frame);
        };
        raf = requestAnimationFrame(frame);
        return () => { cancelAnimationFrame(raf); removeEventListener('resize', fit); };
    }
})();
