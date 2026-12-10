# Load Test Report — Event Check-in Peak (300 attendees)

Generated: 2026-12-10 12:59 UTC (delivery-date run)

## Scenario

- 285 tickets for one fictional event (279 valid + 6 cancelled); 279 first scans + 15 duplicate scans (5%) + 6 cancelled-ticket scans (2%) = 300 check-in scans total.
- **Verification run (the one AC3 is judged on): the order's real 15-minute window** — 285 users spawned at 0.34/s over ~14.5 minutes (`-u 285 -r 0.34 --run-time 920s`), no think time, identical request mix (every ticket scanned once, 15 valid tickets scanned twice, 6 cancelled tickets scanned). Raw CSVs: evidence/locust_stats.csv, evidence/locust_stats_history.csv.
- Endpoint under test: POST /api/v1/checkin (S3-MINI check-in API stub, FastAPI + SQLAlchemy 2 + PostgreSQL 16).

## AC3 verdict — check-in API P95 over the real 15-minute window (target < 500 ms)

**P95 = 39 ms — PASS** (target: strictly below 500 ms)

- 300 check-in requests (matches plan: 300)
- 0 unexpected failures
- Average response time: 18 ms (average alone is NOT the verdict; the P95 line above is)

Per scan kind (Locust stat names keep the response semantics visible):

```
- POST /api/v1/checkin [cancelled]: 6 requests, 0 failures, 95%=119 ms, 100%=119 ms
- POST /api/v1/checkin [duplicate]: 15 requests, 0 failures, 95%=45 ms, 100%=45 ms
- POST /api/v1/checkin [first]: 279 requests, 0 failures, 95%=36 ms, 100%=91 ms
```

## Additional peak-comparison run (NOT the AC3 verdict source)

- 60-second compressed spike (SEPARATE archived run, evidence/peak_60s/): P95=310 ms, 100%=546 ms, requests=300, failures=0. Same request mix, 285 users spawned at 8/s (22x compression, stricter in-flight concurrency than the real window).

## AC1 — duplicate scans create no duplicate check-in records (check script output)

```
[AC1] idempotency check  db=127.0.0.1:5433/checkin_test
[AC1] plan: total=285 valid=279 duplicate_scans=15
[AC1] live check-in rows: 279 across 279 tickets
[AC1] tickets with >1 live rows: 0
[AC1] duplicate-scanned tickets with !=1 live rows: 0
[AC1] soft-deleted rows present (excluded from all counts): 0
[AC1] RESULT: PASS - no duplicate check-in records
```

## AC2 — all cancelled tickets rejected (check script output)

```
[AC2] cancelled-ticket rejection check: 6 cancelled tickets
[AC2] replay TKT-0000-7638: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0001-3176: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0002-1878: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0003-1672: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0004-9294: HTTP 409 detail=cancelled_ticket
[AC2] replay TKT-0005-2066: HTTP 409 detail=cancelled_ticket
[AC2] replay: 6 cancelled tickets re-scanned, all answered HTTP 409 cancelled_ticket
[AC2] cancelled tickets accepted in DB (must be 0): 0
[AC2] load test itself recorded 6 [cancelled] scans, 0 unexpected failures
[AC2] RESULT: PASS - all cancelled tickets rejected (409 observed live, zero records written)
```

## Interaction records written correctly

```
[INT] live interaction records: 279 (expected 279)
[INT] orphan interaction records (no check-in): 0
[INT] check-ins without interaction record: 0
[INT] check-ins with >1 interaction records: 0
[INT] RESULT: PASS - interaction records written correctly
```

## Notes

- The AC3 verdict above is computed by Locust from all 300 check-in endpoint responses of the 15-minute verification run (Aggregated row of evidence/locust_stats.csv; the stats_history CSV covers the full ~15-minute window).
- The 60-second compressed spike is archived under evidence/peak_60s/ as an additional stressier comparison run; it is a separate run and is not the source of the AC3 verdict.
- If the target had been missed, this report would state FAIL explicitly (per the delivery contract, an omitted verdict counts as failure).
