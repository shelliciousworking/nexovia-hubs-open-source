"""Scheduled expiry of a published copy of a dropped portfolio."""
import time


DROP_WINDOW_SECONDS = 24 * 60 * 60


def deadline(portfolio):
    value = portfolio.get('offlineAt')
    if portfolio.get('status') == 'dropped' and type(value) is int and value > 0:
        return value
    return None


def is_live(portfolio, now=None):
    offline_at = deadline(portfolio)
    return offline_at is None or offline_at > (time.time() if now is None else now)


def stamp(portfolio, previous, now):
    # Draft data can carry arbitrary metadata. Only reuse a server-stored deadline.
    portfolio.pop('offlineAt', None)
    if portfolio.get('status') == 'dropped':
        portfolio['offlineAt'] = deadline(previous or {}) or int(now) + DROP_WINDOW_SECONDS
