# Performance baselines (OCI)

Target: `https://129.159.236.63.nip.io`

The goal is to establish **safe, low-cost** baselines without triggering paid external providers.

## Method

- Script: `scripts/prod_benchmark.py`
- Endpoints exercised (no provider calls): `/health/live`, `/api/v1/system/capabilities`, `/api/v1/privacy/policy`, and demo auth flow.
- Loads: (total=50,c=5), (total=100,c=10), (total=200,c=20)

Raw output: `artifacts/prod-benchmark.txt` (not committed).

## Results (selected)

At total=200, concurrency=20:

- `/health/live`: p50 ~106 ms, p95 ~310 ms, p99 ~345 ms, 0% errors
- `/api/v1/system/capabilities`: p50 ~99 ms, p95 ~447 ms, p99 ~479 ms, 0% errors
- `/api/v1/privacy/policy`: p50 ~101 ms, p95 ~349 ms, p99 ~387 ms, 0% errors
- Auth flow (demo login + `/users/me`): p50 ~932 ms, p95 ~2283 ms, p99 ~2433 ms, 0% errors

## Notes / limitations

- These numbers include internet latency from the runner to the OCI VM.
- Complaint creation, evidence-heavy flows, and provider-backed features need separate targeted benchmarks (and must avoid paid-provider calls unless explicitly approved).

