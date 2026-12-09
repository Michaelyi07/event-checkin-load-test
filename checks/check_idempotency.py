"""AC1 check: duplicate scans produce no duplicate check-in records.

Connects to the real PostgreSQL database and verifies, per ticket:
- exactly ONE live check-in row (deleted_at IS NULL) for every scanned ticket;
- soft-deleted rows are excluded from the count;
- the live-row total equals the number of valid tickets.

Prints a real report to stdout and exits non-zero on any violation.
"""

from __future__ import annotations

import os
import sys

from common import DATABASE_URL, fetchall, fetchone, load_plan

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

    print(f"[AC1] idempotency check  db={DATABASE_URL.split('@')[-1]}")
    print(f"[AC1] plan: total={plan['total']} valid={plan['valid_count']} duplicate_scans={len(plan['duplicate_codes'])}")

    # 1) global count: one live row per valid ticket
    row = fetchone(
        "SELECT count(DISTINCT ticket_id) AS tickets, count(*) AS rows "
        "FROM check_in_records WHERE deleted_at IS NULL"
    )
    print(f"[AC1] live check-in rows: {row['rows']} across {row['tickets']} tickets")
    violations = []
    if int(row["rows"]) != int(row["tickets"]):
        violations.append(f"rows({row['rows']}) != distinct tickets({row['tickets']}) -> duplicates exist")
    if int(row["tickets"]) != plan["valid_count"]:
        violations.append(f"tickets with records ({row['tickets']}) != valid tickets ({plan['valid_count']})")

    # 2) per-ticket count: every scanned ticket exactly 1 live row
    dup_rows = fetchall(
        "SELECT t.ticket_code, count(*) AS n FROM check_in_records c "
        "JOIN tickets t ON t.id = c.ticket_id "
        "WHERE c.deleted_at IS NULL GROUP BY t.ticket_code HAVING count(*) > 1"
    )
    for r in dup_rows:
        violations.append(f"ticket {r['ticket_code']} has {r['n']} live rows")
    print(f"[AC1] tickets with >1 live rows: {len(dup_rows)}")

    # 3) duplicate-scan tickets each have exactly one live row
    bad_dups = []
    for code in plan["duplicate_codes"]:
        r = fetchone(
            "SELECT count(*) AS n FROM check_in_records c "
            "JOIN tickets t ON t.id = c.ticket_id "
            "WHERE t.ticket_code = :code AND c.deleted_at IS NULL",
            {"code": code},
        )
        if int(r["n"]) != 1:
            bad_dups.append((code, r["n"]))
    for code, n in bad_dups:
        violations.append(f"duplicate-scanned ticket {code} has {n} live rows")
    print(f"[AC1] duplicate-scanned tickets with !=1 live rows: {len(bad_dups)}")

    # 4) soft-deleted rows exist check (excluded from counts by design)
    row = fetchone("SELECT count(*) AS n FROM check_in_records WHERE deleted_at IS NOT NULL")
    print(f"[AC1] soft-deleted rows present (excluded from all counts): {row['n']}")

    if violations:
        print("[AC1] RESULT: FAIL")
        for v in violations:
            print(f"[AC1]   violation: {v}")
        return 1
    print("[AC1] RESULT: PASS - no duplicate check-in records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
