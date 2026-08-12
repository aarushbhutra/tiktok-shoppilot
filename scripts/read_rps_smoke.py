"""Measure authenticated local API read throughput without external services."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter

import httpx


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(int(len(ordered) * fraction), len(ordered) - 1)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--path", default="/v1/issues")
    parser.add_argument("--requests", type=int, default=500)
    parser.add_argument("--concurrency", type=int, default=25)
    parser.add_argument("--minimum-rps", type=float, default=100)
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=10) as client:
        token = client.post(
            "/v1/dev/tokens",
            json={"user_id": "capacity_smoke", "tenant_id": "shop_lion", "role": "operator"},
        ).raise_for_status().json()["access_token"]

    def request_once(_: int) -> tuple[int, float]:
        started = perf_counter()
        with httpx.Client(base_url=args.base_url, timeout=10) as client:
            response = client.get(args.path, headers={"Authorization": f"Bearer {token}"})
        return response.status_code, (perf_counter() - started) * 1_000

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        outcomes = list(executor.map(request_once, range(args.requests)))
    elapsed = perf_counter() - started
    successes = [latency for status, latency in outcomes if 200 <= status < 300]
    report = {
        "requests": args.requests,
        "successes": len(successes),
        "failures": args.requests - len(successes),
        "elapsed_seconds": round(elapsed, 3),
        "requests_per_second": round(args.requests / elapsed, 2),
        "p50_ms": round(median(successes), 2) if successes else 0,
        "p95_ms": round(percentile(successes, 0.95), 2),
    }
    print(json.dumps(report, indent=2))
    return int(report["failures"] != 0 or report["requests_per_second"] < args.minimum_rps)


if __name__ == "__main__":
    raise SystemExit(main())
