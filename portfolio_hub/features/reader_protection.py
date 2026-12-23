"""Admission limits for public account requests and expensive authentication work."""
from collections import OrderedDict
from threading import BoundedSemaphore, Lock
from time import monotonic

from flask import session

from portfolio_hub.web.traffic import client_address

from .owner_guard import digest


PUBLIC_ACCOUNT_LIMIT = 25


class ReaderProtection:
    limits = {"rotate": (10, 900), "signup": (10, 900), "login": (30, 60), "activate": (12, 60)}
    max_sources = 4096

    def __init__(self):
        self.windows = {action: OrderedDict() for action in self.limits}
        self.lock = Lock()
        self.password_checks = BoundedSemaphore(2)
        self.activation_emails = BoundedSemaphore(2)
        self.activations = BoundedSemaphore(1)

    def retry_after(self, action):
        allowance, duration = self.limits[action]
        # Behind an unverified proxy, never count the shared peer as every visitor.
        identity = client_address() or session.get("csrf") or "unidentified"
        key = digest("reader-admission", identity)
        now = monotonic()
        with self.lock:
            windows = self.windows[action]
            while windows and next(iter(windows.values()))[0] <= now:
                windows.popitem(last=False)
            entry = windows.get(key)
            if entry is None and len(windows) >= self.max_sources:
                return min(5, duration)
            until, count = entry or (now + duration, 0)
            if count >= allowance:
                return max(1, int(until - now) + 1)
            windows[key] = (until, count + 1)
        return None


def retry(message, delay):
    return message, 429, {"Retry-After": str(delay)}
