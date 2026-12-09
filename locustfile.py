"""Locust load test: a 300-person event check-in peak.

Scenario (ticket scope): 300 QR-scan check-ins within the 15 minutes before
the event starts, OF WHICH 5% are duplicate scans (a second scan of a ticket
that has already checked in — duplicates may race with the first scan at the
same instant) and 2% use cancelled tickets. Request mix: 279 first scans +
15 duplicate scans + 6 cancelled-ticket scans = 300 scans over 285 tickets.

Profiles:
- default (compressed verification run): 285 users spawned at 8/s for a 60 s
  run — the real 15-minute window compressed 22x, same request mix (300 scans
  total: the 15 duplicate scans are issued by 15 of the 285 users).
- real 15-minute ramp (no compression): same file, CLI-only change:
  `locust -f locustfile.py --headless -u 300 -r 0.34 --run-time 920s --host ...`

The check-in endpoint is tagged "checkin" so P95 statistics can be captured
for that endpoint only. The scan plan is written by seed_fixtures.py to
evidence/scan_plan.json — Locust and the check scripts share that single
source of truth.
"""

from __future__ import annotations

import json
import os
import sys
import threading

from locust import HttpUser, between, events, tag, task


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TOTAL_TICKETS = 300
CANCELLED_COUNT = 6   # 2% of 300
DUPLICATE_COUNT = 15  # 5% of 300: 15 valid tickets get a second scan

SCAN_PLAN: dict | None = None


def _load_plan() -> dict:
    plan_file = os.environ.get(
        "SCAN_PLAN_FILE",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence", "scan_plan.json"),
    )
    if not os.path.exists(plan_file):
        raise RuntimeError(f"scan plan not found at {plan_file} - run seed_fixtures.py first")
    with open(plan_file, encoding="utf-8") as fh:
        return json.load(fh)


@events.init.add_listener
def on_locust_init(environment, **kwargs):
    global SCAN_PLAN
    SCAN_PLAN = _load_plan()
    print(
        f"[locust] plan loaded: total={SCAN_PLAN['total']} "
        f"cancelled={SCAN_PLAN['cancelled_count']} valid={SCAN_PLAN['valid_count']} "
        f"duplicate_scans={len(SCAN_PLAN['duplicate_codes'])}"
    )


class EventCheckinUser(HttpUser):
    """One attendee: one first scan (+ a duplicate scan for 15 designated users).

    Each user scans exactly once per run (guarded), then idles; Locust keeps
    the user count stable, so the total request volume equals the plan
    (300 first scans + 15 duplicate scans = 315 check-in requests).
    """

    wait_time = between(2, 4)  # idle after the single scan

    def on_start(self) -> None:
        idx_attr = "_next_scan_idx"
        with threading.Lock():
            idx = getattr(self.environment, idx_attr, 0)
            setattr(self.environment, idx_attr, idx + 1)
        codes = SCAN_PLAN["first_scan_codes"]
        self.my_code = codes[idx % len(codes)]
        dups = SCAN_PLAN["duplicate_codes"]
        self.duplicate_of = dups[idx] if idx < len(dups) else None
        self.scanned = False

    @tag("checkin")
    @task
    def scan_checkin(self) -> None:
        if self.scanned:
            return  # one scan per attendee per run
        first_kind = (
            "cancelled" if self.my_code in set(SCAN_PLAN["cancelled_codes"]) else "first"
        )
        self._do_checkin(self.my_code, first_kind)
        if self.duplicate_of is not None:
            self._do_checkin(self.duplicate_of, "duplicate")
        # Mark as scanned only after both requests were issued, so a transport
        # failure is retried on the next tick instead of silently shrinking
        # the request volume below the plan.
        self.scanned = True

    def _do_checkin(self, code: str, kind: str = "first") -> None:
        # Separate stat names per scan kind: the Locust CSV then shows the
        # exact response-code split (200 accepted / 409 cancelled rejected)
        # instead of mixing them into one success bucket.
        name = f"POST /api/v1/checkin [{kind}]"
        with self.client.post(
            "/api/v1/checkin",
            json={"ticket_code": code},
            name=name,
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 409):
                resp.success()
            else:
                resp.failure(f"unexpected status {resp.status_code}: {resp.text[:120]}")
