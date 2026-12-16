"""A customer changes the dates (twice, the same request) and cancels at the same moment: no hold may be missing, none left over (P6-F10-T1).

    python scripts/probes/change_vs_cancel.py [--rounds 50]        (STACK=python|java, default python)

Starts its own stack on empty SQLite files (dev.start_stack), so it refuses SEQUOIA_REUSE=1. After every round it reads fleet's
own table: a CONFIRMED reservation has exactly one hold, for exactly its days; a CANCELLED one has none.
In a round without a cancel at least one change succeeds, and the new dates stand. Exit 1 otherwise.
"""
import argparse
import os
import pathlib
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import verify  # noqa: E402

import invariants  # noqa: E402

CREATE = "mutation($v: ID!, $p: DateTime!, $r: DateTime!) { createReservation(vehicleId: $v, pickupAt: $p, returnAt: $r) { id confirmationCode } }"
CHANGE = "mutation($c: String!, $p: DateTime!, $r: DateTime!) { changeReservationDates(confirmationCode: $c, pickupAt: $p, returnAt: $r) { status } }"
CANCEL = "mutation($c: String!) { cancelReservation(confirmationCode: $c) { status } }"
READ = "query($c: String!) { reservation(confirmationCode: $c) { status pickupAt returnAt } }"
EXPECTED = {"CANNOT_CHANGE", "CANNOT_CANCEL", "VEHICLE_UNAVAILABLE"}


def problem(reservation: dict, holds: list[tuple[str, str]], codes: set, must_be: tuple[str, str] | None = None, changed: int = 0) -> str | None:
    """Pure: what is wrong with one round. `holds`: (start, end) of the reservation's holds, in the API's format.
    `must_be`, for a round without a cancel: the new dates, which at least one of its changes (`changed`: how many succeeded) must reach."""
    if not codes <= EXPECTED:
        return f"unexpected errors {codes - EXPECTED}"
    if must_be and not changed:
        return f"no change succeeded, and nobody cancelled: {codes}"
    if must_be and (reservation["status"], reservation["pickupAt"], reservation["returnAt"]) != ("CONFIRMED", *must_be):
        return f"{reservation} instead of CONFIRMED for {must_be}"
    wanted = [(reservation["pickupAt"], reservation["returnAt"])] if reservation["status"] == "CONFIRMED" else []
    return None if holds == wanted else f"{reservation}, but the holds are {holds}"


def holds_of(reservation_id: str) -> list[tuple[str, str]]:
    file = os.environ["FLEET_DB_URL"].removeprefix("sqlite+aiosqlite:///").removeprefix("jdbc:sqlite:")
    with closing(sqlite3.connect(f"file:{file}?mode=ro", uri=True, timeout=10)) as db:
        rows = db.execute("SELECT start_at, end_at FROM vehicle_holds WHERE reservation_id = ? OR reservation_id LIKE ?",
                          (reservation_id, reservation_id + "#%")).fetchall()
    return [tuple(text[:19].replace(" ", "T") + "Z" for text in row) for row in rows]


def run(rounds: int) -> tuple[list[str], dict[str, int]]:
    me = invariants.register_account()
    problems, ended = [], {"CONFIRMED": 0, "CANCELLED": 0}
    with httpx.Client(timeout=60) as client, ThreadPoolExecutor(3) as pool:
        for i in range(rounds):
            start = datetime(2035, 1, 1, tzinfo=timezone.utc) + i * timedelta(days=10)
            day = lambda n: invariants.z(start + timedelta(days=n))  # noqa: E731
            r = invariants.gql(CREATE, {"v": "1", "p": day(0), "r": day(3)}, me)["createReservation"]
            moved = (CHANGE, {"c": r["confirmationCode"], "p": day(1), "r": day(5)})
            together = threading.Barrier(3)

            def send(request: tuple[str, dict]) -> dict:
                together.wait()
                return client.post(f"{invariants.GATEWAY}/graphql", json={"query": request[0], "variables": request[1]},
                                   headers={"Authorization": f"Bearer {me}"}).json()

            cancels = i % 3 != 0  # every third round: no cancel
            answers = list(pool.map(send, [moved, moved, (CANCEL, {"c": r["confirmationCode"]}) if cancels else moved]))
            codes = {(a["errors"][0].get("extensions") or {}).get("code") for a in answers if a.get("errors")}
            now = invariants.gql(READ, {"c": r["confirmationCode"]}, me)["reservation"]
            ended[now["status"]] += 1
            wrong = problem(now, holds_of(r["id"]), codes, None if cancels else (day(1), day(5)), sum(not a.get("errors") for a in answers))
            if wrong:
                problems.append(f"round {i + 1}: {wrong}")
    return problems, ended


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=50)
    rounds = ap.parse_args().rounds
    if os.environ.get("SEQUOIA_REUSE") == "1":
        print("change_vs_cancel.py starts its own stack; unset SEQUOIA_REUSE and stop the running services.")
        return 2
    with verify.fresh_databases(), verify.start_stack(os.environ.get("STACK", "python")):
        problems, ended = run(rounds)
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"{rounds} rounds ({ended}), {len(problems)} wrong" + ("" if problems else ": every live reservation has its one hold, no other hold is left"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
