(() => {
    const rail = document.getElementById('sponsor-rail');
    const strip = document.getElementById('discover-sponsors');
    const pause = document.getElementById('sponsor-pause');
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    let enabled = !motion.matches;
    let interactionUntil = 0;
    let position = 0;
    let previous = 0;
    let animation = 0;
    let signature = '';
    function syncPause() {
        pause.setAttribute('aria-pressed', String(!enabled));
        pause.textContent = enabled ? 'Pause' : 'Play';
    }
    function animate(now) {
        animation = 0;
        if (strip.hidden || !enabled) return;
        const max = rail.scrollWidth - rail.clientWidth;
        const elapsed = Math.min(60, now - (previous || now));
        previous = now;
        if (max > 1 && !document.hidden && document.getElementById('hub-view').getClientRects().length &&
            now > interactionUntil && !rail.matches(':hover,:focus-within')) {
            if (Math.abs(position - rail.scrollLeft) > 2) position = rail.scrollLeft;
            position += elapsed * 0.018;
            rail.scrollLeft = position >= max ? (position = 0) : position;
        }
        animation = requestAnimationFrame(animate);
    }
    function start() {
        if (!animation && enabled && !strip.hidden) {
            previous = 0;
            animation = requestAnimationFrame(animate);
        }
    }
    function pauseAfterInteraction() {
        interactionUntil = performance.now() + 3500;
    }
    motion.addEventListener('change', () => { enabled = !motion.matches; syncPause(); start(); });
    pause.onclick = () => { enabled = !enabled; syncPause(); start(); };
    rail.addEventListener('pointerdown', pauseAfterInteraction);
    rail.addEventListener('wheel', pauseAfterInteraction, {passive: true});
    rail.addEventListener('keydown', pauseAfterInteraction);
    for (const control of strip.querySelectorAll('[data-sponsor-step]')) {
        control.onclick = () => {
            pauseAfterInteraction();
            const direction = Number(control.dataset.sponsorStep);
            const end = rail.scrollWidth - rail.clientWidth;
            const target = direction > 0 && rail.scrollLeft >= end - 2 ? 0
                : direction < 0 && rail.scrollLeft <= 2 ? end : rail.scrollLeft + direction * 180;
            rail.scrollTo({left: target, behavior: motion.matches ? 'instant' : 'smooth'});
        };
    }
    window.renderSponsors = items => {
        const next = JSON.stringify(items);
        if (next === signature) return;
        signature = next;
        rail.replaceChildren(...items.map(item => {
            const node = document.createElement(item.url ? 'a' : 'span');
            node.className = 'sponsor-name';
            node.textContent = item.name;
            if (item.url) {
                node.href = item.url;
                node.target = '_blank';
                node.rel = 'noopener noreferrer sponsored';
            }
            return node;
        }));
        strip.hidden = !items.length;
        syncPause();
        start();
    };
})();
