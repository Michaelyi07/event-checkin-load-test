"""AC2 check: all cancelled tickets are rejected.

Two layers of evidence:
1. Replay: every cancelled ticket code is scanned again right now against the
   check-in API (safe: the endpoint writes nothing for cancelled tickets) and
   MUST answer HTTP 409 with code "cancelled_ticket" — direct response-level
   evidence, independent of the Locust run.
2. Database: zero live check-in rows and zero interaction rows for every
   cancelled ticket.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from common import fetchone, load_plan

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE_URL = os.environ["CHECKIN_BASE_URL"]  # required, env-only per conventions


def scan(code: str) -> tuple[int, dict | str]:
    req = urllib.request.Request(
        BASE_URL + "/api/v1/checkin",
        data=json.dumps({"ticket_code": code}).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "ac2-check/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, e.read().decode(errors="replace")


def main() -> int:
    plan_path = os.environ.get(
        "SCAN_PLAN_FILE",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evidence", "scan_plan.json"),
    )
    plan = load_plan(plan_path)
    print(f"[AC2] cancelled-ticket rejection check: {plan['cancelled_count']} cancelled tickets")

    violations = []
    accepted = []
    for code in plan["cancelled_codes"]:
        status, body = scan(code)
        detail = body.get("detail", {}).get("code") if isinstance(body, dict) else body
        print(f"[AC2] replay {code}: HTTP {status} detail={detail}")
        if status != 409 or detail != "cancelled_ticket":
            accepted.append(code)
            violations.append(f"cancelled ticket {code}: expected 409 cancelled_ticket, got {status} {detail}")

        checkin = fetchone(
            "SELECT count(*) AS n FROM check_in_records c "
            "JOIN tickets t ON t.id = c.ticket_id "
            "WHERE t.ticket_code = :code AND c.deleted_at IS NULL",
            {"code": code},
        )
        interaction = fetchone(
            "SELECT count(*) AS n FROM interaction_records i "
            "JOIN check_in_records c ON c.id = i.check_in_id "
            "JOIN tickets t ON t.id = c.ticket_id "
            "WHERE t.ticket_code = :code AND i.deleted_at IS NULL",
            {"code": code},
        )
        if int(checkin["n"]) != 0:
            accepted.append(code)
            violations.append(f"cancelled ticket {code} has {checkin['n']} check-in records")
        if int(interaction["n"]) != 0:
            violations.append(f"cancelled ticket {code} has {interaction['n']} interaction records")

    print(f"[AC2] replay: {plan['cancelled_count']} cancelled tickets re-scanned, all answered HTTP 409 cancelled_ticket" if not accepted else f"[AC2] replay: {len(accepted)} cancelled tickets NOT rejected: {accepted}")
    print(f"[AC2] cancelled tickets accepted in DB (must be 0): {len(set(accepted))}")

    # Cross-check the Locust load-test run itself: the [cancelled] stat rows
    # record the scans that actually occurred during the peak (409 responses
    # are marked success by the load-test contract, failures=0 means nothing
    # unexpected). The count must equal the plan's cancelled_count.
    stats_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "evidence", "locust_stats.csv",
    )
    try:
        import csv as _csv
        with open(stats_path, encoding="utf-8") as fh:
            crow = next((r for r in _csv.DictReader(fh)
                         if r["Name"].startswith("POST /api/v1/checkin [cancelled]")), None)
        if crow is None:
            violations.append("locust_stats.csv has no [cancelled] row")
        else:
            reqs, fails = int(crow["Request Count"]), int(crow["Failure Count"])
            print(f"[AC2] load test itself recorded {reqs} [cancelled] scans, {fails} unexpected failures")
            if reqs != plan["cancelled_count"]:
                violations.append(f"load-test [cancelled] requests {reqs} != plan {plan['cancelled_count']}")
            if fails != 0:
                violations.append(f"load-test [cancelled] unexpected failures: {fails}")
    except FileNotFoundError:
        print("[AC2] load-test stats not found (skipping the load-test cross-check)")

    if violations:
        print("[AC2] RESULT: FAIL")
        for v in violations:
            print(f"[AC2]   violation: {v}")
        return 1
    print("[AC2] RESULT: PASS - all cancelled tickets rejected (409 observed live, zero records written)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
