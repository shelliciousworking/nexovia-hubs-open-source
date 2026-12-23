(() => {
    'use strict';

    const panel = document.querySelector('[data-traffic-watch]');
    if (!panel) return;

    const state = panel.querySelector('[data-watch-state]');
    const health = panel.querySelector('[data-watch-health]');
    const episode = panel.querySelector('[data-watch-episode]');
    const vault = document.querySelector('#vault-usage');
    const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
    const timestamp = new Intl.DateTimeFormat(undefined, {dateStyle: 'medium', timeStyle: 'medium'});
    const labels = {
        measuring: 'Paused · measuring requests that continue to arrive',
        continuing: 'Paused · high public traffic is continuing',
        settling: 'Paused · public traffic is settling',
        ended: 'Most recent automatic pause has ended',
    };
    let timer;
    let active = false;

    function renderVault(data) {
        const bytes = size => {
            const unit = Math.min(4, Math.floor(Math.log10(Math.max(1, size)) / 3));
            return number.format(size / (1000 ** unit)) + ' ' + ['B', 'KB', 'MB', 'GB', 'TB'][unit];
        };
        const cost = value => value > 0 && value < 0.0001 ? '< $0.0001' : '$' + value.toFixed(4);
        const totals = (period, key) => number.format(period[key + 's']) + ' · ' + bytes(period[key + '_bytes']);
        const values = {
            requests: number.format(data.requests),
            records: number.format(data.records), stored: bytes(data.stored_bytes),
            uploads: totals(data.today, 'upload'), downloads: totals(data.today, 'download'),
            in: totals(data.month, 'upload'), out: totals(data.month, 'download'),
            storage: cost(data.storage_usd), transfer: cost(data.transfer_usd)
        };
        vault.querySelectorAll('[data-vault]').forEach(field => { field.textContent = values[field.dataset.vault]; });
        vault.querySelector('[data-vault-health]').textContent = 'Updated ' + timestamp.format(new Date());
    }

    function showValue(key, value) {
        const field = panel.querySelector('[data-watch-value="' + key + '"]');
        field.textContent = Number.isFinite(value) ? number.format(value) + (key === 'blocked' ? '' : ' / sec') : '—';
    }

    async function refresh() {
        clearTimeout(timer);
        if (document.hidden || active) return;
        active = true;
        try {
            const response = await fetch('/api/server-monitor?after=' + Number.MAX_SAFE_INTEGER + (vault ? '&vault=1' : ''), {
                cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(7000)
            });
            if (!response.ok) throw new Error('Measurements unavailable');
            const {latest, locked, reason, trend, traffic_watch: watch, vault: totals, scan_required} = await response.json();
            const scanner = document.querySelector('[data-scanner-state]');
            if (scanner && typeof scan_required === 'boolean') scanner.textContent = scan_required
                ? 'Required · uploads wait for a clean scanner response.' : 'Off · no malware scanner is required.';
            if (vault && totals) renderVault(totals);
            const message = reason==='restart_review'?'Activity is paused after a restart. Owner approval is required.':(locked && watch?.state === 'ended' ? 'Fixed overload protection is active' : labels[watch?.state])
                || (locked ? 'Fixed overload protection is active' : 'No automatic traffic pause recorded since restart');
            if (state.textContent !== message) state.textContent = message;
            health.textContent = latest ? 'Last server measurement · ' + timestamp.format(latest.at * 1000) : 'Waiting for the first measurement.';
            for (const key of ['public_incoming', 'rejected', 'status_checks', 'assets']) showValue(key, latest?.[key]);
            panel.querySelector('[data-watch-trend]').textContent = !trend ? 'Waiting for enough measurements for a traffic trend.'
                : trend.rising ? 'Public traffic is rising faster than the earlier baseline. Review alongside server load.'
                : 'No sustained growth above the earlier baseline.';
            episode.hidden = !watch;
            if (watch) {
                for (const key of ['initial_rate', 'pause_rate', 'blocked']) showValue(key, watch[key]);
                panel.querySelector('[data-watch-times]').textContent = 'Started ' + timestamp.format(watch.started_at * 1000)
                    + (watch.ended_at ? ' · Ended ' + timestamp.format(watch.ended_at * 1000) : '');
                panel.querySelector('[data-watch-observation]').textContent = watch.sustained_observed
                    ? 'High public traffic continued after the pause began.' : 'Sustained high traffic has not been observed during this pause.';
            }
        } catch {
            if (vault) vault.querySelector('[data-vault-health]').textContent = 'Vault totals unavailable. Previous values may be stale.';
            health.textContent = 'Live measurements are unavailable. Displayed values may be out of date.';
        } finally {
            active = false;
            if (!document.hidden) timer = setTimeout(refresh, 5000);
        }
    }

    document.addEventListener('visibilitychange', refresh);
    refresh();
})();
