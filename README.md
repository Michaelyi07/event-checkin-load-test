# Event Check-in Load Test (Locust)

Locust load test simulating a 300-person event check-in peak (ticket S4-PERF-007
scenario): 300 QR-scan check-ins in the 15 minutes before the event starts,
OF WHICH 5% are duplicate scans and 2% use cancelled tickets, against a check-in API stub
(FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16).

- Duplicate scans are idempotent: a partial unique index on ticket_id
  (deleted_at IS NULL) collapses same-instant duplicates to a single row; the
  API returns the ORIGINAL record id with duplicate=true.
- Cancelled tickets are rejected (HTTP 409, zero records written).
- Every successful check-in writes exactly one interaction record.
- The report states the check-in endpoint P95 with an explicit PASS/FAIL
  verdict against the 500 ms target.

All data is fictional; no real personal or enterprise information; no client name.

## Layout

```
src/checkin_stub/app.py       # check-in API stub (S3-MINI integration stub)
alembic/                      # migration 0001: tickets / check_in_records / interaction_records
locustfile.py                 # EventCheckinUser: 300 attendees, 5% duplicates, 2% cancelled
seed_fixtures.py              # reset + seed 300 tickets + write evidence/scan_plan.json
checks/check_idempotency.py   # AC1: no duplicate check-in records (real SQL against PG)
checks/check_rejections.py    # AC2: all cancelled tickets rejected
checks/check_interactions.py  # interaction records written correctly
checks/build_report.py        # AC3: builds report.md from real Locust CSVs
report.md                     # generated results report (real numbers)
verify_gates.py               # per-AC pytest gates
tests/test_checks.py          # pytest wrappers over the checks + report
```

## Environment

- Python 3.13.14 (isolated venv); fastapi, uvicorn, sqlalchemy 2.1.10,
  alembic, psycopg, locust 2.48.0, pytest
- PostgreSQL 16.9 at 127.0.0.1:5433 (database checkin_test) — the load test
  and every check script run against this real PostgreSQL instance; no SQLite
  fallback.

## Run & test

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt -r requirements-dev.txt

# 1) database: create + migrate (PostgreSQL 16 at 127.0.0.1:5433)
createdb -h 127.0.0.1 -p 5433 -U postgres checkin_test   # once
export CHECKIN_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5433/checkin_test
python -m alembic upgrade head

# 2) start the check-in API stub
export PYTHONPATH=src
python -m uvicorn checkin_stub.app:app --host 127.0.0.1 --port 8901

# 3) seed fixtures (writes evidence/scan_plan.json: 285 tickets, 6 cancelled, 15 duplicate scans)
export CHECKIN_BASE_URL=http://127.0.0.1:8901
python seed_fixtures.py

# 4) load test — the order's real 15-minute window (verification run)
python -m locust -f locustfile.py --headless -u 285 -r 0.34 --run-time 920s --host http://127.0.0.1:8901 --csv evidence/locust
#    additional 60-second compressed-spike comparison (archived under evidence/peak_60s/):
#    python -m locust -f locustfile.py --headless -u 285 -r 8 --run-time 60s --host http://127.0.0.1:8901 --csv evidence/peak_60s/locust

# 5) checks + report (real SQL against PG; report embeds the outputs)
python checks/check_idempotency.py | tee evidence/check_idempotency_out.txt
python checks/check_rejections.py | tee evidence/check_rejections_out.txt
python checks/check_interactions.py | tee evidence/check_interactions_out.txt
python checks/build_report.py

# 6) per-AC pytest gates
python -m pytest -v
python verify_gates.py
```

## Scenario mix (fixed by the ticket)

| Item | Value |
|---|---|
| Tickets | 285 (fictional event: 279 valid + 6 cancelled) |
| First scans | 285 (one per ticket) |
| Duplicate scans | 15 (5% of the 300 scans; valid tickets scanned a second time, may race the first scan) |
| Cancelled scans | 6 (2% of the 300 scans; must be rejected) |
| Total check-in scans | 300 (the 5% duplicates and 2% cancelled are subsets of the 300) |
| Expected live check-in records | 279 (one per valid ticket) |
| Expected interaction records | 279 |
| P95 target | strictly below 500 ms |

## Integration points (S3-MINI stub)

| Dependency | Stub shape | Swap point |
|---|---|---|
| Check-in API (S3-MINI member mini program) | `src/checkin_stub/app.py` implements POST /api/v1/checkin with the ticket's idempotency + rejection + interaction semantics | point the load test at the real service host (Locust `--host`) once S3-MINI ships; the stub stays as the load-test fixture |
| Database | PostgreSQL 16 via `CHECKIN_DATABASE_URL` | env-only config |

## Profile notes

- Window-equivalent profile (used for the verification run): the real
  15-minute window compressed to 60 s (22x) — 285 users spawned at 8/s keeps
  the in-flight request count proportional to the real ramp.
- The real 15-minute schedule is the same command without compression:
  `-u 285 -r 0.34 --run-time 920s` (300 users over ~15 min). Locust keeps user
  counts stable; each attendee scans exactly once per run (guarded in
  `scan_checkin`), so request volume always equals the plan (300 scans).
