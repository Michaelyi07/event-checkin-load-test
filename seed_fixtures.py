"""Seed fixtures: reset DB, run alembic migrations happen out-of-band (see README),
seed 300 tickets and write the shared scan plan.

Usage: python seed_fixtures.py   (env: CHECKIN_BASE_URL, CHECKIN_DATABASE_URL, SCAN_PLAN_FILE)
"""

from __future__ import annotations

import json
import os
import random
import sys
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE_URL = os.environ.get("CHECKIN_BASE_URL", "http://127.0.0.1:8901")
SCAN_PLAN_FILE = os.environ.get(
    "SCAN_PLAN_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence", "scan_plan.json"),
)

TOTAL_CHECKINS = 300
CANCELLED = 6    # 2% of the 300 scans
DUPLICATES = 15  # 5% of the 300 scans
TOTAL_TICKETS = 285  # 279 valid (each scanned once, 15 of them also re-scanned) + 6 cancelled


def post(path: str) -> dict:
    req = urllib.request.Request(
        BASE_URL + path, data=b"", method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "seed-fixture/1.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def main() -> None:
    reset = post("/api/v1/test/reset")
    assert reset.get("ok"), reset
    seed = post("/api/v1/test/seed")
    assert seed["total"] == TOTAL_TICKETS and seed["cancelled"] == CANCELLED, seed

    valid = seed["valid_codes"]                      # 279 codes
    cancelled = seed["cancelled_codes"]              # 6 codes
    rng = random.Random(2975)
    duplicate_codes = sorted(rng.sample(valid, DUPLICATES))

    # First scan covers every ticket once (cancelled ones get rejected);
    # duplicate scans hit 15 valid tickets a second time (possibly racing the
    # first scan in the same second - the idempotency mechanism must hold).
    first_scan_codes = cancelled + valid             # 285 scans (6 rejected + 279 accepted)
    # 300 check-in scans total: 279 first + 15 duplicate + 6 cancelled; the 5%
    # duplicates and 2% cancelled are subsets of the 300 scans (order wording:
    # 300 次扫码签到，其中 5% 重复扫码、2% 使用已取消的票).
    plan = {
        "event_id": seed["event_id"],
        "total": seed["total"],
        "cancelled_count": len(cancelled),
        "cancelled_codes": cancelled,
        "valid_count": len(valid),
        "valid_codes": valid,
        "duplicate_codes": duplicate_codes,
        "first_scan_codes": first_scan_codes,
        "expected_checkin_requests": len(first_scan_codes) + len(duplicate_codes),
        "expected_check_in_records": len(valid),      # one live row per valid ticket
        "expected_interactions": len(valid),
    }
    os.makedirs(os.path.dirname(SCAN_PLAN_FILE), exist_ok=True)
    with open(SCAN_PLAN_FILE, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=1)
    print(
        f"seeded: total={plan['total']} cancelled={plan['cancelled_count']} "
        f"valid={plan['valid_count']} duplicates={len(duplicate_codes)} "
        f"requests={plan['expected_checkin_requests']} -> {SCAN_PLAN_FILE}"
    )


if __name__ == "__main__":
    main()
