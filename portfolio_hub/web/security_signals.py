"""Private, aggregated counters for existing security signals."""
import json
import time
from contextlib import closing
from threading import Lock


LABELS = {
    'flood_pause': 'Suspected DDoS pauses',
    'flood_persisted': 'Pauses with continued high traffic',
    'flood_block': 'Requests blocked during suspected DDoS',
    'overload': 'Overload protection activations',
    'rate_limit': 'Requests stopped by API rate limits',
    'owner_password': 'Failed owner password checks',
    'owner_mfa': 'Failed owner two-factor checks',
    'account_mfa': 'Failed account two-factor checks',
    'cross_site': 'Cross-site submissions rejected',
    'api_denied': 'API access or permission denied',
}
KEY = 'security_signal_daily'
DAY = 86400
WINDOW = 30


class SecuritySignals:
    def __init__(self, connect):
        self.connect = connect
        self.lock = Lock()
        self.pending = {}

    def record(self, category):
        if category not in LABELS:
            raise ValueError('Unknown security signal')
        now = int(time.time())
        today = now // DAY
        with self.lock:
            day = self.pending.setdefault(str(today), {})
            total, last = day.get(category, (0, 0))
            day[category] = (total + 1, max(now, last))
            for date in tuple(self.pending):
                if int(date) <= today - WINDOW:
                    del self.pending[date]

    def flush(self):
        with self.lock:
            if not self.pending:
                return
            batch, self.pending = self.pending, {}
        try:
            with closing(self.connect()) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                history = self.history(conn)
                for day, categories in batch.items():
                    saved = history.setdefault(day, {})
                    for category, (count, last) in categories.items():
                        previous, last_saved = saved.get(category, (0, 0))
                        saved[category] = (previous + count, max(last, last_saved))
                conn.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (KEY, json.dumps(history)))
        except Exception:
            with self.lock:
                for day, categories in batch.items():
                    saved = self.pending.setdefault(day, {})
                    for category, (count, last) in categories.items():
                        previous, last_saved = saved.get(category, (0, 0))
                        saved[category] = (previous + count, max(last, last_saved))
            raise

    def history(self, conn):
        row = conn.execute('SELECT value FROM state WHERE name=?', (KEY,)).fetchone()
        cutoff = int(time.time()) // DAY - WINDOW
        return {day: values for day, values in json.loads(row[0]).items() if int(day) > cutoff} if row else {}

    def summary(self, conn):
        history = self.history(conn)
        rows = []
        for category, label in LABELS.items():
            counts = [day[category] for day in history.values() if category in day]
            latest = max((at for _, at in counts), default=0)
            rows.append(dict(label=label, count=sum(total for total, _ in counts),
                             latest=time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(latest)) if latest else '—'))
        return rows
