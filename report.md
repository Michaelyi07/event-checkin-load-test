# Load Test Report — Event Check-in Peak (300 attendees)

Generated: 2026-12-09 05:20 UTC (delivery-date run)

## Scenario

- 300 tickets for one fictional event; 300 first scans + 15 duplicate scans (5%) + 6 cancelled-ticket scans (2%) = 315 check-in requests total.
- Profile used for this verification run: window-equivalent compressed spike — the real 15-minute window compressed to a 60-second run (22x), 300 users spawned at 8/s, no think time; identical request mix (every ticket scanned once, 15 valid tickets scanned twice, 6 cancelled tickets scanned). The real 15-minute schedule runs the same locustfile with -u 300 -r 0.34 --run-time 920s.
- Endpoint under test: POST /api/v1/checkin (S3-MINI check-in API stub, FastAPI + SQLAlchemy 2 + PostgreSQL 16).

## AC3 verdict — check-in API P95 (target < 500 ms)

**P95 = 210 ms — PASS** (target: strictly below 500 ms)

- 315 check-in requests (matches plan: 315)
- 0 unexpected failures
- Average response time: 98 ms (average alone is NOT the verdict; the P95 line above is)

Per scan kind (Locust stat names keep the response semantics visible):

```
- POST /api/v1/checkin [cancelled]: 6 requests, 0 failures, 95%=100 ms, 100%=100 ms
- POST /api/v1/checkin [duplicate]: 15 requests, 0 failures, 95%=88 ms, 100%=88 ms
- POST /api/v1/checkin [first]: 294 requests, 0 failures, 95%=210 ms, 100%=550 ms
```

## AC1 — duplicate scans create no duplicate check-in records (check script output)

```
[AC1] idempotency check  db=127.0.0.1:5433/checkin_test
[AC1] plan: total=300 valid=294 duplicate_scans=15
[AC1] live check-in rows: 294 across 294 tickets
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
[AC2] RESULT: PASS - all cancelled tickets rejected (409 observed live, zero records written)
```

## Interaction records written correctly

```
[INT] live interaction records: 294 (expected 294)
[INT] orphan interaction records (no check-in): 0
[INT] check-ins without interaction record: 0
[INT] check-ins with >1 interaction records: 0
[INT] RESULT: PASS - interaction records written correctly
```

## Notes

- P95 is computed by Locust over all 315 check-in endpoint responses of this run (Aggregated row of evidence/locust_stats.csv); no warm-up samples are excluded (the compressed profile has no warm-up phase; every request is part of the spike).
- If the target had been missed, this report would state FAIL explicitly (per the delivery contract, an omitted verdict counts as failure).
