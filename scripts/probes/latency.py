"""Latency probe (P3-6, N7): 200 fleet-list and 200 quote requests through the edge; prints p50, p95, p99.

    python scripts/probes/latency.py        (STACK=python|java, default python)

Exit 1 when p95 of either is over 300 ms. Not part of verify.py (a busy machine makes it jitter).
Requests are sequential and spaced 30 ms apart, so the probe stays far under the anonymous limits.
"""
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx

EDGE = "http://localhost:%d" % {"python": 9080, "java": 8080}[os.environ.get("STACK", "python")]
COUNT = 200
SPACING_S = 0.03
P95_LIMIT_MS = 300
LIST = "{ vehicles { id } }"
QUOTE = "query($v: ID!, $p: DateTime!, $r: DateTime!) { quote(vehicleId: $v, pickupAt: $p, returnAt: $r) { totalCents } }"


def percentile(sorted_ms: list[float], q: float) -> float:
    """Nearest rank: the smallest value with at least q of the samples at or below it."""
    return sorted_ms[max(1, math.ceil(round(q * len(sorted_ms), 9))) - 1]


def measure(client: httpx.Client, query: str, variables: dict) -> list[float]:
    times = []
    for _ in range(COUNT):
        t0 = time.perf_counter()
        r = client.post(f"{EDGE}/graphql", json={"query": query, "variables": variables})
        times.append((time.perf_counter() - t0) * 1000)
        if r.status_code != 200 or "errors" in r.json():
            raise SystemExit(f"request failed: {r.status_code} {r.text[:200]}")
        time.sleep(SPACING_S)
    return sorted(times)


def main() -> int:
    with httpx.Client(timeout=30) as client:
        vehicle = client.post(f"{EDGE}/graphql", json={"query": LIST}).json()["data"]["vehicles"][0]["id"]
        pickup = datetime(2036, 1, 1, tzinfo=timezone.utc)
        quote_vars = {"v": vehicle, "p": pickup.strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "r": (pickup + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        failed = False
        for name, query, variables in (("fleet list", LIST, {}), ("quote", QUOTE, quote_vars)):
            ms = measure(client, query, variables)
            p50, p95, p99 = (percentile(ms, q) for q in (0.50, 0.95, 0.99))
            print(f"{name}: n={len(ms)} p50={p50:.1f} ms p95={p95:.1f} ms p99={p99:.1f} ms")
            if p95 > P95_LIMIT_MS:
                print(f"PROBLEM: {name} p95 {p95:.1f} ms is over {P95_LIMIT_MS} ms")
                failed = True
    print("FAILED" if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
