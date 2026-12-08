// MatchLink 2 — easter egg: copying or downloading the "Domain Expansion"
// Gem prompt (or clicking its title) opens a domain. Plays the clip at
// static/sfx/domain_expansion.mp3 if there is one (the domain stays open until
// it ends); otherwise a sound made in the browser (Web Audio + speech).
(() => {
    const GEM_ID = 'domain_expansion';
    const DURATION = 4600;
    let active = false;
    let customSfx = null; // null = not checked yet, false = none, string = url

    const list = document.getElementById('gems-list');
    if (!list) return;

    list.addEventListener('click', (e) => {
        const card = e.target.closest(`.gem-card[data-id="${GEM_ID}"]`);
        if (!card) return;
        if (e.target.closest('.gem-copy, .gem-dl, h3')) expand(e.clientX, e.clientY);
    });

    async function hasCustomSfx() {
        if (customSfx === null) {
            try {
                const r = await fetch('/api/gems-sfx');
                customSfx = (r.ok && (await r.json()).url) || false;
            } catch { customSfx = false; }
        }
        return customSfx;
    }

    // ------------------------------------------------------------ sound --

    function noiseBuffer(ctx, seconds) {
        const b = ctx.createBuffer(1, ctx.sampleRate * seconds, ctx.sampleRate);
        const d = b.getChannelData(0);
        for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
        return b;
    }

    function reverb(ctx, seconds = 3.2) {
        const len = ctx.sampleRate * seconds;
        const b = ctx.createBuffer(2, len, ctx.sampleRate);
        for (let c = 0; c < 2; c++) {
            const d = b.getChannelData(c);
            for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / len) ** 2.5;
        }
        const conv = ctx.createConvolver();
        conv.buffer = b;
        return conv;
    }

    function synth() {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        const ctx = new AC();
        const t0 = ctx.currentTime + 0.02;
        const out = ctx.createDynamicsCompressor();
        out.connect(ctx.destination);
        const dry = ctx.createGain(); dry.gain.value = 0.8; dry.connect(out);
        const wet = ctx.createGain(); wet.gain.value = 0.55;
        const rv = reverb(ctx); rv.connect(wet); wet.connect(out);
        const send = (node) => { node.connect(dry); node.connect(rv); };

        const env = (g, t, peak, attack, decay) => {
            g.gain.setValueAtTime(0.0001, t);
            g.gain.exponentialRampToValueAtTime(peak, t + attack);
            g.gain.exponentialRampToValueAtTime(0.0001, t + attack + decay);
        };

        // 1. the hand sign: a sharp snap
        const snap = ctx.createBufferSource(); snap.buffer = noiseBuffer(ctx, 0.2);
        const hp = ctx.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 1800;
        const sg = ctx.createGain(); env(sg, t0, 0.9, 0.003, 0.09);
        snap.connect(hp); hp.connect(sg); send(sg); snap.start(t0); snap.stop(t0 + 0.2);

        // 2. sub boom as the barrier closes
        const boom = (t, from, to, peak, decay) => {
            const o = ctx.createOscillator(); o.type = 'sine';
            o.frequency.setValueAtTime(from, t);
            o.frequency.exponentialRampToValueAtTime(to, t + decay);
            const g = ctx.createGain(); env(g, t, peak, 0.01, decay);
            o.connect(g); g.connect(dry); o.start(t); o.stop(t + decay + 0.1);
        };
        boom(t0 + 0.05, 110, 32, 0.9, 1.4);

        // 3. rising whoosh into the void
        const wh = ctx.createBufferSource(); wh.buffer = noiseBuffer(ctx, 1.6);
        const bp = ctx.createBiquadFilter(); bp.type = 'bandpass'; bp.Q.value = 2.5;
        bp.frequency.setValueAtTime(180, t0 + 0.1);
        bp.frequency.exponentialRampToValueAtTime(4200, t0 + 1.45);
        const wg = ctx.createGain();
        wg.gain.setValueAtTime(0.0001, t0 + 0.1);
        wg.gain.exponentialRampToValueAtTime(0.5, t0 + 1.35);
        wg.gain.exponentialRampToValueAtTime(0.0001, t0 + 1.55);
        wh.connect(bp); bp.connect(wg); send(wg); wh.start(t0 + 0.1); wh.stop(t0 + 1.6);

        // 4. the void opens: second boom + infinite shimmer chord
        const hit = t0 + 1.5;
        boom(hit, 70, 28, 1.0, 2.2);
        [261.63, 392.0, 523.25, 783.99, 1046.5, 1567.98].forEach((f, i) => {
            const o = ctx.createOscillator(); o.type = i % 2 ? 'triangle' : 'sine';
            o.frequency.value = f; o.detune.value = (i - 2.5) * 4;
            const g = ctx.createGain(); env(g, hit + i * 0.03, 0.12, 0.04, 3.0);
            o.connect(g); send(g); o.start(hit); o.stop(hit + 3.3);
        });
        // glassy ping
        const p = ctx.createOscillator(); p.type = 'sine'; p.frequency.value = 2637;
        const pg = ctx.createGain(); env(pg, hit + 0.12, 0.18, 0.005, 1.8);
        p.connect(pg); send(pg); p.start(hit + 0.1); p.stop(hit + 2.2);

        // 5. low drone under the domain
        [55, 82.41].forEach((f) => {
            const o = ctx.createOscillator(); o.type = 'sawtooth'; o.frequency.value = f;
            const lp = ctx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 240;
            const g = ctx.createGain();
            g.gain.setValueAtTime(0.0001, hit);
            g.gain.exponentialRampToValueAtTime(0.09, hit + 0.6);
            g.gain.exponentialRampToValueAtTime(0.0001, hit + 3.0);
            o.connect(lp); lp.connect(g); send(g); o.start(hit); o.stop(hit + 3.1);
        });
        setTimeout(() => ctx.close(), DURATION + 1500);
    }

    function speak() {
        if (!('speechSynthesis' in window)) return;
        const voices = speechSynthesis.getVoices();
        const ja = voices.find((v) => /^ja/i.test(v.lang));
        const en = voices.find((v) => /^en/i.test(v.lang) && /male|david|daniel|guy|mark/i.test(v.name))
            || voices.find((v) => /^en/i.test(v.lang));
        const say = (text, voice, delay, opts = {}) => setTimeout(() => {
            const u = new SpeechSynthesisUtterance(text);
            if (voice) { u.voice = voice; u.lang = voice.lang; }
            u.rate = opts.rate ?? 0.82; u.pitch = opts.pitch ?? 0.55; u.volume = 1;
            speechSynthesis.speak(u);
        }, delay);
        speechSynthesis.cancel();
        if (ja) {
            say('領域展開', ja, 250);
            say('無量空処', ja, 1650, { rate: 0.75 });
        } else {
            say('Domain Expansion.', en, 250);
            say('Unlimited Domain.', en, 1650, { rate: 0.78 });
        }
    }

    // ------------------------------------------------------------ visuals --

    function starfield(canvas, reduced) {
        const c = canvas.getContext('2d');
        const resize = () => { canvas.width = innerWidth * devicePixelRatio; canvas.height = innerHeight * devicePixelRatio; };
        resize();
        const stars = Array.from({ length: reduced ? 0 : 420 }, () => ({
            a: Math.random() * Math.PI * 2, r: Math.random() * 0.05, s: 0.002 + Math.random() * 0.012,
            hue: 190 + Math.random() * 90,
        }));
        let raf = 0;
        const start = performance.now();
        const frame = (now) => {
            const w = canvas.width, h = canvas.height, cx = w / 2, cy = h / 2;
            const t = (now - start) / 1000;
            c.fillStyle = 'rgba(2, 3, 12, 0.28)';
            c.fillRect(0, 0, w, h);
            const R = Math.hypot(cx, cy);
            for (const st of stars) {
                const prev = st.r;
                st.r += st.s * (1 + t * 1.5);
                if (st.r > 1.1) { st.r = Math.random() * 0.02; continue; }
                const x1 = cx + Math.cos(st.a) * prev * R, y1 = cy + Math.sin(st.a) * prev * R;
                const x2 = cx + Math.cos(st.a) * st.r * R, y2 = cy + Math.sin(st.a) * st.r * R;
                c.strokeStyle = `hsla(${st.hue}, 100%, ${70 + st.r * 25}%, ${Math.min(1, st.r * 2.2)})`;
                c.lineWidth = (0.6 + st.r * 2.6) * devicePixelRatio;
                c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.stroke();
            }
            raf = requestAnimationFrame(frame);
        };
        raf = requestAnimationFrame(frame);
        addEventListener('resize', resize);
        return () => { cancelAnimationFrame(raf); removeEventListener('resize', resize); };
    }

    async function expand(x, y) {
        if (active) return;
        active = true;
        const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
        const ov = document.createElement('div');
        ov.className = 'de-overlay' + (reduced ? ' de-reduced' : '');
        ov.style.setProperty('--de-x', `${x || innerWidth / 2}px`);
        ov.style.setProperty('--de-y', `${y || innerHeight / 2}px`);
        ov.setAttribute('role', 'dialog');
        ov.setAttribute('aria-label', 'Domain Expansion');
        ov.innerHTML = `
            <canvas class="de-stars"></canvas>
            <div class="de-rings"><i></i><i></i><i></i><i></i></div>
            <div class="de-orb"></div>
            <div class="de-text">
                <div class="de-kanji">領域展開</div>
                <div class="de-title">DOMAIN EXPANSION</div>
                <div class="de-sub"><span>無量空処</span> Unlimited Domain</div>
            </div>
            <div class="de-hint">click or Esc to close</div>`;
        document.body.appendChild(ov);
        const stop = starfield(ov.querySelector('.de-stars'), reduced);

        let closed = false;
        let clip = null;
        const close = () => {
            if (closed) return;
            closed = true;
            ov.classList.add('de-out');
            removeEventListener('keydown', onKey);
            if (clip) {  // fade the clip out with the overlay
                const fade = setInterval(() => {
                    clip.volume = Math.max(0, clip.volume - 0.15);
                    if (clip.volume === 0) { clip.pause(); clearInterval(fade); }
                }, 80);
            }
            setTimeout(() => { stop(); ov.remove(); active = false; }, 600);
        };
        const onKey = (e) => { if (e.key === 'Escape') close(); };
        ov.addEventListener('click', close);
        addEventListener('keydown', onKey);
        requestAnimationFrame(() => ov.classList.add('de-in'));

        const sfx = await hasCustomSfx();
        if (sfx) {
            // your clip: the domain stays open until it ends
            clip = new Audio(sfx);
            clip.volume = 0.9;
            clip.addEventListener('ended', close);
            clip.play().catch(() => setTimeout(close, DURATION));
            setTimeout(close, Math.max(DURATION, 15000)); // safety net
        } else {
            try { synth(); } catch { /* audio is optional */ }
            speak();
            setTimeout(close, DURATION);
        }
    }

    hasCustomSfx(); // look it up early so the clip starts right on click

    // speech voices load late in some browsers
    if ('speechSynthesis' in window) speechSynthesis.getVoices();
})();
