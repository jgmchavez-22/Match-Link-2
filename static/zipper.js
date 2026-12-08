// MatchLink 2 — easter egg: every Auto-Unzip run (scan, dry run, production)
// starts with a zip sound and a zipper pulled open across the screen at the
// button that was clicked. Sound: static/sfx/zipper.mp3.
(() => {
    const SRC = '/static/sfx/zipper.mp3';
    const MS = 850; // the clip is 0.84 s
    const base = new Audio(SRC);
    base.preload = 'auto';

    window.ML2Zipper = (anchor) => {
        const s = base.cloneNode();
        s.volume = 0.9;
        s.play().catch(() => {});

        if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        const r = anchor ? anchor.getBoundingClientRect() : null;
        const y = r ? r.top + r.height / 2 : innerHeight / 2;
        const z = document.createElement('div');
        z.className = 'zip-fx';
        z.style.top = `${Math.round(y)}px`;
        z.style.setProperty('--zip-ms', `${MS}ms`);
        z.setAttribute('aria-hidden', 'true');
        z.innerHTML = `
            <div class="zip-closed"></div>
            <div class="zip-open zip-top"></div>
            <div class="zip-open zip-bottom"></div>
            <div class="zip-slider"><i></i></div>`;
        document.body.appendChild(z);
        setTimeout(() => z.classList.add('zip-done'), MS + 80);
        setTimeout(() => z.remove(), MS + 500);
    };
})();
