"""Bounded in-process capacity check using an empty temporary database."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import secrets
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from werkzeug.security import generate_password_hash


PAGES = ("/", "/api/discovery", "/create-account/invite", "/status")


def sample(app, index):
    with app.test_client() as visitor:
        started = perf_counter()
        response = visitor.get(PAGES[index % len(PAGES)])
        return response.status_code, (perf_counter() - started) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=80)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not 4 <= args.requests <= 400 or not 1 <= args.workers <= 8:
        parser.error("Use 4–400 requests and 1–8 workers.")
    with TemporaryDirectory(prefix="nexovia-capacity-") as data:
        with patch.dict(os.environ, {
            "DATA_DIR": data,
            "LOCAL_DEV": "1",
            "SECRET_KEY": secrets.token_hex(32),
            "OWNER_PASSWORD_HASH": generate_password_hash(secrets.token_urlsafe(32)),
        }, clear=True):
            from portfolio_hub.vault_crypto import configuration
            os.environ.update(configuration())
            from app import app
            started = perf_counter()
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                results = list(pool.map(lambda index: sample(app, index), range(args.requests)))
            elapsed = perf_counter() - started
    status = Counter(code for code, _ in results)
    latencies = sorted(duration for _, duration in results)
    print(json.dumps({
        "requests": args.requests,
        "workers": args.workers,
        "responses_by_status": dict(sorted(status.items())),
        "requests_per_second": round(args.requests / elapsed, 1),
        "p95_ms": round(latencies[math.ceil(0.95 * len(latencies)) - 1], 1),
    }, indent=2))
    return any(code >= 400 for code in status)


if __name__ == "__main__":
    raise SystemExit(main())
