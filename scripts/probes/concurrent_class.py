"""Twenty customers book the same class for the same days at once, with N vehicles free: exactly N succeed, each on its own vehicle (P6-F10-T1).

    python scripts/probes/concurrent_class.py [--rounds 10] [--vehicles 3]        (STACK=python|java, default python)

Starts its own stack on empty SQLite files (dev.start_stack), so it refuses SEQUOIA_REUSE=1. One vehicle of the class is booked
for other days first, so that a count of vehicles is not enough. Exit 1 when a round is wrong.
"""
import argparse
import os
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import verify  # noqa: E402

import invariants  # noqa: E402

CUSTOMERS = 20
LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token } }"
ADD_LOCATION = 'mutation { addLocation(input: {code: "PROBE", name: "Probe", city: "Waco", state: "TX"}) { id } }'
ADD_VEHICLE = """mutation($l: ID!) { addVehicle(input: {make: "Probe", model: "P6", year: 2025, vehicleClass: MIDSIZE, seats: 5,
  transmission: AUTOMATIC, dailyRateCents: 5000, locationId: $l}) { id } }"""
BOOK_VEHICLE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { id } }"
BOOK_CLASS = """mutation($l: ID!, $p: DateTime!, $r: DateTime!) {
  createClassReservation(locationId: $l, vehicleClass: MIDSIZE, pickupAt: $p, returnAt: $r) { vehicle { id } } }"""


def problem(answers: list[dict], free: set[str]) -> str | None:
    """Pure: what is wrong with one round; None when every free vehicle was booked once and the others were told so."""
    won = [a["data"]["createClassReservation"]["vehicle"]["id"] for a in answers if not a.get("errors")]
    lost = {(a["errors"][0].get("extensions") or {}).get("code") for a in answers if a.get("errors")}
    if sorted(won) != sorted(free):
        return f"free were {sorted(free)}, booked were {sorted(won)}"
    return None if lost <= {"CLASS_UNAVAILABLE"} else f"the others were told {lost}"


def admin_token() -> str:
    return invariants.gql(LOGIN, {"e": os.environ["SEED_ADMIN_EMAIL"], "p": verify.STAFF_PASSWORD})["login"]["token"]


def run(rounds: int, vehicles: int) -> list[str]:
    admin = admin_token()
    place = invariants.gql(ADD_LOCATION, None, admin)["addLocation"]["id"]
    ids = [invariants.gql(ADD_VEHICLE, {"l": place}, admin)["addVehicle"]["id"] for _ in range(vehicles + 1)]
    tokens = [invariants.register_account() for _ in range(CUSTOMERS)]
    problems = []
    with httpx.Client(timeout=60, limits=httpx.Limits(max_connections=CUSTOMERS)) as client, ThreadPoolExecutor(CUSTOMERS) as pool:
        for i in range(rounds):
            start = datetime(2035, 1, 1, tzinfo=timezone.utc) + i * timedelta(days=7)
            blocked = ids[i % len(ids)]  # free on the first day only
            invariants.gql(BOOK_VEHICLE, {"v": blocked, "p": invariants.z(start + timedelta(days=1)), "r": invariants.z(start + timedelta(days=2))})
            window = {"l": place, "p": invariants.z(start), "r": invariants.z(start + timedelta(days=3))}
            answers = list(pool.map(lambda token: client.post(f"{invariants.GATEWAY}/graphql", json={"query": BOOK_CLASS, "variables": window},
                                                              headers={"Authorization": f"Bearer {token}"}).json(), tokens))
            wrong = problem(answers, set(ids) - {blocked})
            if wrong:
                problems.append(f"round {i + 1}: {wrong}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--vehicles", type=int, default=3)
    args = ap.parse_args()
    if os.environ.get("SEQUOIA_REUSE") == "1":
        print("concurrent_class.py starts its own stack; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    with verify.fresh_databases(), verify.start_stack(os.environ.get("STACK", "python")) as stack:
        verify.seed_admin(stack)
        problems = run(args.rounds, args.vehicles)
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"{args.rounds} rounds of {CUSTOMERS} for {args.vehicles} vehicles, {len(problems)} wrong" + ("" if problems else f": exactly {args.vehicles} won every time"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
