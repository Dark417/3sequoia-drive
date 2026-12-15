"""Two Staff (two accounts) hand over the same reservation at the same moment, 50 times: each time exactly one may succeed (P5-F7-T1).

    python scripts/probes/concurrent_pickup.py [--rounds 50]        (STACK=python|java, default python)

Starts its own stack on empty SQLite files (dev.start_stack) with two Staff accounts, so it refuses SEQUOIA_REUSE=1.
Exit 1 when a round has not exactly one success and one INVALID_TRANSITION, or the odometer kept is not the winner's.
"""
import argparse
import os
import pathlib
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import verify  # noqa: E402

import invariants  # noqa: E402

LOGIN = "mutation($e: String!, $p: String!) { login(email: $e, password: $p) { token } }"
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { confirmationCode } }"
PICK_UP = "mutation($c: String!, $o: Int!) { pickUp(confirmationCode: $c, odometer: $o, fuel: 8) { odometerOut } }"
TAKE_BACK = "mutation($c: String!) { returnVehicle(confirmationCode: $c, odometer: 2000, fuel: 8) { status } }"
READ = "query($c: String!) { reservation(confirmationCode: $c) { status odometerOut } }"


def problem(answers: list[dict], kept: dict) -> str | None:
    """Pure: what is wrong with one round; None when exactly one pick-up won and its reading was kept."""
    won = [a["data"]["pickUp"]["odometerOut"] for a in answers if not a.get("errors")]
    lost = [(a["errors"][0].get("extensions") or {}).get("code") for a in answers if a.get("errors")]
    if len(won) != 1 or lost != ["INVALID_TRANSITION"] * (len(answers) - 1):
        return f"{len(won)} pick-ups succeeded, the others: {lost}"
    if kept != {"status": "ACTIVE", "odometerOut": won[0]}:
        return f"the winner wrote {won[0]}, the reservation says {kept}"
    return None


def run(rounds: int, staff_emails: list[str]) -> list[str]:
    customer = invariants.register_account()
    staff = [invariants.gql(LOGIN, {"e": e, "p": verify.STAFF_PASSWORD})["login"]["token"] for e in staff_emails]
    problems = []
    with httpx.Client(timeout=30) as client, ThreadPoolExecutor(2) as pool:
        for i in range(rounds):
            start = datetime(2035, 1, 1, tzinfo=timezone.utc) + i * timedelta(days=2)
            code = invariants.gql(CREATE, {"v": "1", "p": invariants.z(start), "r": invariants.z(start + invariants.DAY)}, customer)[
                "createReservation"]["confirmationCode"]
            together = threading.Barrier(2)

            def pick_up(n: int) -> dict:
                together.wait()
                return client.post(f"{invariants.GATEWAY}/graphql", json={"query": PICK_UP, "variables": {"c": code, "o": 1000 + n}},
                                   headers={"Authorization": f"Bearer {staff[n]}"}).json()

            answers = list(pool.map(pick_up, range(2)))
            wrong = problem(answers, invariants.gql(READ, {"c": code}, customer)["reservation"])
            if wrong:
                problems.append(f"round {i + 1}: {wrong}")
            invariants.gql(TAKE_BACK, {"c": code}, staff[0])  # the next round hands over the same vehicle (VEHICLE_NOT_RETURNED)
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=50)
    rounds = ap.parse_args().rounds
    if os.environ.get("SEQUOIA_REUSE") == "1":
        print("concurrent_pickup.py starts its own stack; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    with verify.fresh_databases(), verify.start_stack(os.environ.get("STACK", "python")) as stack:
        emails = []
        for _ in range(2):  # two people: the same account twice would hide a lock per operator
            verify.seed_staff(stack)
            emails.append(os.environ["SEED_STAFF_EMAIL"])
        problems = run(rounds, emails)
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"{rounds} rounds of 2 concurrent pick-ups, {len(problems)} wrong" + ("" if problems else ": exactly one won every time"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
