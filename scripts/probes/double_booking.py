"""Race N bookings (N different accounts, one token each) for one vehicle and one random far-future window, then run invariants.py.

    python scripts/probes/double_booking.py [--vehicle ID] [--n 20]

Exactly one booking must win. Exit 1 if not, or if an invariant is violated.
"""
import argparse
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

import invariants

CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }"


def book(client: httpx.Client, token: str, vehicle: str, start: datetime, end: datetime) -> str:
    variables = {"v": vehicle, "p": invariants.z(start), "r": invariants.z(end)}
    headers = {"Authorization": f"Bearer {token}"}
    body = client.post(f"{invariants.GATEWAY}/graphql", json={"query": CREATE, "variables": variables}, headers=headers).json()
    if body.get("errors"):
        return (body["errors"][0].get("extensions") or {}).get("code") or "ERROR: " + body["errors"][0]["message"]
    return "OK"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vehicle", help="vehicle id (default: the first vehicle)")
    ap.add_argument("--n", type=int, default=20, help="concurrent bookings")
    a = ap.parse_args()
    tokens = [invariants.register_account() for _ in range(a.n)]  # one customer per request, before the threads start
    vehicle = a.vehicle or invariants.list_vehicles()[0]["id"]
    start = datetime(2035, 1, 1, tzinfo=timezone.utc) + random.randrange(50 * 365 * 24) * invariants.HOUR
    end = start + 2 * invariants.DAY
    with httpx.Client(timeout=30, limits=httpx.Limits(max_connections=a.n)) as client, ThreadPoolExecutor(a.n) as pool:
        results = list(pool.map(lambda tok: book(client, tok, vehicle, start, end), tokens))
    counts = Counter(results)
    print(f"vehicle {vehicle}, window [{invariants.z(start)}, {invariants.z(end)}), {a.n} concurrent bookings from {a.n} accounts")
    print(f"succeeded: {counts['OK']}, failed: {a.n - counts['OK']}")
    for outcome, n in sorted(counts.items()):
        if outcome != "OK":
            print(f"  {n} x {outcome}")
    bad = counts["OK"] != 1 or set(counts) - {"OK", "VEHICLE_UNAVAILABLE"}
    if bad:
        print("PROBLEM: expected exactly 1 success and all others VEHICLE_UNAVAILABLE")
    return 1 if (invariants.main() or bad) else 0


if __name__ == "__main__":
    sys.exit(main())
