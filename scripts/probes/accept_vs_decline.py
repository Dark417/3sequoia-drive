"""A host accepts and declines the same request at the same moment: exactly one wins, and fleet's hold follows it (P9-F7-T1, card P9-D2 = A).

    python scripts/probes/accept_vs_decline.py [--rounds 50]        (STACK=python|java, default python)

Starts its own stack on empty SQLite files (dev.start_stack), so it refuses SEQUOIA_REUSE=1. A host lists a vehicle without
instant book; a guest asks for it, and the host's accept and decline leave together. After every round: one of the two answers
is a success, the status is CONFIRMED (accept won) or DECLINED, and fleet's own table has exactly one hold for a CONFIRMED
reservation, none for a DECLINED one. The confirmed ones are cancelled, so the next round finds the vehicle free. Exit 1 otherwise.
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
from change_vs_cancel import holds_of  # noqa: E402

PROFILE = "mutation($i: ProfileInput!) { updateProfile(input: $i) { id } }"
LIST = "mutation($i: HostVehicleInput!) { listMyVehicle(input: $i) { id } }"
CAR = {"make": "Honda", "model": "Civic", "year": 2022, "vehicleClass": "COMPACT", "seats": 5, "transmission": "AUTOMATIC",
       "dailyRateCents": 4000, "city": "Plano", "state": "TX", "address": "1200 Main St, Apt 4", "instantBook": False}
CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { id confirmationCode status } }"
ACCEPT = "mutation($n: String!) { acceptReservation(confirmationCode: $n) { status } }"
DECLINE = "mutation($n: String!) { declineReservation(confirmationCode: $n) { status } }"
CANCEL = "mutation($n: String!) { cancelReservation(confirmationCode: $n) { status } }"
READ = "query($n: String!) { reservation(confirmationCode: $n) { status } }"
EXPECTED = {"CANNOT_ACCEPT"}  # contract: accept or decline of a reservation that is not PENDING


def problem(won: list[bool], status: str, holds: int, codes: set) -> str | None:
    """Pure: what is wrong with one round. `won`: [accept, decline] succeeded; `holds`: fleet's holds of the reservation."""
    if won.count(True) != 1:
        return f"{won.count(True)} of accept and decline won"
    if not codes <= EXPECTED:
        return f"unexpected errors {codes - EXPECTED}"
    wanted = ("CONFIRMED", 1) if won[0] else ("DECLINED", 0)
    return None if (status, holds) == wanted else f"{status} with {holds} hold(s) instead of {wanted}"


def account() -> str:
    token = invariants.register_account()
    invariants.gql(PROFILE, {"i": {"fullName": "Morgan Lee Park", "phone": "+1 214 555 0100"}}, token)
    return token


def run(rounds: int) -> tuple[list[str], dict[str, int]]:
    host, guest = account(), account()
    vehicle = invariants.gql(LIST, {"i": CAR}, host)["listMyVehicle"]["id"]
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(days=10)
    problems, ended = [], {"CONFIRMED": 0, "DECLINED": 0}
    with httpx.Client(timeout=60) as client, ThreadPoolExecutor(2) as pool:
        for i in range(rounds):
            r = invariants.gql(CREATE, {"v": vehicle, "p": invariants.z(start), "r": invariants.z(start + timedelta(days=2))}, guest)["createReservation"]
            together = threading.Barrier(2)

            def send(query: str) -> dict:
                together.wait()
                return client.post(f"{invariants.GATEWAY}/graphql", json={"query": query, "variables": {"n": r["confirmationCode"]}},
                                   headers={"Authorization": f"Bearer {host}"}).json()

            answers = list(pool.map(send, [ACCEPT, DECLINE]))
            codes = {(a["errors"][0].get("extensions") or {}).get("code") for a in answers if a.get("errors")}
            status = invariants.gql(READ, {"n": r["confirmationCode"]}, guest)["reservation"]["status"]
            ended[status] = ended.get(status, 0) + 1
            wrong = problem([not a.get("errors") for a in answers], status, len(holds_of(r["id"])), codes)
            if wrong:
                problems.append(f"round {i + 1}: {wrong}")
            if status == "CONFIRMED":
                invariants.gql(CANCEL, {"n": r["confirmationCode"]}, guest)
    return problems, ended


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=50)
    rounds = ap.parse_args().rounds
    if os.environ.get("SEQUOIA_REUSE") == "1":
        print("accept_vs_decline.py starts its own stack; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    with verify.fresh_databases(), verify.start_stack(os.environ.get("STACK", "python")):
        problems, ended = run(rounds)
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"{rounds} rounds ({ended}), {len(problems)} wrong" + ("" if problems else ": exactly one won every time, and the hold followed it"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
