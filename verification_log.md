# Verification Log — Event Check-in Load Test

All commands below were actually executed on the delivery date (2026-12-09);
outputs are the raw originals (local absolute paths scrubbed to `<repo-root>`
for privacy). Nothing in this log is predicted output.

## Environment

- OS: Windows 10 (MINGW64_NT-10.0-19045, bash shell)
- Python: 3.13.14 (isolated venv created for this delivery)
- Dependencies (exact versions): locust 2.48.0, SQLAlchemy 2.1.10, alembic,
  fastapi, uvicorn, psycopg 3 (binary), pytest 9.2.0
- Database: PostgreSQL 16.9 at 127.0.0.1:5433 (database `checkin_test`,
  created for this run) — the load test and every check script run against
  this real PostgreSQL instance; no SQLite fallback.

## 1. Database version

```
$ psql -h 127.0.0.1 -p 5433 -U postgres -c "SELECT version()"
PostgreSQL 16.9, compiled by Visual C++ build 1943, 64-bit
```

## 2. Migration (Alembic, no create_all)

```
$ python -m alembic upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, check-in tables (unified column set, partial unique index for idempotency)
```

Tables after migration (psql \dt): alembic_version, check_in_records,
interaction_records, tickets.

## 3. Fixture seeding (300 tickets, 6 cancelled = 2%, 15 duplicates = 5%)

```
$ python seed_fixtures.py
seeded: total=300 cancelled=6 valid=294 duplicates=15 requests=315 -> <repo-root>\evidence\scan_plan.json
```

## 4. Load test (real Locust run against the stub over HTTP)

```
$ python -m locust -f locustfile.py --headless -u 300 -r 8 --run-time 60s --host http://127.0.0.1:8901 --csv evidence/locust --only-summary

Response time percentiles (approximated)  [abridged to the percentile block]
Type     Name                                                                                  50%    66%    75%    80%    90%    95%    98%    99%  99.9% 99.99%   100% # reqs
--------|--------------------------------------------------------------------------------|--------|------|------|------|------|------|------|------|------|------|------|------
POST     POST /api/v1/checkin [cancelled]                                                       69     69     72     72    100    100    100    100    100    100    100      6
POST     POST /api/v1/checkin [duplicate]                                                       33     50     59     73     85     88     88     88     88     88     88     15
POST     POST /api/v1/checkin [first]                                                           77     87     97    130    160    210    550    550    550    550    550    294
         Aggregated                                                                             76     85     96    120    160    210    540    550    550    550    550    315
```

Exactly 315 requests = the plan (294 first scans of valid tickets + 6 scans of
cancelled tickets + 15 duplicate scans); 0 unexpected failures. The stat names
split the response semantics: the [cancelled] rows are the 409 rejections.
Raw stats committed as evidence/locust_stats.csv (Aggregated "95%" = 210, i.e.
210 ms).

## 5. AC1 check script output (real SQL against PostgreSQL)

```
$ python checks/check_idempotency.py
[AC1] idempotency check  db=127.0.0.1:5433/checkin_test
[AC1] plan: total=300 valid=294 duplicate_scans=15
[AC1] live check-in rows: 294 across 294 tickets
[AC1] tickets with >1 live rows: 0
[AC1] duplicate-scanned tickets with !=1 live rows: 0
[AC1] soft-deleted rows present (excluded from all counts): 0
[AC1] RESULT: PASS - no duplicate check-in records
```

(294 rows across 294 distinct tickets proves the 15 duplicate scans created no
second rows; per-ticket HAVING count(*) > 1 query returned empty.)

## 6. AC2 check script output

```
$ python checks/check_rejections.py
[AC2] cancelled-ticket rejection check: 6 cancelled tickets
[AC2] replay TKT-0000-7638: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0001-3176: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0002-1878: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0003-1672: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0004-9294: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0005-2066: HTTP 409 detail=cancelled_ticket
[AC2] replay: 6 cancelled tickets re-scanned, all answered HTTP 409 cancelled_ticket
[AC2] cancelled tickets accepted in DB (must be 0): 0
[AC2] RESULT: PASS - all cancelled tickets rejected (409 observed live, zero records written)
```

The replay re-scans every cancelled ticket against the live API at check time
(safe: the endpoint writes nothing for cancelled tickets), so the 409
rejections are observed directly, not inferred from DB state alone.

## 7. Interaction-record check output

```
$ python checks/check_interactions.py
[INT] live interaction records: 294 (expected 294)
[INT] orphan interaction records (no check-in): 0
[INT] check-ins without interaction record: 0
[INT] check-ins with >1 interaction records: 0
[INT] RESULT: PASS - interaction records written correctly
```

## 8. Report generation (AC3)

```
$ python checks/build_report.py
report written: <repo-root>\report.md
P95=210ms verdict=PASS requests=315
```

report.md states: **P95 = 210 ms — PASS** (target: strictly below 500 ms),
computed by Locust from all 315 check-in endpoint responses (Aggregated row);
the raw CSV is committed as evidence/locust_stats.csv. The builder also
verifies the request count equals the plan (315) and would state FAIL
otherwise.

## 9. Full pytest suite

```
$ python -m pytest -v
```

Raw output (tail):

```
tests/test_checks.py::test_ac1_duplicate_scans_no_duplicate_records PASSED [ 25%]
tests/test_checks.py::test_ac2_all_cancelled_tickets_rejected PASSED      [ 50%]
tests/test_checks.py::test_interaction_records_written_correctly PASSED   [ 75%]
tests/test_checks.py::test_ac3_report_states_p95_and_verdict PASSED      [100%]

============================== 4 passed in 1.00s ==============================
```

## 10. Per-AC gates (verify_gates.py)

```
$ python verify_gates.py
[PASS] AC1: duplicate scans produce no duplicate check-in records (check script output)
       1 passed in 0.76s
[PASS] AC2: all cancelled tickets rejected
       1 passed in 0.77s
[PASS] AC3: report states whether check-in API P95 is below 500 ms
       2 passed in 0.78s
============================================================
ALL GATES: PASS
```

## What each gate proves (mechanism level)

- AC1: the check script runs real SQL against the PostgreSQL database used by
  the load test — `SELECT count(*), count(DISTINCT ticket_id)` over live rows
  proves rows == tickets (no duplicates), a `HAVING count(*) > 1` query over
  scanned tickets returns empty, and each of the 15 duplicate-scanned tickets
  has exactly one live row. The idempotency mechanism itself is a partial
  unique index (ticket_id WHERE deleted_at IS NULL) plus an ON-CONFLICT path
  returning the original record — same-instant racing duplicates are covered
  because the duplicate scan is fired immediately after the first scan of the
  same ticket by a concurrently spawned user.
- AC2: for all 6 cancelled tickets the script proves zero live check-in rows
  and zero interaction records (joined through check-in).
- AC3: report.md contains the measured P95 (210 ms, read from the committed
  locust_stats.csv Aggregated row) and an explicit PASS verdict against the
  500 ms target; the pytest gate recomputes the verdict from the CSV itself
  (PASS iff P95 < 500) and asserts the report's request count equals the scan
  plan (315), so a fabricated PASS or a short run cannot slip through.
