"""Pytest wrappers around the real check scripts and report (per-AC gates).

These run AFTER the real Locust run has executed (they query the real
PostgreSQL database and assert the real report contents).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "checks"
sys.path.insert(0, str(CHECKS))

# CHECKIN_DATABASE_URL must be exported by the runner (env-only configuration).


def test_ac1_duplicate_scans_no_duplicate_records():
    import check_idempotency

    assert check_idempotency.main() == 0


def test_ac2_all_cancelled_tickets_rejected():
    import check_rejections

    assert check_rejections.main() == 0


def test_interaction_records_written_correctly():
    import check_interactions

    assert check_interactions.main() == 0


def test_ac3_report_states_p95_and_verdict():
    report = (ROOT / "report.md").read_text(encoding="utf-8")
    # Explicit P95 value in milliseconds
    assert "P95 = " in report and "ms" in report
    # Explicit verdict against the 500 ms target
    assert ("PASS" in report or "FAIL" in report) and "500 ms" in report
    # The verdict line must be about P95, not only the average
    assert "**P95 = " in report
    # AC1/AC2 outputs embedded
    assert "AC1" in report and "RESULT: PASS" in report

    # Cross-check: the P95 number and verdict in the report must match the
    # real Locust CSV and the 500 ms rule (a fabricated PASS would fail here).
    import csv

    with open(ROOT / "evidence" / "locust_stats.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    agg = next(r for r in rows if r["Name"] == "Aggregated")
    csv_p95 = float(agg["95%"])
    expected_verdict = "PASS" if csv_p95 < 500 else "FAIL"
    assert f"P95 = {csv_p95:.0f} ms — {expected_verdict}" in report

    # Request volume must equal the scan plan (315 = 300 first + 15 duplicates)
    import json

    plan = json.loads((ROOT / "evidence" / "scan_plan.json").read_text(encoding="utf-8"))
    assert int(agg["Request Count"]) == plan["expected_checkin_requests"]
