(() => {
    'use strict';

    const outage = document.querySelector('[data-traffic-outage]');
    let dialog = null;
    let timer;
    let checking = false;
    let revision = 0;
    let paused = Boolean(outage);

    function showPause(suspected) {
        paused = true;
        if (outage) return;
        if (!dialog) {
            dialog = document.createElement('dialog');
            dialog.className = 'traffic-pause-dialog';
            dialog.setAttribute('aria-labelledby', 'traffic-pause-title');
            dialog.setAttribute('aria-describedby', 'traffic-pause-detail');
            dialog.innerHTML = '<h2 id="traffic-pause-title">Activity is temporarily paused</h2>'
                + '<p id="traffic-pause-detail"></p>'
                + '<p>This pause does not sign you out. Keep this page open to continue when traffic settles.</p>';
            dialog.addEventListener('cancel', event => event.preventDefault());
            document.body.append(dialog);
        }
        dialog.querySelector('#traffic-pause-detail').textContent = suspected
            ? 'We detected unusual traffic that could be a DDoS attack.'
            : 'Nexovia Hub is experiencing unusually heavy traffic.';
        if (!dialog.open) dialog.showModal();
    }

    async function checkTraffic() {
        clearTimeout(timer);
        if (document.hidden || checking) return;
        checking = true;
        const before = revision;
        try {
            const response = await fetch('/traffic-status', {
                cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(7000)
            });
            if (!response.ok) return;
            const state = await response.json();
            if (before !== revision || typeof state.paused !== 'boolean') return;
            if (state.paused) {
                showPause(state.suspected);
                return;
            }
            if (outage?.hasAttribute('data-traffic-retry')) {
                // A failed navigation can be retried as a GET. Never resend form data.
                location.replace(location.href);
                return;
            }
            if (outage && paused) {
                outage.querySelector('p').textContent = 'The traffic pause has ended. Return to Nexovia Hub to continue.';
            }
            const wasPaused = paused;
            paused = false;
            if (dialog?.open) dialog.close();
            if (wasPaused) window.dispatchEvent(new Event('nexovia:traffic-resumed'));
        } catch {
            // A network or edge error cannot confirm that restrictions ended.
        } finally {
            checking = false;
            if (!document.hidden) {
                timer = setTimeout(checkTraffic, (paused ? 9000 : 24000) + Math.random() * 5000);
            }
        }
    }

    window.NexoviaTraffic = {
        get paused() { return paused; },
        show(reason) {
            revision++;
            showPause(reason === 'suspected_flood');
        },
    };
    document.addEventListener('visibilitychange', checkTraffic);
    document.addEventListener('freeze', () => clearTimeout(timer));
    checkTraffic();
})();
