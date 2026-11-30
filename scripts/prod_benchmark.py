import asyncio
import os
import time
from dataclasses import dataclass

import httpx


BASE_URL = os.getenv("NAGARSUNO_PROD_BASE", "https://129.159.236.63.nip.io").rstrip("/")


@dataclass(frozen=True)
class Result:
    ok: bool
    status: int | None
    latency_ms: float


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    values_sorted = sorted(values)
    k = int(round((p / 100.0) * (len(values_sorted) - 1)))
    k = max(0, min(len(values_sorted) - 1, k))
    return values_sorted[k]


async def run_once(client: httpx.AsyncClient, method: str, path: str, headers: dict[str, str] | None = None, json: object | None = None) -> Result:
    start = time.perf_counter()
    try:
        resp = await client.request(method, f"{BASE_URL}{path}", headers=headers, json=json)
        ok = 200 <= resp.status_code < 300
        status = resp.status_code
    except Exception:
        ok = False
        status = None
    end = time.perf_counter()
    return Result(ok=ok, status=status, latency_ms=(end - start) * 1000.0)


async def bench_endpoint(method: str, path: str, *, total: int, concurrency: int) -> list[Result]:
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, limits=limits) as client:
        sem = asyncio.Semaphore(concurrency)
        results: list[Result] = []

        async def worker() -> None:
            async with sem:
                results.append(await run_once(client, method, path))

        await asyncio.gather(*[worker() for _ in range(total)])
        return results


async def bench_auth_flow(*, total: int, concurrency: int) -> list[Result]:
    """POST demo login + GET /users/me (2 requests), no external providers."""
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, limits=limits) as client:
        sem = asyncio.Semaphore(concurrency)
        results: list[Result] = []

        async def worker() -> None:
            async with sem:
                start = time.perf_counter()
                token = None
                status = None
                ok_flag = False
                try:
                    resp = await client.post(f"{BASE_URL}/api/v1/auth/demo", json={"persona": "citizen"})
                    status = resp.status_code
                    ok_flag = 200 <= resp.status_code < 300
                    if ok_flag:
                        token = resp.json().get("access_token")
                except Exception:
                    ok_flag = False
                end = time.perf_counter()
                results.append(Result(ok=ok_flag, status=status, latency_ms=(end - start) * 1000.0))
                if not ok_flag or not isinstance(token, str) or not token:
                    return
                results.append(await run_once(client, "GET", "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}))

        await asyncio.gather(*[worker() for _ in range(total)])
        return results


def summarize(name: str, results: list[Result], elapsed_s: float) -> None:
    latencies = [r.latency_ms for r in results]
    oks = sum(1 for r in results if r.ok)
    total = len(results)
    errs = total - oks
    rps = total / elapsed_s if elapsed_s > 0 else 0.0
    print(f"\n== {name} ==")
    print(f"total_requests={total} ok={oks} errors={errs} rps={rps:.2f}")
    print(f"lat_ms_p50={pct(latencies, 50):.1f} p95={pct(latencies, 95):.1f} p99={pct(latencies, 99):.1f} max={max(latencies):.1f}")


async def main() -> None:
    print(f"target={BASE_URL}")
    plan = [
        ("GET /health/live", "GET", "/health/live"),
        ("GET /api/v1/system/capabilities", "GET", "/api/v1/system/capabilities"),
        ("GET /api/v1/privacy/policy", "GET", "/api/v1/privacy/policy"),
    ]

    for total, concurrency in [(50, 5), (100, 10), (200, 20)]:
        print(f"\n--- load total={total} concurrency={concurrency} ---")
        for name, method, path in plan:
            start = time.perf_counter()
            results = await bench_endpoint(method, path, total=total, concurrency=concurrency)
            end = time.perf_counter()
            summarize(f"{name} (t={total}, c={concurrency})", results, end - start)
        start = time.perf_counter()
        results = await bench_auth_flow(total=total, concurrency=concurrency)
        end = time.perf_counter()
        summarize(f"auth flow (demo login + /users/me) (t={total}, c={concurrency})", results, end - start)


if __name__ == "__main__":
    asyncio.run(main())

