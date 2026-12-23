"""Admission limits for media parsing and processing in this web process."""
from shutil import disk_usage
from tempfile import gettempdir
from threading import Lock


MB = 1_000_000
DEFAULT_PROCESSING_MB = 7_000
MAX_PROCESSING_MB = 24_000
MAX_ACTIVE_UPLOADS = 2
DISK_RESERVE_BYTES = 512 * MB


class UploadProcessing:
    def __init__(self):
        self.lock = Lock()
        self.active = {}

    def acquire(self, account, request_bytes, budget_mb):
        # A conversion may hold the submitted file, a copy, and a converted file.
        reserved = 3 * request_bytes
        try:
            available = min(budget_mb * MB, disk_usage(gettempdir()).free - DISK_RESERVE_BYTES)
        except OSError:
            return False
        with self.lock:
            if (account in self.active or len(self.active) >= MAX_ACTIVE_UPLOADS
                    or sum(self.active.values()) + reserved > available):
                return False
            self.active[account] = reserved
            return True

    def release(self, account):
        with self.lock:
            self.active.pop(account, None)

    def status(self):
        with self.lock:
            return len(self.active), sum(self.active.values())
