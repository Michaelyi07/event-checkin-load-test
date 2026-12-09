"""Interaction-record check: after each successful check-in exactly one
interaction record is written and linked to the check-in row."""

from __future__ import annotations

import os
import sys

from common import fetchone, load_plan

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main() -> int:
    plan_path = os.environ.get(
        "SCAN_PLAN_FILE",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evidence", "scan_plan.json"),
    )
    plan = load_plan(plan_path)

    row = fetchone(
        "SELECT count(*) AS n FROM interaction_records WHERE deleted_at IS NULL"
    )
    total = int(row["n"])
    print(f"[INT] live interaction records: {total} (expected {plan['expected_interactions']})")

    orphans = fetchone(
        "SELECT count(*) AS n FROM interaction_records i "
        "LEFT JOIN check_in_records c ON c.id = i.check_in_id WHERE c.id IS NULL"
    )
    print(f"[INT] orphan interaction records (no check-in): {orphans['n']}")

    missing = fetchone(
        "SELECT count(*) AS n FROM check_in_records c "
        "LEFT JOIN interaction_records i ON i.check_in_id = c.id "
        "WHERE c.deleted_at IS NULL AND i.id IS NULL"
    )
    print(f"[INT] check-ins without interaction record: {missing['n']}")

    dup_inter = fetchone(
        "SELECT count(*) AS n FROM (SELECT check_in_id FROM interaction_records "
        "WHERE deleted_at IS NULL GROUP BY check_in_id HAVING count(*) > 1) d"
    )
    print(f"[INT] check-ins with >1 interaction records: {dup_inter['n']}")

    violations = []
    if total != plan["expected_interactions"]:
        violations.append(f"interaction records {total} != expected {plan['expected_interactions']}")
    if int(orphans["n"]) != 0:
        violations.append("orphan interaction records exist")
    if int(missing["n"]) != 0:
        violations.append("check-ins without interaction record exist")
    if int(dup_inter["n"]) != 0:
        violations.append("check-ins with multiple interaction records exist")

    if violations:
        print("[INT] RESULT: FAIL")
        for v in violations:
            print(f"[INT]   violation: {v}")
        return 1
    print("[INT] RESULT: PASS - interaction records written correctly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
