"""AC3 report builder: reads the real Locust result CSVs and writes report.md.

P95 is taken from the Locust Aggregated row (all check-in endpoint requests),
cross-checked against the scan plan's expected request count, and the report
always contains an explicit PASS/FAIL line against the 500 ms target.
"""

from __future__ import annotations

import csv
import os
import sys
from datetime import datetime, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

EVIDENCE_DIR = os.environ.get(
    "EVIDENCE_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evidence"),
)
ROOT = os.path.dirname(EVIDENCE_DIR)
TARGET_MS = 500.0


def load_plan() -> dict:
    import json

    path = os.path.join(EVIDENCE_DIR, "scan_plan.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_rows() -> list[dict]:
    path = os.path.join(EVIDENCE_DIR, "locust_stats.csv")
    with open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    plan = load_plan()
    rows = read_rows()
    agg = next(r for r in rows if r["Name"] == "Aggregated")
    breakdown = [r for r in rows if r["Name"] != "Aggregated"]

    p95_ms = float(agg["95%"])
    avg_ms = float(agg["Average Response Time"])
    req_count = int(agg["Request Count"])
    fail_count = int(agg["Failure Count"])

    verdict = "PASS" if p95_ms < TARGET_MS else "FAIL"
    count_ok = req_count == plan["expected_checkin_requests"]
    count_note = (
        f"{req_count} check-in requests (matches plan: {plan['expected_checkin_requests']})"
        if count_ok
        else f"{req_count} check-in requests - MISMATCH vs plan {plan['expected_checkin_requests']}"
    )
    if not count_ok:
        verdict = "FAIL"

    breakdown_lines = "\n".join(
        f"- {r['Name']}: {r['Request Count']} requests, {r['Failure Count']} failures, 95%={r['95%']} ms, 100%={r['100%']} ms"
        for r in breakdown
    )

    def read_out(name: str) -> str:
        path = os.path.join(EVIDENCE_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip()
        return "(missing)"

    idem = read_out("check_idempotency_out.txt")
    rej = read_out("check_rejections_out.txt")
    inter = read_out("check_interactions_out.txt")

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Additional peak-comparison run (60 s compressed spike), if archived
    peak_lines = ""
    peak_path = os.path.join(EVIDENCE_DIR, "peak_60s", "locust_stats.csv")
    if os.path.exists(peak_path):
        with open(peak_path, encoding="utf-8") as fh:
            prows = list(csv.DictReader(fh))
        pagg = next(r for r in prows if r["Name"] == "Aggregated")
        peak_lines = (
            f"- 60-second compressed spike (SEPARATE archived run, evidence/peak_60s/): "
            f"P95={pagg['95%']} ms, 100%={pagg['100%']} ms, requests={pagg['Request Count']}, "
            f"failures={pagg['Failure Count']}. Same request mix, 285 users spawned at 8/s "
            "(22x compression, stricter in-flight concurrency than the real window)."
        )

    report = f"""# Load Test Report — Event Check-in Peak (300 attendees)

Generated: {now} (delivery-date run)

## Scenario

- 285 tickets for one fictional event (279 valid + 6 cancelled); 279 first scans + 15 duplicate scans (5%) + 6 cancelled-ticket scans (2%) = 300 check-in scans total.
- **Verification run (the one AC3 is judged on): the order's real 15-minute window** — 285 users spawned at 0.34/s over ~14.5 minutes (`-u 285 -r 0.34 --run-time 920s`), no think time, identical request mix (every ticket scanned once, 15 valid tickets scanned twice, 6 cancelled tickets scanned). Raw CSVs: evidence/locust_stats.csv, evidence/locust_stats_history.csv.
- Endpoint under test: POST /api/v1/checkin (S3-MINI check-in API stub, FastAPI + SQLAlchemy 2 + PostgreSQL 16).

## AC3 verdict — check-in API P95 over the real 15-minute window (target < 500 ms)

**P95 = {p95_ms:.0f} ms — {verdict}** (target: strictly below 500 ms)

- {count_note}
- {fail_count} unexpected failures
- Average response time: {avg_ms:.0f} ms (average alone is NOT the verdict; the P95 line above is)

Per scan kind (Locust stat names keep the response semantics visible):

```
{breakdown_lines}
```

## Additional peak-comparison run (NOT the AC3 verdict source)

{peak_lines if peak_lines else "(60 s compressed-spike archive not present)"}

## AC1 — duplicate scans create no duplicate check-in records (check script output)

```
{idem}
```

## AC2 — all cancelled tickets rejected (check script output)

```
{rej}
```

## Interaction records written correctly

```
{inter}
```

## Notes

- The AC3 verdict above is computed by Locust from all {req_count} check-in endpoint responses of the 15-minute verification run (Aggregated row of evidence/locust_stats.csv; the stats_history CSV covers the full ~15-minute window).
- The 60-second compressed spike is archived under evidence/peak_60s/ as an additional stressier comparison run; it is a separate run and is not the source of the AC3 verdict.
- If the target had been missed, this report would state FAIL explicitly (per the delivery contract, an omitted verdict counts as failure).
"""
    out_path = os.path.join(ROOT, "report.md")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(report)
    print(f"report written: {out_path}")
    print(f"P95={p95_ms:.0f}ms verdict={verdict} requests={req_count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
